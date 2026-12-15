"""
SQLite Database layer for Subscription & Recurring Bill Optimizer.
Manages users, recurring subscriptions, utility bill logs, and pre-seeded demo data.
"""

import os
import sqlite3
from datetime import date, timedelta
from typing import Dict, List, Optional, Tuple
import pandas as pd

from auth import hash_password, verify_password

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "data", "subscriptions.db")


def get_connection() -> sqlite3.Connection:
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    """Creates tables if they do not exist and seeds a demo account for instant viva evaluation."""
    conn = get_connection()
    cur = conn.cursor()

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            full_name TEXT NOT NULL,
            password_hash TEXT NOT NULL,
            monthly_income REAL DEFAULT 35000.0,
            monthly_budget_cap REAL DEFAULT 4500.0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS subscriptions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            service_name TEXT NOT NULL,
            category TEXT NOT NULL,
            billing_cycle TEXT NOT NULL,
            amount_inr REAL NOT NULL,
            avg_past_3m_amount REAL NOT NULL,
            monthly_usage_count INTEGER DEFAULT 5,
            auto_pay_enabled INTEGER DEFAULT 1,
            next_renewal_date TEXT NOT NULL,
            status TEXT DEFAULT 'Active',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
        """
    )

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS bill_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            service_name TEXT NOT NULL,
            category TEXT NOT NULL,
            billing_month TEXT NOT NULL,
            amount_inr REAL NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
        """
    )


    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS usage_sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            canonical_key TEXT NOT NULL,
            service_label TEXT NOT NULL,
            source_channel TEXT NOT NULL,
            session_bucket TEXT NOT NULL,
            session_timestamp TEXT NOT NULL,
            duration_minutes REAL DEFAULT 15.0,
            activity_title TEXT DEFAULT '',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(user_id, canonical_key, session_bucket),
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
        """
    )


    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS ignored_free_apps (
            user_id INTEGER NOT NULL,
            canonical_key TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (user_id, canonical_key),
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
        """
    )
    # Normalize any legacy "Pro/Premium" labels inside usage_sessions to neutral platform names
    for old_lbl, new_lbl in [
        ("Canva Pro", "Canva"),
        ("YouTube Premium", "YouTube"),
        ("ChatGPT Plus", "ChatGPT"),
        ("Claude Pro", "Claude"),
        ("Spotify Premium", "Spotify"),
        ("Google One Cloud", "Google Drive / Photos"),
        ("Figma Pro", "Figma"),
        ("Notion Plus", "Notion"),
        ("Swiggy One", "Swiggy"),
        ("Zomato Gold", "Zomato"),
        ("ZEE5 Premium", "ZEE5"),
    ]:
        cur.execute("UPDATE usage_sessions SET service_label = ? WHERE service_label = ?", (new_lbl, old_lbl))

    conn.commit()
    conn.close()
    ensure_demo_account()


