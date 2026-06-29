"""
RBGA Bank - Flask Backend (v4.0)
=====================================
Features:
- Registration / Login (hashed passwords, sessions)
- Dashboard with account summary & recent transactions
- Profile management (address, DOB, PAN, nominee)
- KYC document upload
- Fund Transfer (with beneficiary management)
- OTP-secured transfers for amounts >= ₹10,000 (console-based, demo only)
- Add Money (simulated self-deposit via UPI/card/net banking/cash/cheque)
- Fixed Deposits (open, track maturity & projected interest)
- Recurring Deposits (open, pay monthly installments, track maturity)
- Virtual Debit Cards (issue, freeze/unfreeze, masked numbers, hashed CVV)
- Account Activity / Audit Log (security event feed, paginated)
- Transaction History (paginated, filterable, CSV download)
- Loan Applications
- Mini Statement (PDF-style CSV)
- Support Tickets
- Change Password
- MySQL persistence via connection pool

v3.0 adds: OTP transfer verification, Add Money, Fixed Deposits,
Recurring Deposits, Virtual Cards, and the Account Activity audit log.
"""

import csv
import hashlib
import io
import os
import random
import secrets
import statistics
import string
from datetime import datetime, date, timedelta
from functools import wraps

from flask import (
    Flask, render_template, request, redirect,
    url_for, session, flash, send_from_directory,
    Response, jsonify, g
)
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
import mysql.connector
from mysql.connector import pooling
from dotenv import load_dotenv

load_dotenv()

# ------------------------------------------------------------------
# App configuration
# ------------------------------------------------------------------
app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "change-this-in-production")

UPLOAD_FOLDER = os.path.join(app.root_path, "static", "uploads")
ALLOWED_EXTENSIONS = {"pdf", "png", "jpg", "jpeg"}
MAX_FILE_SIZE_MB = 5

app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
app.config["MAX_CONTENT_LENGTH"] = MAX_FILE_SIZE_MB * 1024 * 1024
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

# ------------------------------------------------------------------
# Database connection pool
# ------------------------------------------------------------------
DB_CONFIG = {
    "host":     os.getenv("DB_HOST", "localhost"),
    "user":     os.getenv("DB_USER", "root"),
    "password": os.getenv("DB_PASSWORD", ""),
    "database": os.getenv("DB_NAME", "rbga_bank"),
}

connection_pool = pooling.MySQLConnectionPool(
    pool_name="rbga_pool",
    pool_size=20,
    pool_reset_session=True,
    **DB_CONFIG
)


def get_db():
    """Return a connection for the current request.

    Re-using one connection per request (cached on flask.g) and releasing
    it back to the pool exactly once, in teardown_appcontext, guarantees
    the connection is always returned -- even if a route raises an
    exception, returns early, or calls get_db() more than once. This is
    what prevents the connection pool from silently leaking connections
    and eventually raising PoolError: pool exhausted.
    """
    if "db" not in g:
        g.db = connection_pool.get_connection()
    return g.db


@app.teardown_appcontext
def close_db(exception=None):
    db = g.pop("db", None)
    if db is not None:
        try:
            db.close()
        except mysql.connector.Error:
            pass


# ------------------------------------------------------------------
# Helpers
# ------------------------------------------------------------------
def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


def generate_account_number():
    return "RBGA" + "".join(random.choices(string.digits, k=10))


def generate_reference():
    return "TXN" + "".join(random.choices(string.digits + string.ascii_uppercase, k=12))


def log_activity(conn, user_id, action_name):
    """Write a row to audit_logs. Uses the caller's connection/cursor so it
    participates in the same transaction; safe to call even if it fails."""
    try:
        cur = conn.cursor()
        cur.execute(
            "INSERT INTO audit_logs (user_id, action_name, ip_address) VALUES (%s, %s, %s)",
            (user_id, action_name, request.remote_addr if request else None),
        )
        cur.close()
    except mysql.connector.Error:
        pass


def generate_otp():
    return "".join(random.choices(string.digits, k=6))


def generate_card_number():
    return "4" + "".join(random.choices(string.digits, k=15))  # Visa-style demo number


def login_required(view_func):
    @wraps(view_func)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            flash("Please log in to continue.", "warning")
            return redirect(url_for("login"))
        return view_func(*args, **kwargs)
    return wrapped


def current_user():
    if "user_id" not in session:
        return None
    conn = get_db()
    cur = conn.cursor(dictionary=True)
    cur.execute("SELECT * FROM users WHERE id = %s", (session["user_id"],))
    user = cur.fetchone()
    cur.close()
    return user


# ------------------------------------------------------------------
# v5.0 — Page chrome control
# ------------------------------------------------------------------
# The public marketing navbar/footer (defined in base.html) should only
# wrap the marketing site (home, login, register, 404) — not the logged-in
# app pages, which already have their own sidebar + topbar chrome. Without
# this, every dashboard/feature page was rendering the marketing navbar
# AND footer around the banking UI, which is what made the app feel like
# "everything dumped on one page."
PUBLIC_CHROME_ENDPOINTS = {"index", "login", "register", "biometric_login"}


@app.context_processor
def inject_chrome_flags():
    show_public_chrome = (request.endpoint in PUBLIC_CHROME_ENDPOINTS) or not session.get("user_id")
    return dict(show_public_chrome=show_public_chrome, app_version="5.0")


# ------------------------------------------------------------------
# v5.0 — Device trust helpers (Face ID / Touch ID quick-login simulation)
# ------------------------------------------------------------------
DEVICE_COOKIE_NAME = "rbga_device"
DEVICE_TOKEN_DAYS = 30


def _hash_token(raw_token):
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def register_trusted_device(conn, user_id, device_name):
    """Create a new device-trust token, store its hash, and return the
    raw cookie value (`user_id:rawtoken`). The raw token is never stored —
    only its SHA-256 hash — so a leaked database cannot be used to forge
    biometric sign-ins."""
    raw_token = secrets.token_hex(32)
    cur = conn.cursor()
    cur.execute(
        """INSERT INTO device_tokens (user_id, token_hash, device_name, ip_address, expires_at)
           VALUES (%s, %s, %s, %s, DATE_ADD(NOW(), INTERVAL %s DAY))""",
        (user_id, _hash_token(raw_token), device_name,
         request.remote_addr if request else None, DEVICE_TOKEN_DAYS),
    )
    conn.commit()
    cur.close()
    return f"{user_id}:{raw_token}"


def get_trusted_device(conn, cookie_value):
    """Validate a device cookie. Returns the device_tokens row (dict) or None."""
    if not cookie_value or ":" not in cookie_value:
        return None
    user_id, raw_token = cookie_value.split(":", 1)
    try:
        user_id = int(user_id)
    except ValueError:
        return None
    cur = conn.cursor(dictionary=True)
    cur.execute(
        """SELECT * FROM device_tokens
           WHERE user_id=%s AND token_hash=%s AND expires_at > NOW()""",
        (user_id, _hash_token(raw_token)),
    )
    row = cur.fetchone()
    cur.close()
    return row


# ------------------------------------------------------------------
# v5.0 — Smart Invest Hub: deterministic "live" instrument pricing
# ------------------------------------------------------------------
INVESTMENT_INSTRUMENTS = {
    "GOLD": {"name": "RBGA Digital Gold", "category": "Commodity", "risk": "Low",
             "base_price": 6250.00, "icon": "fa-coins"},
    "BLUECHIP": {"name": "Blue-Chip Index Fund", "category": "Index Fund", "risk": "Medium",
                 "base_price": 245.75, "icon": "fa-chart-line"},
    "EQGRW": {"name": "Equity Growth Fund", "category": "Mutual Fund", "risk": "High",
              "base_price": 182.40, "icon": "fa-rocket"},
    "GOVTB": {"name": "Government Bond Fund", "category": "Bond", "risk": "Low",
              "base_price": 101.20, "icon": "fa-landmark"},
}


def instrument_price(code, when=None):
    """Deterministic pseudo-live price: same value all day for everyone,
    drifts day to day, so the demo feels alive without needing a real
    market-data feed or storing per-tick price history."""
    info = INVESTMENT_INSTRUMENTS[code]
    when = when or date.today()
    seed = f"{code}-{when.isoformat()}"
    rng = random.Random(seed)
    drift = rng.uniform(-0.035, 0.04)
    # small extra wobble per-hour so a same-day refresh still looks "live"
    hour_wobble = random.Random(f"{seed}-{datetime.now().hour}").uniform(-0.006, 0.006)
    price = info["base_price"] * (1 + drift + hour_wobble)
    return round(price, 2)


def instrument_prev_price(code):
    return instrument_price(code, when=date.today() - timedelta(days=1))


# ------------------------------------------------------------------
# v5.0 — Eco Banking: estimated carbon footprint per spend category
# ------------------------------------------------------------------
# Rough, illustrative kg-CO2e per ₹1,000 spent — for engagement/gamification
# only, not a verified carbon-accounting methodology.
CO2_FACTOR_PER_1000 = {
    "Fuel": 18.0, "Travel": 14.0, "Shopping": 7.5, "Entertainment": 4.5,
    "Food": 5.5, "Bills": 2.5, "Utilities": 3.0, "Transfer": 0.4,
    "Savings Goal": 0.0, "Bonus": 0.0, "default": 4.0,
}
TREE_ABSORPTION_KG_PER_YEAR = 21.0  # ~ kg CO2 absorbed by one mature tree per year


