import os
import sqlite3
from datetime import date

from werkzeug.security import generate_password_hash

DB_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "expense_tracker.db")

CATEGORIES = ["Food", "Transport", "Bills", "Health", "Entertainment", "Shopping", "Other"]


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def create_user(name, email, password_hash):
    conn = get_db()
    existing = conn.execute(
        "SELECT id FROM users WHERE email = ?", (email,)
    ).fetchone()
    if existing:
        conn.close()
        return None

    cursor = conn.execute(
        "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
        (name, email, password_hash),
    )
    conn.commit()
    user_id = cursor.lastrowid
    conn.close()
    return user_id


def get_user_by_email(email):
    conn = get_db()
    user = conn.execute(
        "SELECT * FROM users WHERE email = ?", (email,)
    ).fetchone()
    conn.close()
    return user


def init_db():
    conn = get_db()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            created_at TEXT DEFAULT (datetime('now'))
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS expenses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            amount REAL NOT NULL,
            category TEXT NOT NULL,
            date TEXT NOT NULL,
            description TEXT,
            created_at TEXT DEFAULT (datetime('now')),
            FOREIGN KEY (user_id) REFERENCES users (id)
        )
    """)
    conn.commit()
    conn.close()


def seed_db():
    conn = get_db()
    existing = conn.execute("SELECT 1 FROM users LIMIT 1").fetchone()
    if existing:
        conn.close()
        return

    password_hash = generate_password_hash("demo123")
    cursor = conn.execute(
        "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
        ("Demo User", "demo@spendly.com", password_hash),
    )
    user_id = cursor.lastrowid

    today = date.today()
    sample_expenses = [
        (user_id, 12.50, "Food", today.replace(day=2).isoformat(), "Groceries"),
        (user_id, 45.00, "Transport", today.replace(day=3).isoformat(), "Gas"),
        (user_id, 89.99, "Bills", today.replace(day=5).isoformat(), "Electricity bill"),
        (user_id, 25.00, "Health", today.replace(day=8).isoformat(), "Pharmacy"),
        (user_id, 15.00, "Entertainment", today.replace(day=12).isoformat(), "Movie tickets"),
        (user_id, 60.00, "Shopping", today.replace(day=15).isoformat(), "New shoes"),
        (user_id, 8.75, "Other", today.replace(day=18).isoformat(), "Misc"),
        (user_id, 30.00, "Food", today.replace(day=20).isoformat(), "Restaurant"),
    ]
    conn.executemany(
        "INSERT INTO expenses (user_id, amount, category, date, description) VALUES (?, ?, ?, ?, ?)",
        sample_expenses,
    )
    conn.commit()
    conn.close()


def get_user_by_id(user_id):
    conn = get_db()
    user = conn.execute(
        "SELECT * FROM users WHERE id = ?", (user_id,)
    ).fetchone()
    conn.close()
    return user


def _with_date_filter(query, params, date_from, date_to):
    if date_from and date_to:
        query += " AND date BETWEEN ? AND ?"
        params.extend([date_from, date_to])
    return query


def get_expenses_for_user(user_id, date_from=None, date_to=None):
    conn = get_db()
    params = [user_id]
    query = _with_date_filter(
        "SELECT * FROM expenses WHERE user_id = ?", params, date_from, date_to
    )
    query += " ORDER BY date DESC, id DESC"
    expenses = conn.execute(query, params).fetchall()
    conn.close()
    return expenses


def get_total_spent(user_id, date_from=None, date_to=None):
    conn = get_db()
    params = [user_id]
    query = _with_date_filter(
        "SELECT COALESCE(SUM(amount), 0) AS total FROM expenses WHERE user_id = ?",
        params, date_from, date_to,
    )
    row = conn.execute(query, params).fetchone()
    conn.close()
    return row["total"]


def get_transaction_count(user_id, date_from=None, date_to=None):
    conn = get_db()
    params = [user_id]
    query = _with_date_filter(
        "SELECT COUNT(*) AS count FROM expenses WHERE user_id = ?", params, date_from, date_to
    )
    row = conn.execute(query, params).fetchone()
    conn.close()
    return row["count"]


def get_top_category(user_id, date_from=None, date_to=None):
    conn = get_db()
    params = [user_id]
    query = _with_date_filter(
        "SELECT category, SUM(amount) AS total FROM expenses WHERE user_id = ?",
        params, date_from, date_to,
    )
    query += " GROUP BY category ORDER BY total DESC LIMIT 1"
    row = conn.execute(query, params).fetchone()
    conn.close()
    return row["category"] if row else None


def get_category_breakdown(user_id, date_from=None, date_to=None):
    conn = get_db()
    params = [user_id]
    query = _with_date_filter(
        "SELECT category, SUM(amount) AS total FROM expenses WHERE user_id = ?",
        params, date_from, date_to,
    )
    query += " GROUP BY category ORDER BY total DESC"
    rows = conn.execute(query, params).fetchall()
    conn.close()
    grand_total = sum(row["total"] for row in rows)
    return [
        {
            "category": row["category"],
            "total": row["total"],
            "percent": round((row["total"] / grand_total) * 100) if grand_total else 0,
        }
        for row in rows
    ]
