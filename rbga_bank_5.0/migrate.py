"""
migrate.py
==========
One-time fixer for databases created from an OLDER version of schema.sql.

`CREATE TABLE IF NOT EXISTS` (used in schema.sql) does NOT add new columns
to a table that already exists. If you created your `rbga_bank` database
before columns like `is_active` were added, this script adds anything
that's missing — safely, without touching your existing data.

Usage:
    python migrate.py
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

# table -> { column: DDL fragment to add it }
REQUIRED_COLUMNS = {
    "users": {
        "kyc_status":       "VARCHAR(20)   NOT NULL DEFAULT 'Pending'",
        "address":          "TEXT",
        "date_of_birth":    "DATE",
        "pan_number":       "VARCHAR(20)",
        "nominee_name":     "VARCHAR(120)",
        "nominee_relation": "VARCHAR(60)",
        "two_fa_enabled":   "TINYINT(1)    NOT NULL DEFAULT 0",
        "is_active":        "TINYINT(1)    NOT NULL DEFAULT 1",
    },
    "beneficiaries": {
        "is_active": "TINYINT(1) NOT NULL DEFAULT 1",
    },
}


# New tables introduced in v3.0 (created only if missing)
NEW_TABLES_V3 = {
    "fixed_deposits": """
        CREATE TABLE fixed_deposits (
            id              INT AUTO_INCREMENT PRIMARY KEY,
            user_id         INT NOT NULL,
            fd_number       VARCHAR(30)   NOT NULL UNIQUE,
            principal       DECIMAL(14,2) NOT NULL,
            interest_rate   DECIMAL(5,2)  NOT NULL,
            tenure_months   INT NOT NULL,
            maturity_amount DECIMAL(14,2) NOT NULL,
            maturity_date   DATE NOT NULL,
            status          ENUM('Active','Matured','Closed') NOT NULL DEFAULT 'Active',
            created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            CONSTRAINT fk_fd_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        ) ENGINE=InnoDB
    """,
    "recurring_deposits": """
        CREATE TABLE recurring_deposits (
            id              INT AUTO_INCREMENT PRIMARY KEY,
            user_id         INT NOT NULL,
            rd_number       VARCHAR(30)   NOT NULL UNIQUE,
            monthly_amount  DECIMAL(14,2) NOT NULL,
            interest_rate   DECIMAL(5,2)  NOT NULL,
            tenure_months   INT NOT NULL,
            installments_paid INT NOT NULL DEFAULT 1,
            maturity_amount DECIMAL(14,2) NOT NULL,
            maturity_date   DATE NOT NULL,
            status          ENUM('Active','Matured','Closed') NOT NULL DEFAULT 'Active',
            created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            CONSTRAINT fk_rd_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        ) ENGINE=InnoDB
    """,
    "otp_verifications": """
        CREATE TABLE otp_verifications (
            id          INT AUTO_INCREMENT PRIMARY KEY,
            user_id     INT NOT NULL,
            purpose     VARCHAR(50) NOT NULL DEFAULT 'transfer',
            otp_code    VARCHAR(10) NOT NULL,
            payload     TEXT,
            is_used     TINYINT(1) NOT NULL DEFAULT 0,
            expires_at  DATETIME NOT NULL,
            created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            CONSTRAINT fk_otp_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        ) ENGINE=InnoDB
    """,
    "audit_logs": """
        CREATE TABLE audit_logs (
            id          INT AUTO_INCREMENT PRIMARY KEY,
            user_id     INT NOT NULL,
            action_name VARCHAR(255) NOT NULL,
            ip_address  VARCHAR(45),
            created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            CONSTRAINT fk_audit_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        ) ENGINE=InnoDB
    """,
    "cards": """
        CREATE TABLE cards (
            id              INT AUTO_INCREMENT PRIMARY KEY,
            user_id         INT NOT NULL,
            card_number     VARCHAR(20)  NOT NULL UNIQUE,
            card_holder     VARCHAR(120) NOT NULL,
            expiry_month    TINYINT NOT NULL,
            expiry_year     SMALLINT NOT NULL,
            cvv_hash        VARCHAR(255) NOT NULL,
            card_type       ENUM('Virtual Debit') NOT NULL DEFAULT 'Virtual Debit',
            is_frozen       TINYINT(1) NOT NULL DEFAULT 0,
            daily_limit     DECIMAL(14,2) NOT NULL DEFAULT 50000.00,
            created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            CONSTRAINT fk_card_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        ) ENGINE=InnoDB
    """,
}


# New tables introduced in v4.0 (created only if missing)
NEW_TABLES_V4 = {
    "bill_payments": """
        CREATE TABLE bill_payments (
            id              INT AUTO_INCREMENT PRIMARY KEY,
            user_id         INT NOT NULL,
            category        VARCHAR(50)  NOT NULL,
            provider        VARCHAR(100) NOT NULL,
            consumer_number VARCHAR(50)  NOT NULL,
            amount          DECIMAL(14,2) NOT NULL,
            reference_no    VARCHAR(30)  NOT NULL UNIQUE,
            status          ENUM('Success','Failed') NOT NULL DEFAULT 'Success',
            paid_at         TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            CONSTRAINT fk_bp_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        ) ENGINE=InnoDB
    """,
    "savings_goals": """
        CREATE TABLE savings_goals (
            id              INT AUTO_INCREMENT PRIMARY KEY,
            user_id         INT NOT NULL,
            name            VARCHAR(120) NOT NULL,
            target_amount   DECIMAL(14,2) NOT NULL,
            saved_amount    DECIMAL(14,2) NOT NULL DEFAULT 0.00,
            deadline        DATE,
            status          ENUM('Active','Achieved','Cancelled') NOT NULL DEFAULT 'Active',
            created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            CONSTRAINT fk_sg_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        ) ENGINE=InnoDB
    """,
    "cheque_books": """
        CREATE TABLE cheque_books (
            id               INT AUTO_INCREMENT PRIMARY KEY,
            user_id          INT NOT NULL,
            book_type        VARCHAR(30)  NOT NULL DEFAULT '25 leaves',
            delivery_address TEXT NOT NULL,
            status           ENUM('Requested','Dispatched','Delivered') NOT NULL DEFAULT 'Requested',
            requested_at     TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            CONSTRAINT fk_cb_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        ) ENGINE=InnoDB
    """,
    "stop_cheques": """
        CREATE TABLE stop_cheques (
            id              INT AUTO_INCREMENT PRIMARY KEY,
            user_id         INT NOT NULL,
            cheque_number   VARCHAR(20)  NOT NULL,
            reason          TEXT,
            status          ENUM('Pending','Processed') NOT NULL DEFAULT 'Pending',
            stopped_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            CONSTRAINT fk_sc_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        ) ENGINE=InnoDB
    """,
    "notifications": """
        CREATE TABLE notifications (
            id          INT AUTO_INCREMENT PRIMARY KEY,
            user_id     INT NOT NULL,
            title       VARCHAR(150) NOT NULL,
            message     TEXT NOT NULL,
            notif_type  ENUM('info','success','warning','alert') NOT NULL DEFAULT 'info',
            is_read     TINYINT(1) NOT NULL DEFAULT 0,
            created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            CONSTRAINT fk_notif_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        ) ENGINE=InnoDB
    """,
}


# New tables introduced in v5.0 (created only if missing)
NEW_TABLES_V5 = {
    "device_tokens": """
        CREATE TABLE device_tokens (
            id              INT AUTO_INCREMENT PRIMARY KEY,
            user_id         INT NOT NULL,
            token_hash      VARCHAR(64)  NOT NULL,
            device_name     VARCHAR(120) NOT NULL DEFAULT 'Unknown device',
            ip_address      VARCHAR(45),
            created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            last_used_at    TIMESTAMP NULL,
            expires_at      DATETIME NOT NULL,
            CONSTRAINT fk_devtok_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        ) ENGINE=InnoDB
    """,
    "investment_holdings": """
        CREATE TABLE investment_holdings (
            id               INT AUTO_INCREMENT PRIMARY KEY,
            user_id          INT NOT NULL,
            instrument_code  VARCHAR(20)   NOT NULL,
            instrument_name  VARCHAR(120)  NOT NULL,
            units            DECIMAL(18,6) NOT NULL DEFAULT 0,
            avg_price        DECIMAL(14,4) NOT NULL DEFAULT 0,
            invested_amount  DECIMAL(14,2) NOT NULL DEFAULT 0,
            created_at       TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at       TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
            UNIQUE KEY uniq_holding (user_id, instrument_code),
            CONSTRAINT fk_inv_hold_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        ) ENGINE=InnoDB
    """,
    "investment_transactions": """
        CREATE TABLE investment_transactions (
            id               INT AUTO_INCREMENT PRIMARY KEY,
            user_id          INT NOT NULL,
            instrument_code  VARCHAR(20) NOT NULL,
            txn_type         ENUM('buy','sell') NOT NULL,
            units            DECIMAL(18,6) NOT NULL,
            price            DECIMAL(14,4) NOT NULL,
            amount           DECIMAL(14,2) NOT NULL,
            reference_no     VARCHAR(30) NOT NULL UNIQUE,
            created_at       TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            CONSTRAINT fk_inv_txn_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        ) ENGINE=InnoDB
    """,
}


def main():
    try:
        conn = mysql.connector.connect(**DB_CONFIG)
    except mysql.connector.Error as err:
        print(f"Connection failed: {err}")
        sys.exit(1)

    cur = conn.cursor()
    print(f"Connected to database '{DB_CONFIG['database']}'.")
    print("-" * 50)

    for table, columns in REQUIRED_COLUMNS.items():
        cur.execute(
            """SELECT COLUMN_NAME FROM INFORMATION_SCHEMA.COLUMNS
               WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s""",
            (DB_CONFIG["database"], table),
        )
        existing = {row[0] for row in cur.fetchall()}

        for col, ddl in columns.items():
            if col in existing:
                print(f"  [ok]    {table}.{col} already exists")
            else:
                print(f"  [add]   {table}.{col} ...")
                cur.execute(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")
                print(f"          done.")

    conn.commit()
    print("-" * 50)
    print("Checking v3.0 feature tables (FDs, RDs, OTP, audit log, cards)...")

    cur.execute("SHOW TABLES")
    existing_tables = {row[0] for row in cur.fetchall()}

    for table, ddl in NEW_TABLES_V3.items():
        if table in existing_tables:
            print(f"  [ok]    {table} already exists")
        else:
            print(f"  [add]   creating {table} ...")
            cur.execute(ddl)
            print(f"          done.")

    conn.commit()
    print("-" * 50)
    print("Checking v4.0 feature tables (bill payments, savings goals, cheques, notifications)...")

    cur.execute("SHOW TABLES")
    existing_tables = {row[0] for row in cur.fetchall()}

    for table, ddl in NEW_TABLES_V4.items():
        if table in existing_tables:
            print(f"  [ok]    {table} already exists")
        else:
            print(f"  [add]   creating {table} ...")
            cur.execute(ddl)
            print(f"          done.")

    conn.commit()
    print("-" * 50)
    print("Checking v5.0 feature tables (trusted devices, smart invest hub)...")

    cur.execute("SHOW TABLES")
    existing_tables = {row[0] for row in cur.fetchall()}

    for table, ddl in NEW_TABLES_V5.items():
        if table in existing_tables:
            print(f"  [ok]    {table} already exists")
        else:
            print(f"  [add]   creating {table} ...")
            cur.execute(ddl)
            print(f"          done.")

    conn.commit()
    cur.close()
    conn.close()
    print("-" * 50)
    print("Migration complete. Your database is now up to date.")


if __name__ == "__main__":
    main()
