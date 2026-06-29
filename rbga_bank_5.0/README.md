# RBGA Bank — Demo Banking Application v5.0

A full-featured bank demo built with **Flask + MySQL**.  
Ready to run in **VS Code** or any Python environment.

---

## 🚀 What's New in v5.0 — Futuristic Banking

| # | Feature | Route | What it does |
|---|---------|-------|---------------|
| 1 | **RBGA AI Assistant** | `/ai-assistant` | A local, rule-based chat assistant (floating widget on every page) that answers questions about your balance, transactions, cards, deposits, investments, and more — no external API key needed. |
| 2 | **Biometric Quick Login** | `/biometric-login` | Opt in to "remember this device" at login to get a Face ID / Touch ID‑style one-tap sign-in next time, backed by a hashed, expiring device token. |
| 3 | **Voice Banking** | inside `/transfer` | Tap the mic on the transfer page and say something like *"send 500 to Rahul"* — it fills in the beneficiary and amount for you to review and confirm. |
| 4 | **Eco Banking** | `/eco-banking` | Estimates the carbon footprint of your last 90 days of spending, an eco-score, a trees-equivalent stat, and tips to bank greener. |
| 5 | **Smart Invest Hub** | `/invest` | Buy/sell virtual Gold, an Index Fund, a Mutual Fund, and a Bond Fund with simulated live pricing, funded straight from your balance, with gain/loss tracking. |
| 6 | **AI Spending Forecast & Anomaly Alerts** | inside `/analytics` | Predicts next month's spend and flags unusually large transactions automatically. |

Also in v5.0: the logged-in app no longer renders the public marketing
navbar/footer around your dashboard (it now feels like a real app, not a
website with a dashboard pasted in the middle), a dark "futuristic" theme
toggle, and a reorganized, tabbed Quick Actions panel on the dashboard.

---

## ✨ What's New in v4.0

| # | Feature | Route |
|---|---------|-------|
| 1 | **Bill Payments** — pay electricity, water, gas, mobile, DTH & broadband | `/bill-payments` |
| 2 | **Spending Analytics** — category charts, monthly trends, daily spend | `/analytics` |
| 3 | **Savings Goals** — create goals, contribute, track % progress | `/savings-goals` |
| 4 | **Cheque Management** — request cheque books, issue stop-payment | `/cheques` |
| 5 | **Notifications Center** — in-app alert feed with read/unread state | `/notifications` |
| 6 | **UPI QR Code Generator** — scannable QR + download + copy UPI ID | `/upi-qr` |

---

## ⚡ Quick Start (VS Code)

### 1. Prerequisites
- Python 3.9+
- MySQL 8.0+
- VS Code with Python extension

### 2. Clone / Open project
Open the `rbga_bank/` folder in VS Code.

### 3. Create virtual environment
```bash
python -m venv venv
# Windows:
venv\Scripts\activate
# Mac/Linux:
source venv/bin/activate
```

### 4. Install dependencies
```bash
pip install -r requirements.txt
```

### 5. Set up the database
```bash
mysql -u root -p < schema.sql
mysql -u root -p < schema_v4.sql
mysql -u root -p < schema_v5.sql
```
(Or just run `python migrate.py` after step 4 — it applies all of the
above safely and is idempotent.)

### 6. Configure environment
Copy `.env.example` to `.env` and fill in your MySQL credentials:
```
DB_HOST=localhost
DB_USER=root
DB_PASSWORD=your_password
DB_NAME=rbga_bank
SECRET_KEY=change-me-to-something-random
```

### 7. Run the app
```bash
python app.py
```
Visit **http://localhost:5000**

---

## 📁 Project Structure

```
rbga_bank/
├── app.py                  # Main Flask application (v5.0)
├── schema.sql              # Core database schema
├── schema_v4.sql           # v4.0 new table additions
├── schema_v5.sql           # v5.0 new table additions (devices, invest hub)
├── migrate.py              # Idempotent upgrader — run this if unsure
├── requirements.txt
├── .env / .env.example
├── static/
│   ├── css/style.css
│   └── js/script.js
└── templates/
    ├── base.html / _sidebar.html
    ├── dashboard.html
    ├── ai_assistant.html    ← NEW v5.0
    ├── biometric_login.html ← NEW v5.0
    ├── eco_banking.html     ← NEW v5.0
    ├── invest.html          ← NEW v5.0
    ├── bill_payments.html   ← v4.0
    ├── analytics.html       ← v4.0 (now with AI forecast/anomalies)
    ├── savings_goals.html   ← v4.0
    ├── cheques.html         ← v4.0
    ├── notifications.html   ← v4.0
    ├── upi_qr.html         ← v4.0
    └── ... (all v3.0 templates)
```

---

## 🛡️ Disclaimer

This is a **demo application** for educational and portfolio purposes.  
No real banking, financial, or UPI transactions occur.