# ------------------------------------------------------------------
# v5.0 — RBGA AI Assistant (rule-based, on-device demo "AI")
# ------------------------------------------------------------------
def ai_assistant_reply(user, conn, message):
    """A lightweight, fully local intent-matcher. No external AI API is
    called — this keeps the demo self-contained and free to run — but it
    answers real account questions using live data from MySQL."""
    text = (message or "").lower().strip()
    cur = conn.cursor(dictionary=True)

    def reply(msg, suggestions=None):
        return {"reply": msg, "suggestions": suggestions or []}

    if not text:
        return reply("I didn't catch that — try asking about your balance, recent transactions, or say 'help'.")

    if any(k in text for k in ["balance", "how much money", "available fund"]):
        return reply(
            f"Your available balance is ₹{float(user['balance']):,.2f} in your "
            f"{user['account_type']} account ({user['account_number']}).",
            ["Show recent transactions", "Send money", "Open a Fixed Deposit"],
        )

    if any(k in text for k in ["last transaction", "recent transaction", "spend", "spent", "transaction history"]):
        cur.execute(
            "SELECT * FROM transactions WHERE user_id=%s ORDER BY created_at DESC LIMIT 3",
            (user["id"],),
        )
        rows = cur.fetchall()
        cur.close()
        if not rows:
            return reply("You don't have any transactions yet.")
        lines = [
            f"{'+' if r['txn_type']=='credit' else '-'}₹{float(r['amount']):,.2f} — {r['description']}"
            for r in rows
        ]
        return reply("Here are your most recent transactions:\n" + "\n".join(lines),
                      ["View full statement"])

    if any(k in text for k in ["card", "freeze", "debit card"]):
        cur.close()
        return reply("You can issue, freeze, or unfreeze your virtual debit cards from the Cards page.",
                      ["Open Cards"])

    if any(k in text for k in ["fd", "fixed deposit", "interest rate"]):
        cur.close()
        return reply("Fixed Deposits on RBGA Bank earn projected interest based on tenure — "
                      "open one from the Fixed Deposits page and track maturity in real time.",
                      ["Open Fixed Deposits"])

    if any(k in text for k in ["invest", "gold", "mutual fund", "portfolio"]):
        cur.close()
        return reply("Smart Invest lets you buy or sell virtual Gold, Index Funds, Mutual Funds, "
                      "and Bonds with live simulated pricing — funded straight from your balance.",
                      ["Open Smart Invest"])

    if any(k in text for k in ["carbon", "eco", "environment", "co2", "green"]):
        cur.close()
        return reply("Eco Banking estimates the carbon footprint of your spending and shows tips "
                      "to bank greener.", ["Open Eco Banking"])

    if any(k in text for k in ["transfer", "send money", "pay someone"]):
        cur.close()
        return reply("Go to Send Money, pick a saved beneficiary, and enter the amount. "
                      "Transfers ₹10,000 and above need OTP verification for security.",
                      ["Open Send Money"])

    if any(k in text for k in ["loan", "apply for loan"]):
        cur.close()
        return reply("You can apply for personal, home, auto, or education loans from the Loans page.",
                      ["Open Loans"])

    if any(k in text for k in ["support", "complaint", "ticket", "help desk"]):
        cur.close()
        return reply("I can raise this for you, or you can open a support ticket directly.",
                      ["Open Support"])

    if any(k in text for k in ["hello", "hi", "hey"]):
        cur.close()
        return reply(f"Hello {user['full_name'].split()[0]}! I'm your RBGA AI Assistant. "
                      "Ask me about your balance, transactions, cards, deposits, or investments.")

    if "help" in text:
        cur.close()
        return reply("Try asking things like: 'What's my balance?', 'Show recent transactions', "
                      "'Freeze my card', 'FD interest rates', or 'How do I send money?'")

    cur.close()
    return reply("I'm still learning! I can help with balance, transactions, transfers, cards, "
                  "deposits, investments, loans, and eco-banking insights. Try asking about one of those.",
                  ["What's my balance?", "Show recent transactions", "How do I send money?"])


# ------------------------------------------------------------------
# Public routes
# ------------------------------------------------------------------
@app.route("/")
def index():
    return render_template("index.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        full_name        = request.form.get("full_name", "").strip()
        email            = request.form.get("email", "").strip().lower()
        phone            = request.form.get("phone", "").strip()
        password         = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")
        account_type     = request.form.get("account_type", "Savings")

        if not all([full_name, email, phone, password, confirm_password]):
            flash("All fields are required.", "error")
            return redirect(url_for("register"))

        if password != confirm_password:
            flash("Passwords do not match.", "error")
            return redirect(url_for("register"))

        if len(password) < 8:
            flash("Password must be at least 8 characters long.", "error")
            return redirect(url_for("register"))

        conn = get_db()
        cur = conn.cursor()
        try:
            cur.execute("SELECT id FROM users WHERE email = %s", (email,))
            if cur.fetchone():
                flash("An account with that email already exists.", "error")
                return redirect(url_for("register"))

            password_hash  = generate_password_hash(password)
            account_number = generate_account_number()

            cur.execute(
                """INSERT INTO users (full_name, email, phone, password_hash, account_number, account_type)
                   VALUES (%s, %s, %s, %s, %s, %s)""",
                (full_name, email, phone, password_hash, account_number, account_type),
            )
            new_user_id = cur.lastrowid

            # Welcome bonus
            ref = generate_reference()
            cur.execute(
                """INSERT INTO transactions (user_id, description, category, amount, txn_type, reference_no)
                   VALUES (%s, %s, %s, %s, %s, %s)""",
                (new_user_id, "Welcome bonus deposit", "Bonus", 5000.00, "credit", ref),
            )
            conn.commit()
            log_activity(conn, new_user_id, "Account registered")
            conn.commit()
            flash("Account created successfully. Please log in.", "success")
            return redirect(url_for("login"))
        except mysql.connector.Error as err:
            conn.rollback()
            flash(f"Database error: {err}", "error")
            return redirect(url_for("register"))
        finally:
            cur.close()

    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email    = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        remember_device = request.form.get("remember_device") or request.form.get("remember")

        conn = get_db()
        cur = conn.cursor(dictionary=True)
        cur.execute("SELECT * FROM users WHERE email = %s", (email,))
        user = cur.fetchone()
        cur.close()

        if user and check_password_hash(user["password_hash"], password):
            if not user.get("is_active", 1):
                flash("Your account has been suspended. Please contact support.", "error")
                return redirect(url_for("login"))
            session["user_id"]   = user["id"]
            session["full_name"] = user["full_name"]
            conn2 = get_db()
            log_activity(conn2, user["id"], "Logged in")
            conn2.commit()
            flash(f"Welcome back, {user['full_name'].split()[0]}!", "success")
            resp = redirect(url_for("dashboard"))

            if remember_device:
                device_name = request.user_agent.platform or "Unknown device"
                cookie_value = register_trusted_device(conn2, user["id"], device_name)
                resp.set_cookie(
                    DEVICE_COOKIE_NAME, cookie_value,
                    max_age=DEVICE_TOKEN_DAYS * 24 * 3600,
                    httponly=True, samesite="Lax",
                )
                push_notification(conn2, user["id"], "New trusted device",
                                   f"Face ID / Touch ID quick-login enabled for this device ({device_name}).",
                                   "info")
                conn2.commit()
            return resp

        flash("Invalid email or password.", "error")
        return redirect(url_for("login"))

    device_hint = None
    cookie_value = request.cookies.get(DEVICE_COOKIE_NAME)
    if cookie_value:
        conn = get_db()
        device_row = get_trusted_device(conn, cookie_value)
        if device_row:
            cur = conn.cursor(dictionary=True)
            cur.execute("SELECT full_name, email FROM users WHERE id=%s", (device_row["user_id"],))
            u = cur.fetchone()
            cur.close()
            if u:
                masked = u["email"][:2] + "•••" + u["email"][u["email"].find("@"):]
                device_hint = {"full_name": u["full_name"], "masked_email": masked}

    return render_template("login.html", device_hint=device_hint)


@app.route("/biometric-login")
def biometric_login():
    cookie_value = request.cookies.get(DEVICE_COOKIE_NAME)
    if not cookie_value:
        flash("No trusted device found on this browser. Please log in with your password.", "warning")
        return redirect(url_for("login"))
    conn = get_db()
    device_row = get_trusted_device(conn, cookie_value)
    if not device_row:
        flash("This device is no longer trusted. Please log in with your password.", "warning")
        return redirect(url_for("login"))
    cur = conn.cursor(dictionary=True)
    cur.execute("SELECT full_name, email FROM users WHERE id=%s", (device_row["user_id"],))
    u = cur.fetchone()
    cur.close()
    if not u:
        return redirect(url_for("login"))
    return render_template("biometric_login.html", full_name=u["full_name"])


@app.route("/biometric-login/verify", methods=["POST"])
def biometric_login_verify():
    cookie_value = request.cookies.get(DEVICE_COOKIE_NAME)
    conn = get_db()
    device_row = get_trusted_device(conn, cookie_value) if cookie_value else None
    if not device_row:
        flash("Biometric sign-in failed — please log in with your password.", "error")
        return redirect(url_for("login"))

    cur = conn.cursor(dictionary=True)
    cur.execute("SELECT * FROM users WHERE id=%s", (device_row["user_id"],))
    user = cur.fetchone()
    cur.close()
    if not user or not user.get("is_active", 1):
        flash("This account is unavailable. Please log in with your password.", "error")
        return redirect(url_for("login"))

    session["user_id"] = user["id"]
    session["full_name"] = user["full_name"]
    c = conn.cursor()
    c.execute("UPDATE device_tokens SET last_used_at=NOW() WHERE id=%s", (device_row["id"],))
    c.close()
    log_activity(conn, user["id"], "Logged in via Face ID / Touch ID (trusted device)")
    conn.commit()
    flash(f"Welcome back, {user['full_name'].split()[0]}! Signed in with biometrics.", "success")
    return redirect(url_for("dashboard"))


@app.route("/trusted-devices/revoke/<int:device_id>", methods=["POST"])
@login_required
def revoke_trusted_device(device_id):
    conn = get_db()
    cur = conn.cursor()
    cur.execute("DELETE FROM device_tokens WHERE id=%s AND user_id=%s", (device_id, session["user_id"]))
    conn.commit()
    cur.close()
    flash("Trusted device removed.", "success")
    return redirect(url_for("profile"))


@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "success")
    return redirect(url_for("index"))


