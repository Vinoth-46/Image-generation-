import os
import sqlite3
import logging
from datetime import datetime

logger = logging.getLogger(__name__)

DB_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "news_minimal.db")

def init_db():
    """Initialize the local SQLite database and create tables if they do not exist."""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS processed_news (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            headline TEXT UNIQUE NOT NULL,
            category TEXT,
            region TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.commit()
    conn.close()
    logger.info(f"SQLite database initialized successfully at {DB_PATH}")

def is_duplicate(headline: str) -> bool:
    """Check if a headline (or extremely similar headline) already exists in SQLite."""
    if not headline:
        return False
    init_db()  # Ensure DB is initialized
    
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    # Simple clean normalization for matching
    clean_headline = headline.strip().lower()
    
    # Match exact or extremely similar headlines
    cursor.execute("SELECT headline FROM processed_news")
    rows = cursor.fetchall()
    
    conn.close()
    
    import re
    new_words = set(re.findall(r'\w+', clean_headline))
    if not new_words:
        return False
        
    for row in rows:
        past_headline = row[0].strip().lower()
        if past_headline == clean_headline:
            return True
            
        old_words = set(re.findall(r'\w+', past_headline))
        intersection = new_words.intersection(old_words)
        union = new_words.union(old_words)
        similarity = len(intersection) / len(union) if union else 0
        if similarity > 0.75: # Similar threshold to avoid duplicate stories
            return True
            
    return False

def save_news(headline: str, category: str = None, region: str = None):
    """Save a successfully processed news headline in the SQLite database."""
    init_db()
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    try:
        cursor.execute(
            "INSERT INTO processed_news (headline, category, region) VALUES (?, ?, ?)",
            (headline.strip(), category, region)
        )
        conn.commit()
        logger.info(f"Saved headline to SQLite processed_news: {headline}")
    except sqlite3.IntegrityError:
        # Already exists
        pass
    except Exception as e:
        logger.error(f"Failed to save headline to SQLite: {e}")
    finally:
        conn.close()

if __name__ == "__main__":
    init_db()
    print(f"Is duplicate 'Test Headline': {is_duplicate('Test Headline')}")
    save_news("Test Headline", "Tech", "Global")
    print(f"Is duplicate 'Test Headline' after save: {is_duplicate('Test Headline')}")