def ensure_demo_account() -> None:
    """Seeds a realistic demo_user account (password: demo123) if not present."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT id FROM users WHERE username = ?", ("demo_user",))
    row = cur.fetchone()
    if row is None:
        pwd_hash = hash_password("demo123")
        cur.execute(
            """
            INSERT INTO users (username, full_name, password_hash, monthly_income, monthly_budget_cap)
            VALUES (?, ?, ?, ?, ?)
            """,
            ("demo_user", "Aarav Sharma (Demo)", pwd_hash, 40000.0, 5000.0),
        )
        user_id = cur.lastrowid
        _seed_demo_records(cur, user_id)
        conn.commit()
    conn.close()


def _seed_demo_records(cur: sqlite3.Cursor, user_id: int) -> None:
    today = date.today()
    demo_subs = [
        ("Netflix Premium 4K", "OTT", "Monthly", 649.0, 649.0, 2, 1, (today + timedelta(days=3)).isoformat()),
        ("Spotify Premium", "OTT", "Monthly", 119.0, 119.0, 24, 1, (today + timedelta(days=9)).isoformat()),
        ("Amazon Prime", "OTT", "Yearly", 1499.0, 1499.0, 14, 1, (today + timedelta(days=45)).isoformat()),
        ("ChatGPT Plus", "SaaS/Cloud", "Monthly", 1950.0, 1950.0, 18, 1, (today + timedelta(days=6)).isoformat()),
        ("Adobe Creative Cloud", "SaaS/Cloud", "Monthly", 1675.0, 1500.0, 1, 1, (today + timedelta(days=5)).isoformat()),
        ("iCloud+ 200GB", "SaaS/Cloud", "Monthly", 219.0, 219.0, 30, 1, (today + timedelta(days=16)).isoformat()),
        ("Cult.fit Elite Gym", "Fitness", "Quarterly", 4500.0, 4200.0, 1, 1, (today + timedelta(days=12)).isoformat()),
        ("BESCOM Electricity", "Utility", "Monthly", 2140.0, 1260.0, 30, 0, (today + timedelta(days=4)).isoformat()),
        ("JioFiber Broadband", "Telecom", "Monthly", 825.0, 825.0, 30, 1, (today + timedelta(days=11)).isoformat()),
        ("Airtel Postpaid Mobile", "Telecom", "Monthly", 749.0, 589.0, 28, 1, (today + timedelta(days=19)).isoformat()),
        ("Swiggy One", "Food/Lifestyle", "Quarterly", 349.0, 349.0, 9, 0, (today + timedelta(days=27)).isoformat()),
    ]
    cur.executemany(
        """
        INSERT INTO subscriptions
        (user_id, service_name, category, billing_cycle, amount_inr, avg_past_3m_amount,
         monthly_usage_count, auto_pay_enabled, next_renewal_date, status)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'Active')
        """,
        [(user_id, *s) for s in demo_subs],
    )

    months = ["2026-07", "2026-08", "2026-09", "2026-10", "2026-11", "2026-12"]
    elec_vals = [1190.0, 1240.0, 1280.0, 1210.0, 1310.0, 2140.0]
    wifi_vals = [825.0, 825.0, 825.0, 825.0, 825.0, 825.0]
    mob_vals = [589.0, 589.0, 589.0, 589.0, 589.0, 749.0]

    hist_rows = []
    for m, e, w, mb in zip(months, elec_vals, wifi_vals, mob_vals):
        hist_rows.append((user_id, "BESCOM Electricity", "Utility", m, e))
        hist_rows.append((user_id, "JioFiber Broadband", "Telecom", m, w))
        hist_rows.append((user_id, "Airtel Postpaid Mobile", "Telecom", m, mb))

    cur.executemany(
        """
        INSERT INTO bill_history (user_id, service_name, category, billing_month, amount_inr)
        VALUES (?, ?, ?, ?, ?)
        """,
        hist_rows,
    )


def reset_demo_data(user_id: int) -> None:
    """Resets demo records for clean repeat presentations."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM subscriptions WHERE user_id = ?", (user_id,))
    cur.execute("DELETE FROM bill_history WHERE user_id = ?", (user_id,))
    cur.execute("DELETE FROM usage_sessions WHERE user_id = ?", (user_id,))
    cur.execute("DELETE FROM ignored_free_apps WHERE user_id = ?", (user_id,))
    _seed_demo_records(cur, user_id)
    conn.commit()
    conn.close()