# ------------------------------------------------------------------
# Dashboard
# ------------------------------------------------------------------
@app.route("/dashboard")
@login_required
def dashboard():
    user = current_user()

    conn = get_db()
    cur = conn.cursor(dictionary=True)
    cur.execute(
        "SELECT * FROM transactions WHERE user_id = %s ORDER BY created_at DESC LIMIT 8",
        (user["id"],),
    )
    transactions = cur.fetchall()

    cur.execute(
        "SELECT COUNT(*) AS doc_count FROM kyc_documents WHERE user_id = %s",
        (user["id"],),
    )
    doc_count = cur.fetchone()["doc_count"]

    # monthly credit / debit
    cur.execute("""
        SELECT
          COALESCE(SUM(CASE WHEN txn_type='credit' AND MONTH(created_at)=MONTH(NOW()) THEN amount ELSE 0 END),0) AS month_credit,
          COALESCE(SUM(CASE WHEN txn_type='debit'  AND MONTH(created_at)=MONTH(NOW()) THEN amount ELSE 0 END),0) AS month_debit
        FROM transactions WHERE user_id=%s
    """, (user["id"],))
    monthly = cur.fetchone()

    # pending loan
    cur.execute(
        "SELECT COUNT(*) AS cnt FROM loan_applications WHERE user_id=%s AND status IN ('Submitted','Under Review')",
        (user["id"],)
    )
    pending_loans = cur.fetchone()["cnt"]

    # open tickets
    cur.execute(
        "SELECT COUNT(*) AS cnt FROM support_tickets WHERE user_id=%s AND status IN ('Open','In Progress')",
        (user["id"],)
    )
    open_tickets = cur.fetchone()["cnt"]

    # active deposits & cards (v3.0 features)
    cur.execute(
        "SELECT COUNT(*) AS cnt FROM fixed_deposits WHERE user_id=%s AND status='Active'",
        (user["id"],)
    )
    active_fds = cur.fetchone()["cnt"]

    cur.execute(
        "SELECT COUNT(*) AS cnt FROM recurring_deposits WHERE user_id=%s AND status='Active'",
        (user["id"],)
    )
    active_rds = cur.fetchone()["cnt"]

    cur.execute(
        "SELECT COUNT(*) AS cnt FROM cards WHERE user_id=%s",
        (user["id"],)
    )
    card_count = cur.fetchone()["cnt"]

    cur.close()

    return render_template(
        "dashboard.html",
        user=user,
        transactions=transactions,
        doc_count=doc_count,
        month_credit=monthly["month_credit"],
        month_debit=monthly["month_debit"],
        pending_loans=pending_loans,
        open_tickets=open_tickets,
        active_fds=active_fds,
        active_rds=active_rds,
        card_count=card_count,
    )


# ------------------------------------------------------------------
# Profile
# ------------------------------------------------------------------
@app.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    user = current_user()

    if request.method == "POST":
        full_name       = request.form.get("full_name", "").strip()
        phone           = request.form.get("phone", "").strip()
        address         = request.form.get("address", "").strip()
        dob             = request.form.get("date_of_birth", "") or None
        pan             = request.form.get("pan_number", "").strip().upper() or None
        nominee_name    = request.form.get("nominee_name", "").strip() or None
        nominee_rel     = request.form.get("nominee_relation", "").strip() or None

        conn = get_db()
        cur = conn.cursor()
        cur.execute(
            """UPDATE users SET full_name=%s, phone=%s, address=%s, date_of_birth=%s,
               pan_number=%s, nominee_name=%s, nominee_relation=%s WHERE id=%s""",
            (full_name, phone, address, dob, pan, nominee_name, nominee_rel, user["id"]),
        )
        conn.commit()
        cur.close()

        session["full_name"] = full_name
        flash("Profile updated successfully.", "success")
        return redirect(url_for("profile"))

    conn = get_db()
    cur = conn.cursor(dictionary=True)
    cur.execute(
        "SELECT * FROM device_tokens WHERE user_id=%s AND expires_at > NOW() ORDER BY created_at DESC",
        (user["id"],)
    )
    devices = cur.fetchall()
    cur.close()
    return render_template("profile.html", user=user, devices=devices)


# ------------------------------------------------------------------
# Change Password
# ------------------------------------------------------------------
@app.route("/change-password", methods=["GET", "POST"])
@login_required
def change_password():
    user = current_user()

    if request.method == "POST":
        current_pw  = request.form.get("current_password", "")
        new_pw      = request.form.get("new_password", "")
        confirm_pw  = request.form.get("confirm_password", "")

        if not check_password_hash(user["password_hash"], current_pw):
            flash("Current password is incorrect.", "error")
            return redirect(url_for("change_password"))

        if new_pw != confirm_pw:
            flash("New passwords do not match.", "error")
            return redirect(url_for("change_password"))

        if len(new_pw) < 8:
            flash("Password must be at least 8 characters.", "error")
            return redirect(url_for("change_password"))

        conn = get_db()
        cur = conn.cursor()
        cur.execute(
            "UPDATE users SET password_hash=%s WHERE id=%s",
            (generate_password_hash(new_pw), user["id"])
        )
        conn.commit()
        log_activity(conn, user["id"], "Password changed")
        conn.commit()
        cur.close()

        flash("Password changed successfully. Please log in again.", "success")
        session.clear()
        return redirect(url_for("login"))

    return render_template("change_password.html", user=user)


# ------------------------------------------------------------------
# KYC Upload
# ------------------------------------------------------------------
@app.route("/upload", methods=["GET", "POST"])
@login_required
def upload():
    user = current_user()

    if request.method == "POST":
        doc_type = request.form.get("doc_type", "ID Document")
        file     = request.files.get("document")

        if not file or file.filename == "":
            flash("Please choose a file to upload.", "error")
            return redirect(url_for("upload"))

        if not allowed_file(file.filename):
            flash("Only PDF, JPG, and PNG files are allowed.", "error")
            return redirect(url_for("upload"))

        filename = secure_filename(
            f"user{user['id']}_{datetime.now().strftime('%Y%m%d%H%M%S')}_{file.filename}"
        )
        file.save(os.path.join(app.config["UPLOAD_FOLDER"], filename))

        conn = get_db()
        cur = conn.cursor()
        cur.execute(
            "INSERT INTO kyc_documents (user_id, doc_type, filename) VALUES (%s, %s, %s)",
            (user["id"], doc_type, filename),
        )
        cur.execute(
            "UPDATE users SET kyc_status = 'Under Review' WHERE id = %s",
            (user["id"],),
        )
        conn.commit()
        cur.close()

        flash("Document uploaded successfully. Our team will review it shortly.", "success")
        return redirect(url_for("upload"))

    conn = get_db()
    cur = conn.cursor(dictionary=True)
    cur.execute(
        "SELECT * FROM kyc_documents WHERE user_id = %s ORDER BY uploaded_at DESC",
        (user["id"],),
    )
    documents = cur.fetchall()
    cur.close()

    return render_template("upload.html", user=user, documents=documents)


@app.route("/uploads/<filename>")
@login_required
def uploaded_file(filename):
    return send_from_directory(app.config["UPLOAD_FOLDER"], filename)


# ------------------------------------------------------------------
# Fund Transfer
# ------------------------------------------------------------------
OTP_THRESHOLD = 10000  # transfers at/above this amount require OTP verification


def _execute_transfer(conn, user, ben, amount, remarks):
    """Shared transfer execution: debit, log transaction + transfer row."""
    ref = generate_reference()
    c = conn.cursor()
    c.execute("UPDATE users SET balance = balance - %s WHERE id=%s", (amount, user["id"]))
    c.execute(
        """INSERT INTO transactions (user_id, description, category, amount, txn_type, reference_no)
           VALUES (%s, %s, %s, %s, 'debit', %s)""",
        (user["id"], f"Transfer to {ben['name']} ({ben['account_number']})", "Transfer", amount, ref)
    )
    c.execute(
        """INSERT INTO transfers (sender_id, beneficiary_id, amount, remarks, reference_no)
           VALUES (%s, %s, %s, %s, %s)""",
        (user["id"], ben["id"], amount, remarks, ref)
    )
    log_activity(conn, user["id"], f"Transferred ₹{amount:,.2f} to {ben['name']} (Ref: {ref})")
    conn.commit()
    c.close()
    return ref


