import sqlite3
from pathlib import Path
 
BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "credit_card.db"
 
 
def get_db():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()
 
 
def init_db() -> None:
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
 
    cursor.executescript(
        """
        CREATE TABLE IF NOT EXISTS config (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );
 
        CREATE TABLE IF NOT EXISTS credit_bureau (
            pan TEXT PRIMARY KEY,
            full_name TEXT NOT NULL,
            credit_score INTEGER NOT NULL,
            existing_cards INTEGER NOT NULL,
            missed_payments INTEGER NOT NULL
        );
 
        CREATE TABLE IF NOT EXISTS applications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            full_name TEXT NOT NULL,
            email TEXT NOT NULL,
            phone TEXT NOT NULL,
            dob TEXT NOT NULL,
            pan TEXT NOT NULL,
            employment_type TEXT NOT NULL,
            annual_income INTEGER NOT NULL,
            state TEXT NOT NULL,
            card_type TEXT NOT NULL,
            credit_score INTEGER,
            decision TEXT,
            status TEXT NOT NULL,
            decision_reason TEXT,
            credit_limit INTEGER,
            approved_by TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
 
        CREATE TABLE IF NOT EXISTS audit_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            application_id INTEGER REFERENCES applications(id),
            action TEXT NOT NULL,
            done_by TEXT NOT NULL,
            details TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        """
    )
 
    config_data = [
        ("min_age", "18"),
        ("max_age", "60"),
        ("silver_min_income", "300000"),
        ("silver_min_score", "650"),
        ("silver_auto_score", "700"),
        ("gold_min_income", "600000"),
        ("gold_min_score", "700"),
        ("gold_auto_score", "750"),
        ("platinum_min_income", "1000000"),
        ("platinum_min_score", "750"),
        ("max_missed_payments", "3"),
        ("no_history_action", "manual_review"),
        ("silver_max_limit", "100000"),
        ("gold_max_limit", "300000"),
        ("platinum_max_limit", "1200000"),
        ("manager_emails", "manager1@x.com;manager2@x.com"),
        ("senior_email", "senior@x.com"),
        ("admin_email", "admin@x.com"),
        ("escalation_days", "2"),
        ("expiry_days", "3"),
    ]
    cursor.executemany(
        "INSERT OR REPLACE INTO config (key, value) VALUES (?, ?)",
        config_data,
    )
 
    bureau_data = [
        ("ABCPK1234A", "Kevin", 780, 1, 0),
        ("BCDPJ2345B", "Jana", 760, 0, 0),
        ("CDEPY3456C", "Yoki", 690, 2, 1),
        ("DEFPP4567D", "Priya", 770, 1, 0),
        ("EFGPR5678E", "Ravi", 520, 4, 7),
    ]
    cursor.executemany(
        """
        INSERT OR REPLACE INTO credit_bureau
        (pan, full_name, credit_score, existing_cards, missed_payments)
        VALUES (?, ?, ?, ?, ?)
        """,
        bureau_data,
    )
 
    conn.commit()
    conn.close()
 
 
def get_config_dict(cursor: sqlite3.Cursor) -> dict:
    cursor.execute("SELECT key, value FROM config")
    return {row["key"]: row["value"] for row in cursor.fetchall()}