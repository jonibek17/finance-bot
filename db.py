import sqlite3
import logging
from datetime import datetime
from config import DB_PATH

logger = logging.getLogger(__name__)

# Category translation dictionary
CATEGORIES = {
    "expenses": {
        "food": {"ru": "Еда", "uz": "Oziq-ovqat", "en": "Food"},
        "transport": {"ru": "Транспорт", "uz": "Transport", "en": "Transport"},
        "housing": {"ru": "Жильё/коммуналка", "uz": "Uy-joy/Kommunal", "en": "Housing/Utilities"},
        "health": {"ru": "Здоровье", "uz": "Sog'liqni saqlash", "en": "Health"},
        "clothing": {"ru": "Одежда", "uz": "Kiyim-kechak", "en": "Clothing"},
        "entertainment": {"ru": "Развлечения", "uz": "Ko'ngilochar", "en": "Entertainment"},
        "other": {"ru": "Прочее", "uz": "Boshqa", "en": "Other"}
    },
    "income": {
        "salary": {"ru": "Зарплата", "uz": "Oylik maosh", "en": "Salary"},
        "other_income": {"ru": "Прочий доход", "uz": "Boshqa daromad", "en": "Other Income"}
    }
}

# Currency labels
CURRENCY_LABELS = {
    "UZS": {"ru": "сум", "uz": "so'm", "en": "UZS"},
    "USD": {"ru": "$", "uz": "$", "en": "$"},
    "RUB": {"ru": "₽", "uz": "₽", "en": "₽"},
}

def get_currency_label(currency_code: str, lang: str) -> str:
    labels = CURRENCY_LABELS.get(currency_code, CURRENCY_LABELS["UZS"])
    return labels.get(lang, labels["en"])

# Inverse lookup helper to find normalized key from user-faced names in any language
def get_normalized_category(category_name: str, transaction_type: str) -> str:
    category_name_lower = category_name.strip().lower()
    group = CATEGORIES["income"] if transaction_type == "income" else CATEGORIES["expenses"]

    # Try direct key match
    if category_name_lower in group:
        return category_name_lower

    # Match by translated values
    for key, translations in group.items():
        for lang, val in translations.items():
            if val.lower() == category_name_lower:
                return key

    return "other_income" if transaction_type == "income" else "other"

def get_db_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db_connection()
    cursor = conn.cursor()

    # Users table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            telegram_id INTEGER PRIMARY KEY,
            language TEXT NOT NULL,
            report_day INTEGER NOT NULL DEFAULT 1,
            report_hour INTEGER NOT NULL DEFAULT 12,
            currency TEXT NOT NULL DEFAULT 'UZS',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # Migration: add currency column if missing (for DBs created before this feature)
    try:
        cursor.execute("ALTER TABLE users ADD COLUMN currency TEXT NOT NULL DEFAULT 'UZS'")
    except sqlite3.OperationalError:
        pass  # Column already exists

    # Transactions table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            amount REAL NOT NULL,
            transaction_type TEXT NOT NULL CHECK(transaction_type IN ('income', 'expense')),
            category TEXT NOT NULL,
            description TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(telegram_id)
        )
    """)

    # Pending confirmations for transaction entry flow
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS pending_confirmations (
            telegram_id INTEGER PRIMARY KEY,
            amount REAL NOT NULL,
            transaction_type TEXT NOT NULL,
            category TEXT NOT NULL,
            description TEXT,
            reminder_count INTEGER DEFAULT 0,
            last_prompt_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            message_id INTEGER,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    conn.commit()
    conn.close()
    logger.info("Database initialized successfully.")

# User Operations
def get_user(telegram_id: int):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM users WHERE telegram_id = ?", (telegram_id,))
    row = cursor.fetchone()
    conn.close()
    return dict(row) if row else None

def get_all_users():
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM users")
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]

def create_or_update_user(telegram_id: int, language: str, report_day: int = 1, report_hour: int = 12, currency: str = "UZS"):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO users (telegram_id, language, report_day, report_hour, currency)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(telegram_id) DO UPDATE SET
            language = excluded.language,
            report_day = excluded.report_day,
            report_hour = excluded.report_hour,
            currency = excluded.currency
    """, (telegram_id, language, report_day, report_hour, currency))
    conn.commit()
    conn.close()

