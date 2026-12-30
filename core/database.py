import sqlite3
import datetime
from core.security import hash_pw

DB_PATH = "payment_fraud.db"


def get_db():
    return sqlite3.connect(DB_PATH)


def init_db():
    conn = get_db()
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS users_v2 (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE,
            email TEXT UNIQUE,
            phone TEXT,
            password TEXT,
            role TEXT,
            created_at TEXT,
            bank_name TEXT DEFAULT '',
            account_no TEXT DEFAULT '',
            ifsc_code TEXT DEFAULT '',
            balance INTEGER DEFAULT 0,
            bank_verified INTEGER DEFAULT 0,
            full_name TEXT DEFAULT '',
            dob TEXT DEFAULT '',
            pan_masked TEXT DEFAULT '',
            pan_hash TEXT DEFAULT '',
            city TEXT DEFAULT '',
            tx_pin_hash TEXT DEFAULT '',
            kyc_verified INTEGER DEFAULT 0,
            kyc_embedding TEXT DEFAULT '',
            is_frozen INTEGER DEFAULT 0,
            daily_limit INTEGER DEFAULT 200000
        )
    """)
    for col_sql in [
        "ALTER TABLE users_v2 ADD COLUMN bank_name TEXT DEFAULT ''",
        "ALTER TABLE users_v2 ADD COLUMN account_no TEXT DEFAULT ''",
        "ALTER TABLE users_v2 ADD COLUMN ifsc_code TEXT DEFAULT ''",
        "ALTER TABLE users_v2 ADD COLUMN balance INTEGER DEFAULT 0",
        "ALTER TABLE users_v2 ADD COLUMN bank_verified INTEGER DEFAULT 0",
        "ALTER TABLE users_v2 ADD COLUMN full_name TEXT DEFAULT ''",
        "ALTER TABLE users_v2 ADD COLUMN dob TEXT DEFAULT ''",
        "ALTER TABLE users_v2 ADD COLUMN pan_masked TEXT DEFAULT ''",
        "ALTER TABLE users_v2 ADD COLUMN pan_hash TEXT DEFAULT ''",
        "ALTER TABLE users_v2 ADD COLUMN city TEXT DEFAULT ''",
        "ALTER TABLE users_v2 ADD COLUMN tx_pin_hash TEXT DEFAULT ''",
        "ALTER TABLE users_v2 ADD COLUMN kyc_verified INTEGER DEFAULT 0",
        "ALTER TABLE users_v2 ADD COLUMN kyc_embedding TEXT DEFAULT ''",
        "ALTER TABLE users_v2 ADD COLUMN is_frozen INTEGER DEFAULT 0",
        "ALTER TABLE users_v2 ADD COLUMN daily_limit INTEGER DEFAULT 200000"
    ]:
        try:
            c.execute(col_sql)
        except Exception:
            pass

    c.execute("""
        CREATE TABLE IF NOT EXISTS transactions_v2 (
            txn_id TEXT PRIMARY KEY,
            timestamp TEXT,
            username TEXT,
            recipient TEXT,
            amount INTEGER,
            pay_mode TEXT,
            region TEXT,
            device TEXT,
            deepfake_prob REAL,
            risk_score REAL,
            status TEXT,
            card_info TEXT DEFAULT '',
            sender_account TEXT DEFAULT '',
            risk_breakdown TEXT DEFAULT '{}'
        )
    """)
    for col_sql in [
        "ALTER TABLE transactions_v2 ADD COLUMN card_info TEXT DEFAULT ''",
        "ALTER TABLE transactions_v2 ADD COLUMN sender_account TEXT DEFAULT ''",
        "ALTER TABLE transactions_v2 ADD COLUMN risk_breakdown TEXT DEFAULT '{}'"
    ]:
        try:
            c.execute(col_sql)
        except Exception:
            pass

    c.execute("""
        CREATE TABLE IF NOT EXISTS beneficiaries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT,
            label TEXT,
            upi_id TEXT,
            created_at TEXT
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS settings (
            id INTEGER PRIMARY KEY,
            cutoff INTEGER,
            auto_freeze INTEGER,
            otp_enabled INTEGER,
            gradcam_enabled INTEGER,
            instant_alerts INTEGER,
            llm_provider TEXT,
            api_key TEXT
        )
    """)
    now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    c.execute(
        "INSERT OR IGNORE INTO users_v2 (username, email, phone, password, role, created_at, bank_name, account_no, ifsc_code, balance, bank_verified, full_name, kyc_verified, tx_pin_hash) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        ("venu", "venu@example.com", "9876543210", hash_pw("1234"), "user", now_str, "HDFC Bank", "50100482918842", "HDFC0001204", 150000, 1, "Venu Demo", 1, hash_pw("2580"))
    )
    c.execute(
        "INSERT OR IGNORE INTO users_v2 (username, email, phone, password, role, created_at, bank_name, account_no, ifsc_code, balance, bank_verified, full_name, kyc_verified, tx_pin_hash) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        ("admin", "admin@fraudshield.ai", "9999999999", hash_pw("admin123"), "admin", now_str, "SBI Corporate", "30912847561029", "SBIN0004821", 500000, 1, "System Admin", 1, hash_pw("2580"))
    )
    c.execute("UPDATE users_v2 SET bank_verified=1, kyc_verified=1 WHERE username IN ('venu', 'admin') AND account_no != ''")

    c.execute("SELECT id FROM users_v2 WHERE tx_pin_hash IS NULL OR tx_pin_hash = ''")
    for (uid,) in c.fetchall():
        c.execute("UPDATE users_v2 SET tx_pin_hash=? WHERE id=?", (hash_pw("2580"), uid))

    c.execute("INSERT OR IGNORE INTO settings VALUES (1, 50, 1, 1, 1, 1, 'Local Free Copilot', '')")
    conn.commit()
    conn.close()


def get_user_onboarding_status(username):
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT full_name, pan_masked, kyc_verified, bank_verified, role FROM users_v2 WHERE username=?", (username,))
    row = c.fetchone()
    conn.close()
    if not row:
        return {"exists": False, "details_done": False, "kyc_done": False, "bank_done": False, "complete": False}
    details_done = bool(row[0] and row[1])
    kyc_done = bool(row[2])
    bank_done = bool(row[3])
    is_admin = row[4] == "admin"
    return {
        "exists": True,
        "details_done": details_done or is_admin,
        "kyc_done": kyc_done or is_admin,
        "bank_done": bank_done or is_admin,
        "complete": (kyc_done and bank_done) or is_admin
    }


def get_settings():
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT cutoff, auto_freeze, otp_enabled, gradcam_enabled, instant_alerts, llm_provider, api_key FROM settings WHERE id=1")
    row = c.fetchone()
    conn.close()
    return {
        "cutoff": row[0],
        "auto_freeze": bool(row[1]),
        "otp_enabled": bool(row[2]),
        "gradcam_enabled": bool(row[3]),
        "instant_alerts": bool(row[4]),
        "llm_provider": row[5],
        "api_key": row[6] or ""
    }