def register_user(
    username: str,
    full_name: str,
    password: str,
    monthly_income: float = 35000.0,
    monthly_budget_cap: float = 4500.0,
    email: str = "",
):
    conn = get_connection()
    cur = conn.cursor()
    try:
        cur.execute("ALTER TABLE users ADD COLUMN email TEXT DEFAULT ''")
    except sqlite3.OperationalError:
        pass
    try:
        cur.execute(
            """
            INSERT INTO users (username, full_name, password_hash, monthly_income, monthly_budget_cap, email)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (username.strip(), full_name.strip() or username.strip(), hash_password(password), monthly_income, monthly_budget_cap, email.strip()),
        )
        conn.commit()
        return True, "Account created successfully! You can now log in."
    except sqlite3.IntegrityError:
        return False, "Username already exists. Please choose a different username."
    finally:
        conn.close()

def authenticate_user(username: str, password: str) -> Optional[Dict]:
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM users WHERE username = ?", (username.strip(),))
    row = cur.fetchone()
    conn.close()
    if row and verify_password(password, row["password_hash"]):
        return dict(row)
    return None


def get_user_by_id(user_id: int) -> Optional[Dict]:
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM users WHERE id = ?", (user_id,))
    row = cur.fetchone()
    conn.close()
    return dict(row) if row else None


def update_user_financials(user_id: int, monthly_income: float, monthly_budget_cap: float) -> None:
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "UPDATE users SET monthly_income = ?, monthly_budget_cap = ? WHERE id = ?",
        (monthly_income, monthly_budget_cap, user_id),
    )
    conn.commit()
    conn.close()


def add_subscription(
    user_id: int,
    service_name: str,
    category: str,
    billing_cycle: str,
    amount_inr: float,
    avg_past_3m_amount: float,
    monthly_usage_count: int,
    auto_pay_enabled: int,
    next_renewal_date: str,
) -> None:
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO subscriptions
        (user_id, service_name, category, billing_cycle, amount_inr, avg_past_3m_amount,
         monthly_usage_count, auto_pay_enabled, next_renewal_date, status)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'Active')
        """,
        (
            user_id,
            service_name.strip(),
            category,
            billing_cycle,
            float(amount_inr),
            float(avg_past_3m_amount),
            int(monthly_usage_count),
            int(auto_pay_enabled),
            next_renewal_date,
        ),
    )
    conn.commit()
    conn.close()


def get_user_subscriptions(user_id: int, active_only: bool = False) -> pd.DataFrame:
    conn = get_connection()
    query = "SELECT * FROM subscriptions WHERE user_id = ?"
    if active_only:
        query += " AND status = 'Active'"
    query += " ORDER BY next_renewal_date ASC"
    df = pd.read_sql_query(query, conn, params=(user_id,))
    conn.close()
    return df


def update_subscription_item(
    sub_id: int, user_id: int, amount_inr: float, next_renewal_date: str, status: str
) -> None:
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """
        UPDATE subscriptions
        SET amount_inr = ?, next_renewal_date = ?, status = ?
        WHERE id = ? AND user_id = ?
        """,
        (float(amount_inr), str(next_renewal_date), status, int(sub_id), int(user_id)),
    )
    conn.commit()
    conn.close()


def delete_subscription(sub_id: int, user_id: int) -> None:
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM subscriptions WHERE id = ? AND user_id = ?", (int(sub_id), int(user_id)))
    conn.commit()
    conn.close()


def get_bill_history(user_id: int) -> pd.DataFrame:
    conn = get_connection()
    df = pd.read_sql_query(
        "SELECT * FROM bill_history WHERE user_id = ? ORDER BY billing_month ASC",
        conn,
        params=(user_id,),
    )
    conn.close()
    return df