@app.route("/transfer", methods=["GET", "POST"])
@login_required
def transfer():
    user = current_user()
    conn = get_db()
    cur = conn.cursor(dictionary=True)
    cur.execute(
        "SELECT * FROM beneficiaries WHERE user_id=%s AND is_active=1 ORDER BY name",
        (user["id"],)
    )
    beneficiaries = cur.fetchall()

    if request.method == "POST":
        ben_id  = request.form.get("beneficiary_id")
        amount  = request.form.get("amount", "0")
        remarks = request.form.get("remarks", "").strip()

        try:
            amount = float(amount)
            if amount <= 0:
                raise ValueError
        except ValueError:
            flash("Please enter a valid amount.", "error")
            cur.close()
            return redirect(url_for("transfer"))

        if amount > float(user["balance"]):
            flash("Insufficient balance.", "error")
            cur.close()
            return redirect(url_for("transfer"))

        if amount > 100000:
            flash("Single transfer limit is ₹1,00,000. Please contact your branch for higher limits.", "error")
            cur.close()
            return redirect(url_for("transfer"))

        # Fetch beneficiary
        cur2 = conn.cursor(dictionary=True)
        cur2.execute(
            "SELECT * FROM beneficiaries WHERE id=%s AND user_id=%s AND is_active=1",
            (ben_id, user["id"])
        )
        ben = cur2.fetchone()
        cur2.close()

        if not ben:
            flash("Invalid beneficiary.", "error")
            cur.close()
            return redirect(url_for("transfer"))

        try:
            if amount >= OTP_THRESHOLD:
                # Require OTP verification before moving any money.
                otp_code = generate_otp()
                payload = f"{ben['id']}|{amount:.2f}|{remarks}"
                c = conn.cursor()
                c.execute(
                    """INSERT INTO otp_verifications (user_id, purpose, otp_code, payload, expires_at)
                       VALUES (%s, 'transfer', %s, %s, DATE_ADD(NOW(), INTERVAL 5 MINUTE))""",
                    (user["id"], otp_code, payload)
                )
                conn.commit()
                otp_id = c.lastrowid
                c.close()

                # Demo only: real banks send this via SMS/email, not console.
                print(f"\n{'='*50}\n[RBGA Bank OTP] Code for {user['email']}: {otp_code}"
                      f"\nValid for 5 minutes. (console-based, per IMPORTANT_LIMITATIONS.txt)\n{'='*50}\n")

                cur.close()
                flash(f"₹{amount:,.2f} is above ₹{OTP_THRESHOLD:,} — please verify with the OTP printed in your server console.", "warning")
                return redirect(url_for("verify_transfer_otp", otp_id=otp_id))

            ref = _execute_transfer(conn, user, ben, amount, remarks)
            flash(f"₹{amount:,.2f} transferred successfully to {ben['name']}. Ref: {ref}", "success")
            cur.close()
            return redirect(url_for("transfer_history"))
        except mysql.connector.Error as err:
            conn.rollback()
            flash(f"Transfer failed: {err}", "error")

    cur.close()
    return render_template("transfer.html", user=user, beneficiaries=beneficiaries, otp_threshold=OTP_THRESHOLD)


@app.route("/transfer/verify-otp/<int:otp_id>", methods=["GET", "POST"])
@login_required
def verify_transfer_otp(otp_id):
    user = current_user()
    conn = get_db()
    cur = conn.cursor(dictionary=True)
    cur.execute(
        "SELECT * FROM otp_verifications WHERE id=%s AND user_id=%s AND purpose='transfer'",
        (otp_id, user["id"])
    )
    otp_row = cur.fetchone()

    if not otp_row:
        cur.close()
        flash("OTP request not found.", "error")
        return redirect(url_for("transfer"))

    if request.method == "POST":
        entered = request.form.get("otp_code", "").strip()

        if otp_row["is_used"]:
            flash("This OTP has already been used.", "error")
            cur.close()
            return redirect(url_for("transfer"))

        cur.execute("SELECT NOW() AS now_ts")
        now_ts = cur.fetchone()["now_ts"]
        if now_ts > otp_row["expires_at"]:
            flash("OTP expired. Please initiate the transfer again.", "error")
            cur.close()
            return redirect(url_for("transfer"))

        if entered != otp_row["otp_code"]:
            flash("Incorrect OTP. Please try again.", "error")
            cur.close()
            return redirect(url_for("verify_transfer_otp", otp_id=otp_id))

        ben_id_str, amount_str, remarks = otp_row["payload"].split("|", 2)
        ben_id = int(ben_id_str)
        amount = float(amount_str)

        cur.execute(
            "SELECT * FROM beneficiaries WHERE id=%s AND user_id=%s AND is_active=1",
            (ben_id, user["id"])
        )
        ben = cur.fetchone()

        if not ben:
            flash("Beneficiary no longer available.", "error")
            cur.close()
            return redirect(url_for("transfer"))

        if amount > float(user["balance"]):
            flash("Insufficient balance.", "error")
            cur.close()
            return redirect(url_for("transfer"))

        try:
            ref = _execute_transfer(conn, user, ben, amount, remarks)
            c = conn.cursor()
            c.execute("UPDATE otp_verifications SET is_used=1 WHERE id=%s", (otp_id,))
            conn.commit()
            c.close()
            cur.close()
            flash(f"₹{amount:,.2f} transferred successfully to {ben['name']}. Ref: {ref}", "success")
            return redirect(url_for("transfer_history"))
        except mysql.connector.Error as err:
            conn.rollback()
            cur.close()
            flash(f"Transfer failed: {err}", "error")
            return redirect(url_for("transfer"))

    cur.close()
    return render_template("verify_otp.html", user=user, otp_id=otp_id)


# ------------------------------------------------------------------
# Beneficiaries
# ------------------------------------------------------------------
@app.route("/beneficiaries", methods=["GET", "POST"])
@login_required
def beneficiaries():
    user = current_user()
    conn = get_db()
    cur = conn.cursor(dictionary=True)

    if request.method == "POST":
        action = request.form.get("action")
        if action == "add":
            name    = request.form.get("name", "").strip()
            acc_no  = request.form.get("account_number", "").strip()
            bank    = request.form.get("bank_name", "RBGA Bank").strip()
            ifsc    = request.form.get("ifsc_code", "RBGA0001234").strip().upper()
            nick    = request.form.get("nickname", "").strip() or None

            if not all([name, acc_no, bank, ifsc]):
                flash("All beneficiary fields are required.", "error")
            else:
                cur.execute(
                    """INSERT INTO beneficiaries (user_id, name, account_number, bank_name, ifsc_code, nickname)
                       VALUES (%s,%s,%s,%s,%s,%s)""",
                    (user["id"], name, acc_no, bank, ifsc, nick)
                )
                conn.commit()
                flash(f"Beneficiary '{name}' added successfully.", "success")

        elif action == "delete":
            ben_id = request.form.get("ben_id")
            cur.execute(
                "UPDATE beneficiaries SET is_active=0 WHERE id=%s AND user_id=%s",
                (ben_id, user["id"])
            )
            conn.commit()
            flash("Beneficiary removed.", "success")

        return redirect(url_for("beneficiaries"))

    cur.execute(
        "SELECT * FROM beneficiaries WHERE user_id=%s AND is_active=1 ORDER BY name",
        (user["id"],)
    )
    bens = cur.fetchall()
    cur.close()
    return render_template("beneficiaries.html", user=user, beneficiaries=bens)


# ------------------------------------------------------------------
# Transaction History
# ------------------------------------------------------------------
@app.route("/transactions")
@login_required
def transaction_history():
    user     = current_user()
    page     = int(request.args.get("page", 1))
    per_page = 15
    offset   = (page - 1) * per_page
    txn_type = request.args.get("type", "all")
    category = request.args.get("category", "all")
    date_from = request.args.get("from", "")
    date_to   = request.args.get("to", "")

    filters = ["user_id=%s"]
    params  = [user["id"]]

    if txn_type in ("credit", "debit"):
        filters.append("txn_type=%s")
        params.append(txn_type)
    if category and category != "all":
        filters.append("category=%s")
        params.append(category)
    if date_from:
        filters.append("DATE(created_at) >= %s")
        params.append(date_from)
    if date_to:
        filters.append("DATE(created_at) <= %s")
        params.append(date_to)

    where = " AND ".join(filters)
    conn = get_db()
    cur  = conn.cursor(dictionary=True)

    cur.execute(f"SELECT COUNT(*) AS cnt FROM transactions WHERE {where}", params)
    total = cur.fetchone()["cnt"]

    cur.execute(
        f"SELECT * FROM transactions WHERE {where} ORDER BY created_at DESC LIMIT %s OFFSET %s",
        params + [per_page, offset]
    )
    transactions = cur.fetchall()

    cur.execute("SELECT DISTINCT category FROM transactions WHERE user_id=%s ORDER BY category", (user["id"],))
    categories = [r["category"] for r in cur.fetchall()]

    cur.close()

    total_pages = (total + per_page - 1) // per_page
    return render_template(
        "transactions.html",
        user=user,
        transactions=transactions,
        page=page, total_pages=total_pages, total=total,
        txn_type=txn_type, category=category,
        date_from=date_from, date_to=date_to,
        categories=categories,
    )


@app.route("/transactions/download")
@login_required
def download_statement():
    user = current_user()
    date_from = request.args.get("from", "")
    date_to   = request.args.get("to", "")

    filters = ["user_id=%s"]
    params  = [user["id"]]
    if date_from:
        filters.append("DATE(created_at) >= %s")
        params.append(date_from)
    if date_to:
        filters.append("DATE(created_at) <= %s")
        params.append(date_to)

    conn = get_db()
    cur  = conn.cursor(dictionary=True)
    cur.execute(
        f"SELECT * FROM transactions WHERE {' AND '.join(filters)} ORDER BY created_at DESC",
        params
    )
    rows = cur.fetchall()
    cur.close()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Date", "Description", "Category", "Type", "Amount (INR)", "Reference", "Status"])
    for r in rows:
        writer.writerow([
            r["created_at"].strftime("%d-%m-%Y %H:%M"),
            r["description"], r["category"],
            r["txn_type"].title(),
            f"{'+'if r['txn_type']=='credit' else '-'}{r['amount']:.2f}",
            r.get("reference_no", ""),
            r.get("status", "success").title(),
        ])

    output.seek(0)
    filename = f"RBGA_Statement_{user['account_number']}_{date.today()}.csv"
    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )


# ------------------------------------------------------------------
# Transfer History
# ------------------------------------------------------------------
@app.route("/transfers")
@login_required
def transfer_history():
    user = current_user()
    conn = get_db()
    cur  = conn.cursor(dictionary=True)
    cur.execute("""
        SELECT t.*, b.name AS ben_name, b.account_number AS ben_acc, b.bank_name
        FROM transfers t
        JOIN beneficiaries b ON t.beneficiary_id = b.id
        WHERE t.sender_id=%s ORDER BY t.created_at DESC LIMIT 50
    """, (user["id"],))
    transfers = cur.fetchall()
    cur.close()
    return render_template("transfer_history.html", user=user, transfers=transfers)


