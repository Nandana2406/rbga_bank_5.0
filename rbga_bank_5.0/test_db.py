"""
test_db.py
==========
Quick standalone script to verify your MySQL connection and schema
are working before you run the full Flask app.

Usage:
    python test_db.py
"""

import os
import sys
import mysql.connector
from dotenv import load_dotenv

load_dotenv()

DB_CONFIG = {
    "host": os.getenv("DB_HOST", "localhost"),
    "user": os.getenv("DB_USER", "root"),
    "password": os.getenv("DB_PASSWORD", ""),
    "database": os.getenv("DB_NAME", "rbga_bank"),
}


def main():
    print("Connecting to MySQL with:")
    print(f"  host     = {DB_CONFIG['host']}")
    print(f"  user     = {DB_CONFIG['user']}")
    print(f"  database = {DB_CONFIG['database']}")
    print("-" * 50)

    try:
        conn = mysql.connector.connect(**DB_CONFIG)
    except mysql.connector.Error as err:
        print(f"❌ Connection failed: {err}")
        sys.exit(1)

    print("✅ Connected to MySQL successfully.")

    cur = conn.cursor()
    required_tables = {
        "users", "transactions", "kyc_documents",
        # v4.0 tables
        "bill_payments", "savings_goals", "cheque_books",
        "stop_cheques", "notifications",
        # v5.0 tables
        "device_tokens", "investment_holdings", "investment_transactions",
    }
    cur.execute("SHOW TABLES")
    existing_tables = {row[0] for row in cur.fetchall()}

    missing = required_tables - existing_tables
    if missing:
        print(f"⚠️  Missing tables: {', '.join(missing)}")
        print("   Run: mysql -u root -p < schema.sql   (if 'users' is missing)")
        print("   Run: python migrate.py                (adds v3.0/v4.0/v5.0 feature tables)")
    else:
        print(f"✅ All required tables found: {', '.join(sorted(required_tables))}")

    cur.execute("SELECT COUNT(*) FROM users")
    user_count = cur.fetchone()[0]
    print(f"ℹ️  Current registered users: {user_count}")

    # Check that the users table has all columns the app expects
    cur.execute(
        """SELECT COLUMN_NAME FROM INFORMATION_SCHEMA.COLUMNS
           WHERE TABLE_SCHEMA = %s AND TABLE_NAME = 'users'""",
        (DB_CONFIG["database"],),
    )
    existing_cols = {row[0] for row in cur.fetchall()}
    required_cols = {
        "is_active", "kyc_status", "address", "date_of_birth",
        "pan_number", "nominee_name", "nominee_relation", "two_fa_enabled",
    }
    missing_cols = required_cols - existing_cols
    if missing_cols:
        print(f"⚠️  users table is missing columns: {', '.join(missing_cols)}")
        print("   Your database was likely created from an older schema.sql.")
        print("   Run: python migrate.py")
    else:
        print("✅ users table has all required columns.")

    cur.close()
    conn.close()
    print("-" * 50)
    print("Database check complete.")


if __name__ == "__main__":
    main()
