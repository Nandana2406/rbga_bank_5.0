-- =====================================================
-- RBGA Bank - Database Schema
-- Run with: mysql -u root -p < schema.sql
-- =====================================================

CREATE DATABASE IF NOT EXISTS rbga_bank
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

USE rbga_bank;

-- ---------------------------------------------------
-- Users table
-- ---------------------------------------------------
CREATE TABLE IF NOT EXISTS users (
    id              INT AUTO_INCREMENT PRIMARY KEY,
    full_name       VARCHAR(120)  NOT NULL,
    email           VARCHAR(150)  NOT NULL UNIQUE,
    phone           VARCHAR(20)   NOT NULL,
    password_hash   VARCHAR(255)  NOT NULL,
    account_number  VARCHAR(20)   NOT NULL UNIQUE,
    account_type    VARCHAR(30)   NOT NULL DEFAULT 'Savings',
    balance         DECIMAL(14,2) NOT NULL DEFAULT 5000.00,
    kyc_status      VARCHAR(20)   NOT NULL DEFAULT 'Pending',
    address         TEXT,
    date_of_birth   DATE,
    pan_number      VARCHAR(20),
    nominee_name    VARCHAR(120),
    nominee_relation VARCHAR(60),
    two_fa_enabled  TINYINT(1)   NOT NULL DEFAULT 0,
    is_active       TINYINT(1)   NOT NULL DEFAULT 1,
    created_at      TIMESTAMP     DEFAULT CURRENT_TIMESTAMP,
    updated_at      TIMESTAMP     DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB;

-- ---------------------------------------------------
-- Transactions table
-- ---------------------------------------------------
CREATE TABLE IF NOT EXISTS transactions (
    id              INT AUTO_INCREMENT PRIMARY KEY,
    user_id         INT NOT NULL,
    description     VARCHAR(150) NOT NULL,
    category        VARCHAR(50)  NOT NULL DEFAULT 'General',
    amount          DECIMAL(14,2) NOT NULL,
    txn_type        ENUM('credit','debit') NOT NULL,
    reference_no    VARCHAR(30)  UNIQUE,
    status          ENUM('success','pending','failed') NOT NULL DEFAULT 'success',
    created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_txn_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- ---------------------------------------------------
-- Beneficiaries table (fund transfer contacts)
-- ---------------------------------------------------
CREATE TABLE IF NOT EXISTS beneficiaries (
    id              INT AUTO_INCREMENT PRIMARY KEY,
    user_id         INT NOT NULL,
    name            VARCHAR(120) NOT NULL,
    account_number  VARCHAR(20)  NOT NULL,
    bank_name       VARCHAR(100) NOT NULL DEFAULT 'RBGA Bank',
    ifsc_code       VARCHAR(20)  NOT NULL DEFAULT 'RBGA0001234',
    nickname        VARCHAR(60),
    is_active       TINYINT(1)   NOT NULL DEFAULT 1,
    created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_ben_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- ---------------------------------------------------
-- Transfers table
-- ---------------------------------------------------
CREATE TABLE IF NOT EXISTS transfers (
    id              INT AUTO_INCREMENT PRIMARY KEY,
    sender_id       INT NOT NULL,
    beneficiary_id  INT NOT NULL,
    amount          DECIMAL(14,2) NOT NULL,
    remarks         VARCHAR(200),
    reference_no    VARCHAR(30)  NOT NULL UNIQUE,
    status          ENUM('success','pending','failed') NOT NULL DEFAULT 'success',
    created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_tr_sender FOREIGN KEY (sender_id) REFERENCES users(id) ON DELETE CASCADE,
    CONSTRAINT fk_tr_ben    FOREIGN KEY (beneficiary_id) REFERENCES beneficiaries(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- ---------------------------------------------------
-- Loan applications table
-- ---------------------------------------------------
CREATE TABLE IF NOT EXISTS loan_applications (
    id              INT AUTO_INCREMENT PRIMARY KEY,
    user_id         INT NOT NULL,
    loan_type       ENUM('Personal','Home','Education','Vehicle','Business') NOT NULL,
    amount          DECIMAL(14,2) NOT NULL,
    tenure_months   INT NOT NULL,
    purpose         TEXT,
    monthly_income  DECIMAL(14,2),
    status          ENUM('Submitted','Under Review','Approved','Rejected') NOT NULL DEFAULT 'Submitted',
    remarks         TEXT,
    applied_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT fk_loan_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- ---------------------------------------------------
-- KYC documents table
-- ---------------------------------------------------
CREATE TABLE IF NOT EXISTS kyc_documents (
    id              INT AUTO_INCREMENT PRIMARY KEY,
    user_id         INT NOT NULL,
    doc_type        VARCHAR(50)  NOT NULL,
    filename        VARCHAR(255) NOT NULL,
    uploaded_at     TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_kyc_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- ---------------------------------------------------
-- Support tickets table
-- ---------------------------------------------------
CREATE TABLE IF NOT EXISTS support_tickets (
    id              INT AUTO_INCREMENT PRIMARY KEY,
    user_id         INT NOT NULL,
    subject         VARCHAR(200) NOT NULL,
    message         TEXT NOT NULL,
    category        VARCHAR(50)  NOT NULL DEFAULT 'General',
    status          ENUM('Open','In Progress','Resolved','Closed') NOT NULL DEFAULT 'Open',
    created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_ticket_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- ---------------------------------------------------
-- Indexes
-- ---------------------------------------------------
CREATE INDEX idx_txn_user   ON transactions(user_id);
CREATE INDEX idx_kyc_user   ON kyc_documents(user_id);
CREATE INDEX idx_ben_user   ON beneficiaries(user_id);
CREATE INDEX idx_tr_sender  ON transfers(sender_id);
CREATE INDEX idx_loan_user  ON loan_applications(user_id);
CREATE INDEX idx_ticket_user ON support_tickets(user_id);

-- =====================================================
-- v3.0 FEATURE TABLES
-- =====================================================

-- ---------------------------------------------------
-- Fixed Deposits
-- ---------------------------------------------------
CREATE TABLE IF NOT EXISTS fixed_deposits (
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
) ENGINE=InnoDB;

-- ---------------------------------------------------
-- Recurring Deposits
-- ---------------------------------------------------
CREATE TABLE IF NOT EXISTS recurring_deposits (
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
) ENGINE=InnoDB;

-- ---------------------------------------------------
-- OTP verifications (console-based, for demo)
-- ---------------------------------------------------
CREATE TABLE IF NOT EXISTS otp_verifications (
    id          INT AUTO_INCREMENT PRIMARY KEY,
    user_id     INT NOT NULL,
    purpose     VARCHAR(50) NOT NULL DEFAULT 'transfer',
    otp_code    VARCHAR(10) NOT NULL,
    payload     TEXT,
    is_used     TINYINT(1) NOT NULL DEFAULT 0,
    expires_at  DATETIME NOT NULL,
    created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_otp_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- ---------------------------------------------------
-- Audit logs (account activity feed)
-- ---------------------------------------------------
CREATE TABLE IF NOT EXISTS audit_logs (
    id          INT AUTO_INCREMENT PRIMARY KEY,
    user_id     INT NOT NULL,
    action_name VARCHAR(255) NOT NULL,
    ip_address  VARCHAR(45),
    created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_audit_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- ---------------------------------------------------
-- Virtual debit cards
-- ---------------------------------------------------
CREATE TABLE IF NOT EXISTS cards (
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
) ENGINE=InnoDB;

CREATE INDEX idx_fd_user    ON fixed_deposits(user_id);
CREATE INDEX idx_rd_user    ON recurring_deposits(user_id);
CREATE INDEX idx_otp_user   ON otp_verifications(user_id);
CREATE INDEX idx_audit_user ON audit_logs(user_id);
CREATE INDEX idx_card_user  ON cards(user_id);