# ------------------------------------------------------------------
# Loan Applications
# ------------------------------------------------------------------
@app.route("/loans", methods=["GET", "POST"])
@login_required
def loans():
    user = current_user()
    conn = get_db()
    cur  = conn.cursor(dictionary=True)

    if request.method == "POST":
        loan_type      = request.form.get("loan_type")
        amount         = request.form.get("amount", "0")
        tenure         = request.form.get("tenure_months", "12")
        purpose        = request.form.get("purpose", "").strip()
        monthly_income = request.form.get("monthly_income", "0")

        try:
            amount         = float(amount)
            tenure         = int(tenure)
            monthly_income = float(monthly_income)
        except ValueError:
            flash("Please enter valid loan details.", "error")
            return redirect(url_for("loans"))

        if amount < 10000:
            flash("Minimum loan amount is ₹10,000.", "error")
            return redirect(url_for("loans"))

        cur.execute(
            """INSERT INTO loan_applications (user_id, loan_type, amount, tenure_months, purpose, monthly_income)
               VALUES (%s,%s,%s,%s,%s,%s)""",
            (user["id"], loan_type, amount, tenure, purpose, monthly_income)
        )
        conn.commit()
        flash("Loan application submitted successfully. We'll reach out within 3–5 business days.", "success")
        return redirect(url_for("loans"))

    cur.execute(
        "SELECT * FROM loan_applications WHERE user_id=%s ORDER BY applied_at DESC",
        (user["id"],)
    )
    applications = cur.fetchall()
    cur.close()
    return render_template("loans.html", user=user, applications=applications)


# ------------------------------------------------------------------
# Support Tickets
# ------------------------------------------------------------------
@app.route("/support", methods=["GET", "POST"])
@login_required
def support():
    user = current_user()
    conn = get_db()
    cur  = conn.cursor(dictionary=True)

    if request.method == "POST":
        subject  = request.form.get("subject", "").strip()
        message  = request.form.get("message", "").strip()
        category = request.form.get("category", "General")

        if not all([subject, message]):
            flash("Subject and message are required.", "error")
        else:
            cur.execute(
                """INSERT INTO support_tickets (user_id, subject, message, category)
                   VALUES (%s,%s,%s,%s)""",
                (user["id"], subject, message, category)
            )
            conn.commit()
            flash("Support ticket raised. Our team will respond within 24 hours.", "success")
        return redirect(url_for("support"))

    cur.execute(
        "SELECT * FROM support_tickets WHERE user_id=%s ORDER BY created_at DESC",
        (user["id"],)
    )
    tickets = cur.fetchall()
    cur.close()
    return render_template("support.html", user=user, tickets=tickets)


# ------------------------------------------------------------------
# Add Money (simulated cash/UPI deposit — lets the demo balance grow)
# ------------------------------------------------------------------
@app.route("/add-money", methods=["GET", "POST"])
@login_required
def add_money():
    user = current_user()

    if request.method == "POST":
        amount  = request.form.get("amount", "0")
        method  = request.form.get("method", "UPI")

        try:
            amount = float(amount)
            if amount <= 0:
                raise ValueError
        except ValueError:
            flash("Please enter a valid amount.", "error")
            return redirect(url_for("add_money"))

        if amount > 200000:
            flash("Maximum self-deposit per transaction is ₹2,00,000.", "error")
            return redirect(url_for("add_money"))

        ref = generate_reference()
        conn = get_db()
        cur = conn.cursor()
        try:
            cur.execute("UPDATE users SET balance = balance + %s WHERE id=%s", (amount, user["id"]))
            cur.execute(
                """INSERT INTO transactions (user_id, description, category, amount, txn_type, reference_no)
                   VALUES (%s, %s, %s, %s, 'credit', %s)""",
                (user["id"], f"Money added via {method}", "Deposit", amount, ref)
            )
            log_activity(conn, user["id"], f"Added ₹{amount:,.2f} via {method} (Ref: {ref})")
            conn.commit()
            flash(f"₹{amount:,.2f} added to your account successfully. Ref: {ref}", "success")
        except mysql.connector.Error as err:
            conn.rollback()
            flash(f"Could not add money: {err}", "error")
        finally:
            cur.close()

        return redirect(url_for("dashboard"))

    return render_template("add_money.html", user=user)


# ------------------------------------------------------------------
# Fixed Deposits
# ------------------------------------------------------------------
FD_RATE_BY_TENURE = {6: 6.0, 12: 6.75, 24: 7.0, 36: 7.25, 60: 7.5}


@app.route("/fixed-deposits", methods=["GET", "POST"])
@login_required
def fixed_deposits():
    user = current_user()
    conn = get_db()
    cur = conn.cursor(dictionary=True)

    if request.method == "POST":
        amount = request.form.get("principal", "0")
        tenure = request.form.get("tenure_months", "12")

        try:
            amount = float(amount)
            tenure = int(tenure)
        except ValueError:
            flash("Please enter valid FD details.", "error")
            cur.close()
            return redirect(url_for("fixed_deposits"))

        if amount < 1000:
            flash("Minimum FD amount is ₹1,000.", "error")
            cur.close()
            return redirect(url_for("fixed_deposits"))

        if amount > float(user["balance"]):
            flash("Insufficient balance to open this FD.", "error")
            cur.close()
            return redirect(url_for("fixed_deposits"))

        rate = FD_RATE_BY_TENURE.get(tenure, 6.75)
        maturity_amount = amount * (1 + (rate / 100) * (tenure / 12))
        maturity_date = (datetime.now().date().replace(day=1))
        # add tenure months (simple month math without extra deps)
        month = maturity_date.month - 1 + tenure
        year = maturity_date.year + month // 12
        month = month % 12 + 1
        day = min(datetime.now().day, 28)
        maturity_date = date(year, month, day)

        fd_number = "FD" + "".join(random.choices(string.digits, k=10))

        try:
            c = conn.cursor()
            c.execute("UPDATE users SET balance = balance - %s WHERE id=%s", (amount, user["id"]))
            c.execute(
                """INSERT INTO fixed_deposits (user_id, fd_number, principal, interest_rate,
                   tenure_months, maturity_amount, maturity_date)
                   VALUES (%s,%s,%s,%s,%s,%s,%s)""",
                (user["id"], fd_number, amount, rate, tenure, maturity_amount, maturity_date)
            )
            c.execute(
                """INSERT INTO transactions (user_id, description, category, amount, txn_type, reference_no)
                   VALUES (%s, %s, 'Fixed Deposit', %s, 'debit', %s)""",
                (user["id"], f"Fixed Deposit opened ({fd_number})", amount, fd_number)
            )
            log_activity(conn, user["id"], f"Opened Fixed Deposit {fd_number} for ₹{amount:,.2f}")
            conn.commit()
            c.close()
            flash(f"Fixed Deposit {fd_number} opened for ₹{amount:,.2f} at {rate}% p.a.", "success")
        except mysql.connector.Error as err:
            conn.rollback()
            flash(f"Could not open FD: {err}", "error")

        cur.close()
        return redirect(url_for("fixed_deposits"))

    cur.execute(
        "SELECT * FROM fixed_deposits WHERE user_id=%s ORDER BY created_at DESC",
        (user["id"],)
    )
    deposits = cur.fetchall()
    cur.close()
    return render_template(
        "fixed_deposits.html", user=user, deposits=deposits,
        rates=FD_RATE_BY_TENURE
    )


# ------------------------------------------------------------------
# Recurring Deposits
# ------------------------------------------------------------------
RD_RATE_BY_TENURE = {12: 6.25, 24: 6.5, 36: 6.75, 60: 7.0}


@app.route("/recurring-deposits", methods=["GET", "POST"])
@login_required
def recurring_deposits():
    user = current_user()
    conn = get_db()
    cur = conn.cursor(dictionary=True)

    if request.method == "POST":
        monthly = request.form.get("monthly_amount", "0")
        tenure  = request.form.get("tenure_months", "12")

        try:
            monthly = float(monthly)
            tenure  = int(tenure)
        except ValueError:
            flash("Please enter valid RD details.", "error")
            cur.close()
            return redirect(url_for("recurring_deposits"))

        if monthly < 100:
            flash("Minimum monthly RD installment is ₹100.", "error")
            cur.close()
            return redirect(url_for("recurring_deposits"))

        if monthly > float(user["balance"]):
            flash("Insufficient balance for the first installment.", "error")
            cur.close()
            return redirect(url_for("recurring_deposits"))

        rate = RD_RATE_BY_TENURE.get(tenure, 6.5)
        # simple approximate maturity value for a recurring deposit
        total_principal = monthly * tenure
        maturity_amount = total_principal * (1 + (rate / 100) * ((tenure + 1) / 24))
        maturity_date = (datetime.now().date().replace(day=1))
        month = maturity_date.month - 1 + tenure
        year = maturity_date.year + month // 12
        month = month % 12 + 1
        day = min(datetime.now().day, 28)
        maturity_date = date(year, month, day)

        rd_number = "RD" + "".join(random.choices(string.digits, k=10))

        try:
            c = conn.cursor()
            c.execute("UPDATE users SET balance = balance - %s WHERE id=%s", (monthly, user["id"]))
            c.execute(
                """INSERT INTO recurring_deposits (user_id, rd_number, monthly_amount, interest_rate,
                   tenure_months, installments_paid, maturity_amount, maturity_date)
                   VALUES (%s,%s,%s,%s,%s,1,%s,%s)""",
                (user["id"], rd_number, monthly, rate, tenure, maturity_amount, maturity_date)
            )
            c.execute(
                """INSERT INTO transactions (user_id, description, category, amount, txn_type, reference_no)
                   VALUES (%s, %s, 'Recurring Deposit', %s, 'debit', %s)""",
                (user["id"], f"Recurring Deposit opened ({rd_number}) — installment 1", monthly, rd_number)
            )
            log_activity(conn, user["id"], f"Opened Recurring Deposit {rd_number} at ₹{monthly:,.2f}/month")
            conn.commit()
            c.close()
            flash(f"Recurring Deposit {rd_number} opened — ₹{monthly:,.2f}/month at {rate}% p.a.", "success")
        except mysql.connector.Error as err:
            conn.rollback()
            flash(f"Could not open RD: {err}", "error")

        cur.close()
        return redirect(url_for("recurring_deposits"))

    cur.execute(
        "SELECT * FROM recurring_deposits WHERE user_id=%s ORDER BY created_at DESC",
        (user["id"],)
    )
    deposits = cur.fetchall()
    cur.close()
    return render_template(
        "recurring_deposits.html", user=user, deposits=deposits,
        rates=RD_RATE_BY_TENURE
    )


