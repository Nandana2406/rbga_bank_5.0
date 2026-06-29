# Running RBGA Bank in VS Code

The original instructions only said `pip install flask`, which is why the
app wouldn't start: this project needs a **MySQL database**, not just Flask.
Below is the complete, corrected process.

> **Upgrading from v2.0?** Skip to "Upgrading an existing database" near
> the bottom — don't re-run `schema.sql` on a database that already has data.

## 0. Prerequisites

- Python 3.10+ installed
- **MySQL Server** installed and running (MySQL Community Server, XAMPP,
  or Docker — any of these work)
- VS Code with the Python extension

## 1. Open the folder

Open the `rbga_bank` folder in VS Code (this folder — not its parent).

## 2. Create and activate a virtual environment

```
python -m venv venv
```

Activate it:
- Windows: `venv\Scripts\activate`
- macOS/Linux: `source venv/bin/activate`

VS Code may prompt "Select Interpreter" — pick the `venv` one.

## 3. Install dependencies

```
pip install -r requirements.txt
```

(Not just `pip install flask` — the app also needs `mysql-connector-python`
and `python-dotenv`, which are why it was crashing on `import`.)

## 4. Set up the database

Create the MySQL database and tables (12 tables as of v3.0 — adds Fixed
Deposits, Recurring Deposits, OTP verifications, audit logs, and cards):

```
mysql -u root -p < schema.sql
```

Then add the v4.0 feature tables (Bill Payments, Savings Goals, Cheque
Books, Stop Cheques, Notifications) and the v5.0 feature tables (Trusted
Devices for Face ID/Touch ID, Smart Invest Hub holdings & history).
Either run the SQL files directly:

```
mysql -u root -p < schema_v4.sql
mysql -u root -p < schema_v5.sql
```

or just run `python migrate.py` after installing dependencies in step 6
below — it creates all of these automatically and is safe to run more
than once.

## 5. Configure your `.env` file

A `.env` file has already been created for you from `.env.example`.
Open it and set `DB_PASSWORD` to your actual MySQL root password
(leave it blank only if your MySQL root user has no password):

```
SECRET_KEY=<already filled in>
DB_HOST=localhost
DB_USER=root
DB_PASSWORD=your_mysql_password_here
DB_NAME=rbga_bank
```

## 6. Verify the database connection (recommended)

Before running the full app, sanity-check your DB setup:

```
python test_db.py
```

This confirms MySQL is reachable, the database exists, and all expected
tables/columns are present. If it reports missing columns, run:

```
python migrate.py
```

## 7. Run the app

```
python app.py
```

## 8. Open in browser

```
http://127.0.0.1:5000
```

## 9. Using OTP-secured transfers

Any transfer of ₹10,000 or more requires a one-time password. This is a
demo — there's no real SMS/email gateway — so **the OTP is printed to the
terminal** where `python app.py` is running. Check that terminal window
after submitting a large transfer, then enter the 6-digit code on the
verification page.

---

## Upgrading an existing database (v2.0 → v3.0)

If you already have a `rbga_bank` database from before with real data in
it, **do not** re-run `schema.sql` from scratch. Instead:

```
python migrate.py
```

This adds the five new v3.0 tables (`fixed_deposits`, `recurring_deposits`,
`otp_verifications`, `audit_logs`, `cards`) and any missing columns,
without touching your existing rows.

---

## Common errors and fixes

| Error | Cause | Fix |
|---|---|---|
| `ModuleNotFoundError: No module named 'mysql'` | Only installed flask | `pip install -r requirements.txt` |
| `mysql.connector.errors.ProgrammingError: 1049 (42000): Unknown database 'rbga_bank'` | Schema not loaded | `mysql -u root -p < schema.sql` |
| `Access denied for user 'root'@'localhost'` | Wrong/missing password in `.env` | Edit `DB_PASSWORD` in `.env` |
| `2003: Can't connect to MySQL server` | MySQL isn't running | Start your MySQL service |
| Page loads but dashboard errors after login | Old schema missing newer columns/tables | `python migrate.py` |
| Transfer says "above ₹10,000" but you can't find the OTP | Looking in the browser, not the terminal | Check the console running `python app.py` |

## Note

This is an academic demo project — see `IMPORTANT_LIMITATIONS.txt` for
what's intentionally not production-grade (no real OTP/SMS, no payment
gateway, no encryption, etc).