def update_user_language(telegram_id: int, language: str):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("UPDATE users SET language = ? WHERE telegram_id = ?", (language, telegram_id))
    conn.commit()
    conn.close()

def update_user_currency(telegram_id: int, currency: str):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("UPDATE users SET currency = ? WHERE telegram_id = ?", (currency, telegram_id))
    conn.commit()
    conn.close()

def update_user_schedule(telegram_id: int, report_day: int, report_hour: int):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("UPDATE users SET report_day = ?, report_hour = ? WHERE telegram_id = ?",
                   (report_day, report_hour, telegram_id))
    conn.commit()
    conn.close()

# Transaction Operations
def add_transaction(user_id: int, amount: float, transaction_type: str, category: str, description: str = None) -> int:
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO transactions (user_id, amount, transaction_type, category, description, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (user_id, amount, transaction_type, category, description, datetime.now().isoformat()))
    tx_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return tx_id

def get_last_transaction(user_id: int):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT * FROM transactions
        WHERE user_id = ?
        ORDER BY created_at DESC, id DESC LIMIT 1
    """, (user_id,))
    row = cursor.fetchone()
    conn.close()
    return dict(row) if row else None

def delete_transaction(tx_id: int):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM transactions WHERE id = ?", (tx_id,))
    conn.commit()
    conn.close()

def update_transaction(tx_id: int, amount: float = None, category: str = None, description: str = None):
    conn = get_db_connection()
    cursor = conn.cursor()
    fields = []
    values = []
    if amount is not None:
        fields.append("amount = ?")
        values.append(amount)
    if category is not None:
        fields.append("category = ?")
        values.append(category)
    if description is not None:
        fields.append("description = ?")
        values.append(description)

    if not fields:
        conn.close()
        return

    values.append(tx_id)
    cursor.execute(f"UPDATE transactions SET {', '.join(fields)} WHERE id = ?", tuple(values))
    conn.commit()
    conn.close()

def get_transactions_for_month(user_id: int, year: int, month: int):
    conn = get_db_connection()
    cursor = conn.cursor()
    month_str = f"{month:02d}"
    prefix = f"{year}-{month_str}"
    cursor.execute("""
        SELECT * FROM transactions
        WHERE user_id = ? AND strftime('%Y-%m', created_at) = ?
        ORDER BY created_at ASC
    """, (user_id, prefix))
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]

# Pending Confirmations Operations
def set_pending_confirmation(telegram_id: int, amount: float, transaction_type: str, category: str, description: str, message_id: int):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO pending_confirmations (telegram_id, amount, transaction_type, category, description, reminder_count, last_prompt_at, message_id)
        VALUES (?, ?, ?, ?, ?, 0, ?, ?)
        ON CONFLICT(telegram_id) DO UPDATE SET
            amount = excluded.amount,
            transaction_type = excluded.transaction_type,
            category = excluded.category,
            description = excluded.description,
            reminder_count = 0,
            last_prompt_at = excluded.last_prompt_at,
            message_id = excluded.message_id
    """, (telegram_id, amount, transaction_type, category, description, datetime.now().isoformat(), message_id))
    conn.commit()
    conn.close()

def get_pending_confirmation(telegram_id: int):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM pending_confirmations WHERE telegram_id = ?", (telegram_id,))
    row = cursor.fetchone()
    conn.close()
    return dict(row) if row else None

def delete_pending_confirmation(telegram_id: int):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM pending_confirmations WHERE telegram_id = ?", (telegram_id,))
    conn.commit()
    conn.close()

def get_all_pending_confirmations():
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM pending_confirmations")
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]