def add_bill_history_entry(user_id: int, service_name: str, category: str, billing_month: str, amount_inr: float) -> None:
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO bill_history (user_id, service_name, category, billing_month, amount_inr)
        VALUES (?, ?, ?, ?, ?)
        """,
        (user_id, service_name.strip(), category, billing_month, float(amount_inr)),
    )
    conn.commit()
    conn.close()




def record_detected_usage_sessions(user_id: int, sessions_list: List[Dict]) -> int:
    """
    Inserts deduplicated OTT/app usage sessions (unique per 45-min session_bucket)
    and returns how many new sessions were added.
    """
    if not sessions_list:
        return 0
    conn = get_connection()
    cur = conn.cursor()
    inserted = 0
    for s in sessions_list:
        cur.execute(
            """
            INSERT OR IGNORE INTO usage_sessions
            (user_id, canonical_key, service_label, source_channel, session_bucket,
             session_timestamp, duration_minutes, activity_title)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                int(user_id),
                str(s["canonical_key"]),
                str(s["service_label"]),
                str(s["source_channel"]),
                str(s["session_bucket"]),
                str(s["session_timestamp"]),
                float(s.get("duration_minutes", 15.0)),
                str(s.get("activity_title", ""))[:140],
            ),
        )
        inserted += cur.rowcount
    conn.commit()
    conn.close()
    return inserted


def get_logged_usage_sessions(user_id: int, days: int = 30) -> pd.DataFrame:
    """Fetches recorded automatic OTT/App sessions over the past N days."""
    cutoff = (date.today() - timedelta(days=days)).isoformat()
    conn = get_connection()
    df = pd.read_sql_query(
        """
        SELECT canonical_key, service_label, source_channel, session_timestamp,
               duration_minutes, activity_title
        FROM usage_sessions
        WHERE user_id = ? AND session_timestamp >= ?
        ORDER BY session_timestamp DESC
        """,
        conn,
        params=(int(user_id), cutoff),
    )
    conn.close()
    return df


def bulk_sync_subscription_usage(user_id: int, usage_updates: Dict[int, int]) -> int:
    """Updates monthly_usage_count across matched subscriptions in SQLite."""
    if not usage_updates:
        return 0
    conn = get_connection()
    cur = conn.cursor()
    updated = 0
    for sub_id, count_val in usage_updates.items():
        cur.execute(
            "UPDATE subscriptions SET monthly_usage_count = ? WHERE id = ? AND user_id = ?",
            (int(count_val), int(sub_id), int(user_id)),
        )
        updated += cur.rowcount
    conn.commit()
    conn.close()
    return updated


def ignore_free_tier_app(user_id: int, canonical_key: str) -> None:
    """Marks a detected browser/desktop app as Free-Tier so it is excluded from subscription prompts."""
    conn = get_connection()
    conn.execute(
        "INSERT OR IGNORE INTO ignored_free_apps (user_id, canonical_key) VALUES (?, ?)",
        (int(user_id), str(canonical_key)),
    )
    conn.commit()
    conn.close()


def unignore_free_tier_app(user_id: int, canonical_key: str) -> None:
    conn = get_connection()
    conn.execute(
        "DELETE FROM ignored_free_apps WHERE user_id = ? AND canonical_key = ?",
        (int(user_id), str(canonical_key)),
    )
    conn.commit()
    conn.close()


def get_ignored_free_apps(user_id: int) -> List[str]:
    conn = get_connection()
    rows = conn.execute(
        "SELECT canonical_key FROM ignored_free_apps WHERE user_id = ?",
        (int(user_id),),
    ).fetchall()
    conn.close()
    return [str(r["canonical_key"]) for r in rows]
def save_user_email(user_id: int, email: str) -> None:
    conn = get_connection()
    cur = conn.cursor()
    try:
        cur.execute("ALTER TABLE users ADD COLUMN email TEXT DEFAULT ''")
    except sqlite3.OperationalError:
        pass
    cur.execute("UPDATE users SET email = ? WHERE id = ?", (email.strip(), int(user_id)))
    conn.commit()
    conn.close()


def get_user_email(user_id: int) -> str:
    conn = get_connection()
    cur = conn.cursor()
    try:
        cur.execute("ALTER TABLE users ADD COLUMN email TEXT DEFAULT ''")
    except sqlite3.OperationalError:
        pass
    row = cur.execute("SELECT email FROM users WHERE id = ?", (int(user_id),)).fetchone()
    conn.close()
    return (row["email"] or "").strip() if row and row["email"] else ""