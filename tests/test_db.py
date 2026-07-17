import os
import tempfile
import pytest
import sqlite3

# Set environment variable DB_PATH to a temporary file before importing db
db_fd, temp_db_path = tempfile.mkstemp()
os.environ["DB_PATH"] = temp_db_path

# Import config first to make sure it loads DB_PATH correctly, then import db
import config
config.DB_PATH = temp_db_path
import db

@pytest.fixture(autouse=True)
def setup_and_teardown_db():
    db.init_db()
    yield
    # Clean tables
    conn = db.get_db_connection()
    cursor = conn.cursor()
    cursor.execute("DROP TABLE IF EXISTS pending_confirmations")
    cursor.execute("DROP TABLE IF EXISTS transactions")
    cursor.execute("DROP TABLE IF EXISTS users")
    conn.commit()
    conn.close()

def test_create_or_update_user():
    db.create_or_update_user(12345, "ru", 15, 18)
    user = db.get_user(12345)
    assert user is not None
    assert user["language"] == "ru"
    assert user["report_day"] == 15
    assert user["report_hour"] == 18

    # Test update
    db.create_or_update_user(12345, "uz", 1, 10)
    user = db.get_user(12345)
    assert user["language"] == "uz"
    assert user["report_day"] == 1
    assert user["report_hour"] == 10

def test_add_and_delete_transaction():
    db.create_or_update_user(12345, "ru")
    tx_id = db.add_transaction(12345, 50000.0, "expense", "food", "Lunch")
    assert tx_id is not None
    
    last_tx = db.get_last_transaction(12345)
    assert last_tx is not None
    assert last_tx["id"] == tx_id
    assert last_tx["amount"] == 50000.0
    assert last_tx["transaction_type"] == "expense"
    assert last_tx["category"] == "food"
    assert last_tx["description"] == "Lunch"

    # Delete transaction
    db.delete_transaction(tx_id)
    last_tx = db.get_last_transaction(12345)
    assert last_tx is None

def test_get_transactions_for_month():
    db.create_or_update_user(12345, "ru")
    db.add_transaction(12345, 10000.0, "expense", "transport", "Bus")
    
    # Check transactions for current month
    from datetime import datetime
    today = datetime.now()
    txs = db.get_transactions_for_month(12345, today.year, today.month)
    assert len(txs) == 1
    assert txs[0]["description"] == "Bus"

def test_pending_confirmations():
    db.set_pending_confirmation(12345, 15000.0, "expense", "food", "Snack", 999)
    pending = db.get_pending_confirmation(12345)
    assert pending is not None
    assert pending["amount"] == 15000.0
    assert pending["message_id"] == 999
    
    # Delete pending
    db.delete_pending_confirmation(12345)
    pending = db.get_pending_confirmation(12345)
    assert pending is None
