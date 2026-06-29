-- =====================================================
-- RBGA Bank v4.0 — New Feature Tables
-- Run AFTER the original schema.sql
-- =====================================================

USE rbga_bank;

-- 1. Bill Payments
CREATE TABLE IF NOT EXISTS bill_payments (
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
) ENGINE=InnoDB;

-- 2. Savings Goals
CREATE TABLE IF NOT EXISTS savings_goals (
    id              INT AUTO_INCREMENT PRIMARY KEY,
    user_id         INT NOT NULL,
    name            VARCHAR(120) NOT NULL,
    target_amount   DECIMAL(14,2) NOT NULL,
    saved_amount    DECIMAL(14,2) NOT NULL DEFAULT 0.00,
    deadline        DATE,
    status          ENUM('Active','Achieved','Cancelled') NOT NULL DEFAULT 'Active',
    created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_sg_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- 3. Cheque Books
CREATE TABLE IF NOT EXISTS cheque_books (
    id               INT AUTO_INCREMENT PRIMARY KEY,
    user_id          INT NOT NULL,
    book_type        VARCHAR(30)  NOT NULL DEFAULT '25 leaves',
    delivery_address TEXT NOT NULL,
    status           ENUM('Requested','Dispatched','Delivered') NOT NULL DEFAULT 'Requested',
    requested_at     TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_cb_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- 4. Stop Cheques
CREATE TABLE IF NOT EXISTS stop_cheques (
    id              INT AUTO_INCREMENT PRIMARY KEY,
    user_id         INT NOT NULL,
    cheque_number   VARCHAR(20)  NOT NULL,
    reason          TEXT,
    status          ENUM('Pending','Processed') NOT NULL DEFAULT 'Pending',
    stopped_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_sc_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- 5. Notifications
CREATE TABLE IF NOT EXISTS notifications (
    id          INT AUTO_INCREMENT PRIMARY KEY,
    user_id     INT NOT NULL,
    title       VARCHAR(150) NOT NULL,
    message     TEXT NOT NULL,
    notif_type  ENUM('info','success','warning','alert') NOT NULL DEFAULT 'info',
    is_read     TINYINT(1) NOT NULL DEFAULT 0,
    created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_notif_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- Indexes
CREATE INDEX idx_bp_user   ON bill_payments(user_id);
CREATE INDEX idx_sg_user   ON savings_goals(user_id);
CREATE INDEX idx_cb_user   ON cheque_books(user_id);
CREATE INDEX idx_sc_user   ON stop_cheques(user_id);
CREATE INDEX idx_notif_user ON notifications(user_id);
