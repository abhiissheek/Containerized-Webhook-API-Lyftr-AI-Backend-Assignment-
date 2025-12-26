"""Database models and initialization."""
import sqlite3
from app.config import settings


def init_db() -> None:
    """Initialize the database schema."""
    # Extract path from sqlite:////data/app.db format
    db_path = settings.DATABASE_URL.replace("sqlite:///", "")
    
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS messages (
            message_id TEXT PRIMARY KEY,
            from_msisdn TEXT NOT NULL,
            to_msisdn TEXT NOT NULL,
            ts TEXT NOT NULL,
            text TEXT,
            created_at TEXT NOT NULL
        )
    """)
    
    # Create index for filtering
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_from_msisdn ON messages(from_msisdn)
    """)
    
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_ts ON messages(ts)
    """)
    
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_text ON messages(text)
    """)
    
    conn.commit()
    conn.close()


def get_db_connection() -> sqlite3.Connection:
    """Get a database connection."""
    db_path = settings.DATABASE_URL.replace("sqlite:///", "")
    return sqlite3.connect(db_path)


def check_db_ready() -> bool:
    """Check if database is accessible and schema exists."""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='messages'")
        result = cursor.fetchone()
        conn.close()
        return result is not None
    except Exception:
        return False