def update_pending_reminder(telegram_id: int, reminder_count: int, last_prompt_at: str):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        UPDATE pending_confirmations
        SET reminder_count = ?, last_prompt_at = ?
        WHERE telegram_id = ?
    """, (reminder_count, last_prompt_at, telegram_id))
    conn.commit()
    conn.close()

# Stats Operations (all support excluding the admin's own test data)
def count_users(exclude_id: int = None) -> int:
    conn = get_db_connection()
    cursor = conn.cursor()
    if exclude_id:
        cursor.execute("SELECT COUNT(*) as cnt FROM users WHERE telegram_id != ?", (exclude_id,))
    else:
        cursor.execute("SELECT COUNT(*) as cnt FROM users")
    count = cursor.fetchone()["cnt"]
    conn.close()
    return count

def count_transactions_today(exclude_id: int = None) -> int:
    conn = get_db_connection()
    cursor = conn.cursor()
    if exclude_id:
        cursor.execute(
            "SELECT COUNT(*) as cnt FROM transactions WHERE date(created_at) = date('now') AND user_id != ?",
            (exclude_id,)
        )
    else:
        cursor.execute("SELECT COUNT(*) as cnt FROM transactions WHERE date(created_at) = date('now')")
    count = cursor.fetchone()["cnt"]
    conn.close()
    return count

def count_transactions_this_month(exclude_id: int = None) -> int:
    conn = get_db_connection()
    cursor = conn.cursor()
    if exclude_id:
        cursor.execute(
            "SELECT COUNT(*) as cnt FROM transactions WHERE strftime('%Y-%m', created_at) = strftime('%Y-%m', 'now') AND user_id != ?",
            (exclude_id,)
        )
    else:
        cursor.execute("SELECT COUNT(*) as cnt FROM transactions WHERE strftime('%Y-%m', created_at) = strftime('%Y-%m', 'now')")
    count = cursor.fetchone()["cnt"]
    conn.close()
    return count

def get_top_category_this_month(exclude_id: int = None):
    conn = get_db_connection()
    cursor = conn.cursor()
    if exclude_id:
        cursor.execute("""
            SELECT category, COUNT(*) as cnt FROM transactions
            WHERE transaction_type = 'expense' AND strftime('%Y-%m', created_at) = strftime('%Y-%m', 'now') AND user_id != ?
            GROUP BY category
            ORDER BY cnt DESC
            LIMIT 1
        """, (exclude_id,))
    else:
        cursor.execute("""
            SELECT category, COUNT(*) as cnt FROM transactions
            WHERE transaction_type = 'expense' AND strftime('%Y-%m', created_at) = strftime('%Y-%m', 'now')
            GROUP BY category
            ORDER BY cnt DESC
            LIMIT 1
        """)
    row = cursor.fetchone()
    conn.close()
    return dict(row) if row else None

def get_avg_transactions_per_user_this_month(exclude_id: int = None) -> float:
    conn = get_db_connection()
    cursor = conn.cursor()
    if exclude_id:
        cursor.execute(
            "SELECT COUNT(*) as cnt FROM transactions WHERE strftime('%Y-%m', created_at) = strftime('%Y-%m', 'now') AND user_id != ?",
            (exclude_id,)
        )
    else:
        cursor.execute("SELECT COUNT(*) as cnt FROM transactions WHERE strftime('%Y-%m', created_at) = strftime('%Y-%m', 'now')")
    total_tx = cursor.fetchone()["cnt"]

    if exclude_id:
        cursor.execute("SELECT COUNT(*) as cnt FROM users WHERE telegram_id != ?", (exclude_id,))
    else:
        cursor.execute("SELECT COUNT(*) as cnt FROM users")
    total_users = cursor.fetchone()["cnt"]
    conn.close()

    if total_users == 0:
        return 0.0
    return total_tx / total_users

def get_new_users_last_7_days(exclude_id: int = None) -> int:
    conn = get_db_connection()
    cursor = conn.cursor()
    if exclude_id:
        cursor.execute(
            "SELECT COUNT(*) as cnt FROM users WHERE created_at >= datetime('now', '-7 days') AND telegram_id != ?",
            (exclude_id,)
        )
    else:
        cursor.execute("SELECT COUNT(*) as cnt FROM users WHERE created_at >= datetime('now', '-7 days')")
    count = cursor.fetchone()["cnt"]
    conn.close()
    return count