@app.route("/recurring-deposits/<int:rd_id>/pay-installment", methods=["POST"])
@login_required
def pay_rd_installment(rd_id):
    user = current_user()
    conn = get_db()
    cur = conn.cursor(dictionary=True)
    cur.execute(
        "SELECT * FROM recurring_deposits WHERE id=%s AND user_id=%s AND status='Active'",
        (rd_id, user["id"])
    )
    rd = cur.fetchone()

    if not rd:
        cur.close()
        flash("Recurring deposit not found.", "error")
        return redirect(url_for("recurring_deposits"))

    if rd["installments_paid"] >= rd["tenure_months"]:
        cur.close()
        flash("This RD has already received all its installments.", "warning")
        return redirect(url_for("recurring_deposits"))

    if float(rd["monthly_amount"]) > float(user["balance"]):
        cur.close()
        flash("Insufficient balance to pay this installment.", "error")
        return redirect(url_for("recurring_deposits"))

    try:
        c = conn.cursor()
        c.execute("UPDATE users SET balance = balance - %s WHERE id=%s", (rd["monthly_amount"], user["id"]))
        new_count = rd["installments_paid"] + 1
        status = "Matured" if new_count >= rd["tenure_months"] else "Active"
        c.execute(
            "UPDATE recurring_deposits SET installments_paid=%s, status=%s WHERE id=%s",
            (new_count, status, rd_id)
        )
        c.execute(
            """INSERT INTO transactions (user_id, description, category, amount, txn_type, reference_no)
               VALUES (%s, %s, 'Recurring Deposit', %s, 'debit', %s)""",
            (user["id"], f"RD installment {new_count}/{rd['tenure_months']} ({rd['rd_number']})",
             rd["monthly_amount"], rd["rd_number"])
        )
        log_activity(conn, user["id"], f"Paid RD installment {new_count} for {rd['rd_number']}")
        conn.commit()
        c.close()
        flash(f"Installment {new_count}/{rd['tenure_months']} paid for {rd['rd_number']}.", "success")
    except mysql.connector.Error as err:
        conn.rollback()
        flash(f"Could not process installment: {err}", "error")
    finally:
        cur.close()

    return redirect(url_for("recurring_deposits"))


# ------------------------------------------------------------------
# Virtual Debit Cards
# ------------------------------------------------------------------
@app.route("/cards", methods=["GET", "POST"])
@login_required
def cards():
    user = current_user()
    conn = get_db()
    cur = conn.cursor(dictionary=True)

    if request.method == "POST":
        action = request.form.get("action")

        if action == "issue":
            cur.execute("SELECT COUNT(*) AS cnt FROM cards WHERE user_id=%s", (user["id"],))
            if cur.fetchone()["cnt"] >= 3:
                flash("You can have a maximum of 3 virtual cards.", "error")
            else:
                card_number = generate_card_number()
                cvv = "".join(random.choices(string.digits, k=3))
                expiry = datetime.now()
                expiry_year = expiry.year + 5
                c = conn.cursor()
                c.execute(
                    """INSERT INTO cards (user_id, card_number, card_holder, expiry_month,
                       expiry_year, cvv_hash) VALUES (%s,%s,%s,%s,%s,%s)""",
                    (user["id"], card_number, user["full_name"].upper(),
                     expiry.month, expiry_year, generate_password_hash(cvv))
                )
                log_activity(conn, user["id"], f"Issued new virtual card ending {card_number[-4:]}")
                conn.commit()
                c.close()
                flash(f"Virtual debit card issued. CVV: {cvv} (shown once — store it safely).", "success")

        elif action == "toggle_freeze":
            card_id = request.form.get("card_id")
            c = conn.cursor()
            c.execute(
                "UPDATE cards SET is_frozen = NOT is_frozen WHERE id=%s AND user_id=%s",
                (card_id, user["id"])
            )
            conn.commit()
            c.close()
            log_activity(conn, user["id"], f"Toggled freeze state on card id {card_id}")
            conn.commit()
            flash("Card status updated.", "success")

        cur.close()
        return redirect(url_for("cards"))

    cur.execute("SELECT * FROM cards WHERE user_id=%s ORDER BY created_at DESC", (user["id"],))
    card_list = cur.fetchall()
    cur.close()
    return render_template("cards.html", user=user, cards=card_list)


