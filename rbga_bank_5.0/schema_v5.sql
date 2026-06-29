-- =====================================================
-- RBGA Bank v5.0 — New Feature Tables
-- Run AFTER schema.sql and schema_v4.sql
-- (Or just run `python migrate.py` instead — it does this for you.)
-- =====================================================

USE rbga_bank;

-- 1. Trusted Devices (Face ID / Touch ID quick-login simulation)
CREATE TABLE IF NOT EXISTS device_tokens (
    id              INT AUTO_INCREMENT PRIMARY KEY,
    user_id         INT NOT NULL,
    token_hash      VARCHAR(64)  NOT NULL,
    device_name     VARCHAR(120) NOT NULL DEFAULT 'Unknown device',
    ip_address      VARCHAR(45),
    created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    last_used_at    TIMESTAMP NULL,
    expires_at      DATETIME NOT NULL,
    CONSTRAINT fk_devtok_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- 2. Smart Invest Hub — current holdings per instrument
CREATE TABLE IF NOT EXISTS investment_holdings (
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
) ENGINE=InnoDB;

-- 3. Smart Invest Hub — buy/sell history
CREATE TABLE IF NOT EXISTS investment_transactions (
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
) ENGINE=InnoDB;

-- Indexes
CREATE INDEX idx_devtok_user ON device_tokens(user_id);
CREATE INDEX idx_invhold_user ON investment_holdings(user_id);
CREATE INDEX idx_invtxn_user  ON investment_transactions(user_id);