# ------------------------------------------------------------------
# Account Activity / Audit Log
# ------------------------------------------------------------------
@app.route("/activity")
@login_required
def activity():
    user = current_user()
    page = int(request.args.get("page", 1))
    per_page = 25
    offset = (page - 1) * per_page

    conn = get_db()
    cur = conn.cursor(dictionary=True)
    cur.execute("SELECT COUNT(*) AS cnt FROM audit_logs WHERE user_id=%s", (user["id"],))
    total = cur.fetchone()["cnt"]
    cur.execute(
        "SELECT * FROM audit_logs WHERE user_id=%s ORDER BY created_at DESC LIMIT %s OFFSET %s",
        (user["id"], per_page, offset)
    )
    logs = cur.fetchall()
    cur.close()

    total_pages = max((total + per_page - 1) // per_page, 1)
    return render_template(
        "activity.html", user=user, logs=logs,
        page=page, total_pages=total_pages, total=total
    )


# ------------------------------------------------------------------
# Error handlers
# ------------------------------------------------------------------
@app.errorhandler(404)
def not_found(e):
    return render_template("404.html"), 404


@app.errorhandler(413)
def file_too_large(e):
    flash(f"File is too large. Maximum size is {MAX_FILE_SIZE_MB}MB.", "error")
    return redirect(url_for("upload"))


# ==================================================================
# v4.0 NEW FEATURES
# ==================================================================

# ------------------------------------------------------------------
# 1. BILL PAYMENTS
# ------------------------------------------------------------------
BILL_CATEGORIES = {
    "Electricity": ["BESCOM", "MSEDCL", "TSSPDCL", "CESC"],
    "Water":       ["BWSSB", "MJB", "HMWSSB"],
    "Gas":         ["Indane", "HP Gas", "Bharat Gas"],
    "Mobile":      ["Airtel", "Jio", "BSNL", "Vi"],
    "DTH":         ["Tata Play", "Dish TV", "Airtel DTH", "Sun Direct"],
    "Broadband":   ["ACT", "Airtel Fiber", "BSNL Fiber", "Jio Fiber"],
}

@app.route("/bill-payments", methods=["GET", "POST"])
@login_required
def bill_payments():
    user = current_user()
    conn = get_db()
    cur  = conn.cursor(dictionary=True)

    if request.method == "POST":
        category = request.form.get("category", "")
        provider = request.form.get("provider", "")
        consumer = request.form.get("consumer_number", "").strip()
        amount   = request.form.get("amount", "0")

        try:
            amount = float(amount)
            if amount <= 0:
                raise ValueError
        except ValueError:
            flash("Enter a valid amount.", "error")
            cur.close()
            return redirect(url_for("bill_payments"))

        if amount > float(user["balance"]):
            flash("Insufficient balance.", "error")
            cur.close()
            return redirect(url_for("bill_payments"))

        ref = generate_reference()
        try:
            c = conn.cursor()
            c.execute("UPDATE users SET balance = balance - %s WHERE id=%s", (amount, user["id"]))
            c.execute(
                """INSERT INTO transactions (user_id, description, category, amount, txn_type, reference_no)
                   VALUES (%s,%s,'Bill Payment',%s,'debit',%s)""",
                (user["id"], f"{category} bill — {provider} ({consumer})", amount, ref)
            )
            c.execute(
                """INSERT INTO bill_payments (user_id, category, provider, consumer_number, amount, reference_no)
                   VALUES (%s,%s,%s,%s,%s,%s)""",
                (user["id"], category, provider, consumer, amount, ref)
            )
            log_activity(conn, user["id"], f"Paid {category} bill ₹{amount:,.2f} to {provider} (Ref:{ref})")
            conn.commit(); c.close()
            flash(f"₹{amount:,.2f} paid to {provider} successfully. Ref: {ref}", "success")
        except mysql.connector.Error as err:
            conn.rollback()
            flash(f"Payment failed: {err}", "error")
        cur.close()
        return redirect(url_for("bill_payments"))

    cur.execute(
        "SELECT * FROM bill_payments WHERE user_id=%s ORDER BY paid_at DESC LIMIT 20",
        (user["id"],)
    )
    history = cur.fetchall()
    cur.close()
    return render_template("bill_payments.html", user=user,
                           bill_categories=BILL_CATEGORIES, history=history)


# ------------------------------------------------------------------
# 2. SPENDING ANALYTICS
# ------------------------------------------------------------------
@app.route("/analytics")
@login_required
def analytics():
    user = current_user()
    conn = get_db()
    cur  = conn.cursor(dictionary=True)

    # Category-wise spending (last 90 days)
    cur.execute("""
        SELECT category, SUM(amount) AS total
        FROM transactions
        WHERE user_id=%s AND txn_type='debit'
          AND created_at >= DATE_SUB(NOW(), INTERVAL 90 DAY)
        GROUP BY category ORDER BY total DESC
    """, (user["id"],))
    category_spend = cur.fetchall()

    # Monthly trend (last 6 months) — credits vs debits
    cur.execute("""
        SELECT DATE_FORMAT(created_at,'%%Y-%%m') AS month,
               SUM(CASE WHEN txn_type='credit' THEN amount ELSE 0 END) AS credits,
               SUM(CASE WHEN txn_type='debit'  THEN amount ELSE 0 END) AS debits
        FROM transactions
        WHERE user_id=%s AND created_at >= DATE_SUB(NOW(), INTERVAL 6 MONTH)
        GROUP BY month ORDER BY month
    """, (user["id"],))
    monthly_trend = cur.fetchall()

    # Top 5 spend categories for donut
    cur.execute("""
        SELECT category, SUM(amount) AS total
        FROM transactions
        WHERE user_id=%s AND txn_type='debit'
          AND created_at >= DATE_SUB(NOW(), INTERVAL 30 DAY)
        GROUP BY category ORDER BY total DESC LIMIT 5
    """, (user["id"],))
    donut_data = cur.fetchall()

    # Daily spend this month
    cur.execute("""
        SELECT DAY(created_at) AS day, SUM(amount) AS total
        FROM transactions
        WHERE user_id=%s AND txn_type='debit'
          AND MONTH(created_at)=MONTH(NOW()) AND YEAR(created_at)=YEAR(NOW())
        GROUP BY day ORDER BY day
    """, (user["id"],))
    daily_spend = cur.fetchall()

    # ---- v5.0 AI Insights: next-month forecast + anomaly detection ----
    cur.execute("""
        SELECT amount, description, category, created_at FROM transactions
        WHERE user_id=%s AND txn_type='debit'
          AND created_at >= DATE_SUB(NOW(), INTERVAL 90 DAY)
    """, (user["id"],))
    recent_debits = cur.fetchall()

    amounts = [float(r["amount"]) for r in recent_debits]
    if len(amounts) >= 2:
        mean_amt = statistics.mean(amounts)
        stdev_amt = statistics.pstdev(amounts)
    elif amounts:
        mean_amt, stdev_amt = amounts[0], 0
    else:
        mean_amt, stdev_amt = 0, 0

    monthly_totals = [float(m["debits"]) for m in monthly_trend] if monthly_trend else []
    if len(monthly_totals) >= 2:
        forecast_next_month = round(statistics.mean(monthly_totals[-3:]), 2)
        trend_delta = monthly_totals[-1] - monthly_totals[-2]
        trend_direction = "up" if trend_delta > 0 else "down" if trend_delta < 0 else "flat"
    elif monthly_totals:
        forecast_next_month = round(monthly_totals[-1], 2)
        trend_direction = "flat"
    else:
        forecast_next_month = 0
        trend_direction = "flat"

    anomaly_threshold = mean_amt + 2 * stdev_amt
    anomalies = sorted(
        [r for r in recent_debits if stdev_amt > 0 and float(r["amount"]) > anomaly_threshold],
        key=lambda r: float(r["amount"]), reverse=True
    )[:5]

    cur.close()
    return render_template("analytics.html", user=user,
                           category_spend=category_spend,
                           monthly_trend=monthly_trend,
                           donut_data=donut_data,
                           daily_spend=daily_spend,
                           forecast_next_month=forecast_next_month,
                           trend_direction=trend_direction,
                           anomalies=anomalies,
                           avg_transaction=round(mean_amt, 2))


# ------------------------------------------------------------------
# 3. SAVINGS GOALS
# ------------------------------------------------------------------
@app.route("/savings-goals", methods=["GET", "POST"])
@login_required
def savings_goals():
    user = current_user()
    conn = get_db()
    cur  = conn.cursor(dictionary=True)

    if request.method == "POST":
        action = request.form.get("action")

        if action == "create":
            name       = request.form.get("name", "").strip()
            target     = request.form.get("target_amount", "0")
            deadline   = request.form.get("deadline", "")
            try:
                target = float(target)
                if target <= 0: raise ValueError
            except ValueError:
                flash("Enter a valid target amount.", "error")
                cur.close()
                return redirect(url_for("savings_goals"))

            c = conn.cursor()
            c.execute(
                """INSERT INTO savings_goals (user_id, name, target_amount, deadline)
                   VALUES (%s,%s,%s,%s)""",
                (user["id"], name, target, deadline or None)
            )
            conn.commit(); c.close()
            log_activity(conn, user["id"], f"Created savings goal: {name} (₹{target:,.2f})")
            conn.commit()
            flash(f"Savings goal '{name}' created!", "success")

        elif action == "contribute":
            goal_id = request.form.get("goal_id")
            amount  = request.form.get("amount", "0")
            try:
                amount = float(amount)
                if amount <= 0: raise ValueError
            except ValueError:
                flash("Enter a valid contribution amount.", "error")
                cur.close()
                return redirect(url_for("savings_goals"))

            if amount > float(user["balance"]):
                flash("Insufficient balance.", "error")
                cur.close()
                return redirect(url_for("savings_goals"))

            cur.execute("SELECT * FROM savings_goals WHERE id=%s AND user_id=%s", (goal_id, user["id"]))
            goal = cur.fetchone()
            if not goal:
                flash("Goal not found.", "error")
                cur.close()
                return redirect(url_for("savings_goals"))

            new_saved = float(goal["saved_amount"]) + amount
            status = "Achieved" if new_saved >= float(goal["target_amount"]) else "Active"
            ref = generate_reference()
            c = conn.cursor()
            c.execute("UPDATE users SET balance = balance - %s WHERE id=%s", (amount, user["id"]))
            c.execute(
                "UPDATE savings_goals SET saved_amount=%s, status=%s WHERE id=%s",
                (new_saved, status, goal_id)
            )
            c.execute(
                """INSERT INTO transactions (user_id, description, category, amount, txn_type, reference_no)
                   VALUES (%s,%s,'Savings Goal',%s,'debit',%s)""",
                (user["id"], f"Contribution to goal: {goal['name']}", amount, ref)
            )
            log_activity(conn, user["id"], f"Contributed ₹{amount:,.2f} to savings goal '{goal['name']}'")
            conn.commit(); c.close()
            flash(f"₹{amount:,.2f} added to '{goal['name']}'!" +
                  (" 🎉 Goal achieved!" if status == "Achieved" else ""), "success")

        cur.close()
        return redirect(url_for("savings_goals"))

    cur.execute(
        "SELECT * FROM savings_goals WHERE user_id=%s ORDER BY created_at DESC",
        (user["id"],)
    )
    goals = cur.fetchall()
    cur.close()
    return render_template("savings_goals.html", user=user, goals=goals)


# ------------------------------------------------------------------
# 4. CHEQUE MANAGEMENT
# ------------------------------------------------------------------
@app.route("/cheques", methods=["GET", "POST"])
@login_required
def cheques():
    user = current_user()
    conn = get_db()
    cur  = conn.cursor(dictionary=True)

    if request.method == "POST":
        action = request.form.get("action")

        if action == "request":
            book_type = request.form.get("book_type", "25 leaves")
            address   = request.form.get("delivery_address", "").strip()
            if not address:
                flash("Delivery address is required.", "error")
                cur.close()
                return redirect(url_for("cheques"))
            c = conn.cursor()
            c.execute(
                """INSERT INTO cheque_books (user_id, book_type, delivery_address)
                   VALUES (%s,%s,%s)""",
                (user["id"], book_type, address)
            )
            log_activity(conn, user["id"], f"Requested cheque book ({book_type})")
            conn.commit(); c.close()
            flash(f"Cheque book ({book_type}) requested. Delivery in 5–7 working days.", "success")

        elif action == "stop":
            cheque_no = request.form.get("cheque_number", "").strip()
            reason    = request.form.get("reason", "").strip()
            if not cheque_no:
                flash("Cheque number is required.", "error")
                cur.close()
                return redirect(url_for("cheques"))
            c = conn.cursor()
            c.execute(
                """INSERT INTO stop_cheques (user_id, cheque_number, reason)
                   VALUES (%s,%s,%s)""",
                (user["id"], cheque_no, reason)
            )
            log_activity(conn, user["id"], f"Stop payment issued for cheque #{cheque_no}")
            conn.commit(); c.close()
            flash(f"Stop payment request placed for cheque #{cheque_no}.", "success")

        cur.close()
        return redirect(url_for("cheques"))

    cur.execute(
        "SELECT * FROM cheque_books WHERE user_id=%s ORDER BY requested_at DESC",
        (user["id"],)
    )
    books = cur.fetchall()
    cur.execute(
        "SELECT * FROM stop_cheques WHERE user_id=%s ORDER BY stopped_at DESC",
        (user["id"],)
    )
    stopped = cur.fetchall()
    cur.close()
    return render_template("cheques.html", user=user, books=books, stopped=stopped)


# ------------------------------------------------------------------
# 5. NOTIFICATIONS CENTER
# ------------------------------------------------------------------
@app.route("/notifications")
@login_required
def notifications():
    user = current_user()
    conn = get_db()
    cur  = conn.cursor(dictionary=True)

    cur.execute(
        "SELECT * FROM notifications WHERE user_id=%s ORDER BY created_at DESC LIMIT 50",
        (user["id"],)
    )
    notifs = cur.fetchall()

    # Mark all as read
    conn.cursor().execute(
        "UPDATE notifications SET is_read=1 WHERE user_id=%s AND is_read=0",
        (user["id"],)
    )
    conn.commit()
    cur.close()
    return render_template("notifications.html", user=user, notifs=notifs)


@app.route("/notifications/unread-count")
@login_required
def notif_unread_count():
    conn = get_db()
    cur  = conn.cursor()
    cur.execute(
        "SELECT COUNT(*) FROM notifications WHERE user_id=%s AND is_read=0",
        (session["user_id"],)
    )
    count = cur.fetchone()[0]
    cur.close()
    return jsonify({"count": count})


def push_notification(conn, user_id, title, message, notif_type="info"):
    """Helper: insert a notification row."""
    try:
        c = conn.cursor()
        c.execute(
            """INSERT INTO notifications (user_id, title, message, notif_type)
               VALUES (%s,%s,%s,%s)""",
            (user_id, title, message, notif_type)
        )
        c.close()
    except mysql.connector.Error:
        pass


# ------------------------------------------------------------------
# 6. UPI QR CODE GENERATOR
# ------------------------------------------------------------------
@app.route("/upi-qr")
@login_required
def upi_qr():
    user = current_user()
    # Build a UPI deep-link string (demo, not a real VPA)
    upi_id = f"{user['account_number'].lower()}@rbgabank"
    upi_string = (
        f"upi://pay?pa={upi_id}"
        f"&pn={user['full_name'].replace(' ', '%20')}"
        f"&cu=INR"
    )
    return render_template("upi_qr.html", user=user,
                           upi_id=upi_id, upi_string=upi_string)


# ------------------------------------------------------------------
# 7. RBGA AI ASSISTANT
# ------------------------------------------------------------------
@app.route("/ai-assistant")
@login_required
def ai_assistant():
    user = current_user()
    return render_template("ai_assistant.html", user=user)


@app.route("/api/ai-assistant", methods=["POST"])
@login_required
def api_ai_assistant():
    user = current_user()
    conn = get_db()
    data = request.get_json(silent=True) or request.form
    message = (data.get("message") or "").strip()[:300]
    result = ai_assistant_reply(user, conn, message)
    return jsonify(result)


# ------------------------------------------------------------------
# 8. ECO BANKING — carbon footprint insights
# ------------------------------------------------------------------
@app.route("/eco-banking")
@login_required
def eco_banking():
    user = current_user()
    conn = get_db()
    cur = conn.cursor(dictionary=True)

    cur.execute("""
        SELECT category, SUM(amount) AS total
        FROM transactions
        WHERE user_id=%s AND txn_type='debit'
          AND created_at >= DATE_SUB(NOW(), INTERVAL 90 DAY)
        GROUP BY category ORDER BY total DESC
    """, (user["id"],))
    category_spend = cur.fetchall()
    cur.close()

    breakdown = []
    total_co2 = 0.0
    total_spend = 0.0
    for row in category_spend:
        factor = CO2_FACTOR_PER_1000.get(row["category"], CO2_FACTOR_PER_1000["default"])
        co2 = (float(row["total"]) / 1000.0) * factor
        total_co2 += co2
        total_spend += float(row["total"])
        breakdown.append({"category": row["category"], "spend": float(row["total"]),
                           "co2": round(co2, 2)})

    breakdown.sort(key=lambda r: r["co2"], reverse=True)
    trees_equivalent = round(total_co2 / TREE_ABSORPTION_KG_PER_YEAR, 2)

    # Eco score: lower CO2-per-rupee-spent is better. Benchmark ~5 kg / ₹1000.
    intensity = (total_co2 / total_spend * 1000) if total_spend else 0
    eco_score = max(0, min(100, round(100 - (intensity / 18.0 * 100))))

    tips = [
        "Pay bills and recharge digitally — it's already one of your lowest-carbon spend categories.",
        "Bundle errands that involve fuel/travel spending to cut emissions per trip.",
        "Choose digital statements and e-receipts instead of printed copies.",
        "Set a savings goal instead of impulse shopping to reduce high-footprint categories.",
        "Offset what you can't reduce — many RBGA partners support verified carbon offset programs.",
    ]

    return render_template("eco_banking.html", user=user, breakdown=breakdown,
                           total_co2=round(total_co2, 2), trees_equivalent=trees_equivalent,
                           eco_score=eco_score, tips=tips, total_spend=total_spend)


# ------------------------------------------------------------------
# 9. SMART INVEST HUB — virtual portfolio
# ------------------------------------------------------------------
@app.route("/invest", methods=["GET", "POST"])
@login_required
def invest():
    user = current_user()
    conn = get_db()
    cur = conn.cursor(dictionary=True)

    if request.method == "POST":
        action = request.form.get("action")
        code = request.form.get("instrument_code", "").upper()
        amount_raw = request.form.get("amount", "0")

        if code not in INVESTMENT_INSTRUMENTS:
            flash("Unknown instrument.", "error")
            cur.close()
            return redirect(url_for("invest"))

        try:
            amount = float(amount_raw)
            if amount <= 0:
                raise ValueError
        except ValueError:
            flash("Enter a valid amount.", "error")
            cur.close()
            return redirect(url_for("invest"))

        price = instrument_price(code)
        units = round(amount / price, 6)
        ref = generate_reference()

        if action == "buy":
            if amount > float(user["balance"]):
                flash("Insufficient balance for this investment.", "error")
                cur.close()
                return redirect(url_for("invest"))

            cur.execute(
                "SELECT * FROM investment_holdings WHERE user_id=%s AND instrument_code=%s",
                (user["id"], code)
            )
            holding = cur.fetchone()

            c = conn.cursor()
            c.execute("UPDATE users SET balance = balance - %s WHERE id=%s", (amount, user["id"]))

            if holding:
                new_units = float(holding["units"]) + units
                new_invested = float(holding["invested_amount"]) + amount
                new_avg = new_invested / new_units if new_units else 0
                c.execute(
                    """UPDATE investment_holdings
                       SET units=%s, avg_price=%s, invested_amount=%s, updated_at=NOW()
                       WHERE id=%s""",
                    (new_units, new_avg, new_invested, holding["id"])
                )
            else:
                c.execute(
                    """INSERT INTO investment_holdings
                       (user_id, instrument_code, instrument_name, units, avg_price, invested_amount)
                       VALUES (%s,%s,%s,%s,%s,%s)""",
                    (user["id"], code, INVESTMENT_INSTRUMENTS[code]["name"], units, price, amount)
                )

            c.execute(
                """INSERT INTO investment_transactions
                   (user_id, instrument_code, txn_type, units, price, amount, reference_no)
                   VALUES (%s,%s,'buy',%s,%s,%s,%s)""",
                (user["id"], code, units, price, amount, ref)
            )
            c.execute(
                """INSERT INTO transactions (user_id, description, category, amount, txn_type, reference_no)
                   VALUES (%s,%s,'Investment',%s,'debit',%s)""",
                (user["id"], f"Invested in {INVESTMENT_INSTRUMENTS[code]['name']}", amount, ref)
            )
            log_activity(conn, user["id"], f"Invested ₹{amount:,.2f} in {code} @ ₹{price:,.2f}")
            conn.commit(); c.close()
            flash(f"Invested ₹{amount:,.2f} in {INVESTMENT_INSTRUMENTS[code]['name']} "
                  f"({units:.4f} units @ ₹{price:,.2f}).", "success")

        elif action == "sell":
            cur.execute(
                "SELECT * FROM investment_holdings WHERE user_id=%s AND instrument_code=%s",
                (user["id"], code)
            )
            holding = cur.fetchone()
            if not holding or float(holding["units"]) <= 0:
                flash("You don't hold any units of this instrument.", "error")
                cur.close()
                return redirect(url_for("invest"))

            sell_units = round(amount / price, 6)
            if sell_units > float(holding["units"]):
                flash("You can't sell more units than you hold. Enter a smaller amount.", "error")
                cur.close()
                return redirect(url_for("invest"))

            new_units = float(holding["units"]) - sell_units
            invested_reduction = float(holding["avg_price"]) * sell_units
            new_invested = max(0.0, float(holding["invested_amount"]) - invested_reduction)

            c = conn.cursor()
            c.execute("UPDATE users SET balance = balance + %s WHERE id=%s", (amount, user["id"]))
            c.execute(
                "UPDATE investment_holdings SET units=%s, invested_amount=%s, updated_at=NOW() WHERE id=%s",
                (new_units, new_invested, holding["id"])
            )
            c.execute(
                """INSERT INTO investment_transactions
                   (user_id, instrument_code, txn_type, units, price, amount, reference_no)
                   VALUES (%s,%s,'sell',%s,%s,%s,%s)""",
                (user["id"], code, sell_units, price, amount, ref)
            )
            c.execute(
                """INSERT INTO transactions (user_id, description, category, amount, txn_type, reference_no)
                   VALUES (%s,%s,'Investment',%s,'credit',%s)""",
                (user["id"], f"Redeemed {INVESTMENT_INSTRUMENTS[code]['name']}", amount, ref)
            )
            log_activity(conn, user["id"], f"Redeemed ₹{amount:,.2f} from {code} @ ₹{price:,.2f}")
            conn.commit(); c.close()
            flash(f"Redeemed ₹{amount:,.2f} from {INVESTMENT_INSTRUMENTS[code]['name']}.", "success")

        cur.close()
        return redirect(url_for("invest"))

    cur.execute("SELECT * FROM investment_holdings WHERE user_id=%s ORDER BY created_at", (user["id"],))
    holdings = cur.fetchall()
    cur.execute(
        "SELECT * FROM investment_transactions WHERE user_id=%s ORDER BY created_at DESC LIMIT 15",
        (user["id"],)
    )
    history = cur.fetchall()
    cur.close()

    instruments = []
    portfolio_value = 0.0
    portfolio_invested = 0.0
    for code, info in INVESTMENT_INSTRUMENTS.items():
        price = instrument_price(code)
        prev = instrument_prev_price(code)
        change_pct = ((price - prev) / prev * 100) if prev else 0
        instruments.append({"code": code, "price": price, "change_pct": round(change_pct, 2), **info})

    for h in holdings:
        cur_price = instrument_price(h["instrument_code"])
        h["current_price"] = cur_price
        h["current_value"] = round(float(h["units"]) * cur_price, 2)
        h["gain_loss"] = round(h["current_value"] - float(h["invested_amount"]), 2)
        h["gain_loss_pct"] = round((h["gain_loss"] / float(h["invested_amount"]) * 100), 2) if float(h["invested_amount"]) else 0
        portfolio_value += h["current_value"]
        portfolio_invested += float(h["invested_amount"])

    return render_template("invest.html", user=user, instruments=instruments, holdings=holdings,
                           history=history, portfolio_value=round(portfolio_value, 2),
                           portfolio_invested=round(portfolio_invested, 2),
                           portfolio_gain=round(portfolio_value - portfolio_invested, 2))


if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=5000)
