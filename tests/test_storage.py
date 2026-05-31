import os
import pytest
import sqlite3
import time
from app.storage import save_audio_file, clean_old_cache, run_storage_cleanup_job

@pytest.fixture(autouse=True)
def mock_storage_config(tmp_path, monkeypatch):
    monkeypatch.setattr("app.storage.AUDIO_DIR", str(tmp_path))
    db_path = tmp_path / "test_cache_storage.db"
    monkeypatch.setattr("app.storage.CACHE_DB_PATH", str(db_path))
    
    conn = sqlite3.connect(str(db_path))
    cursor = conn.cursor()
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS cache_index (
            key TEXT PRIMARY KEY,
            file_path TEXT NOT NULL,
            created_at REAL NOT NULL,
            last_accessed REAL NOT NULL
        )
        """
    )
    conn.commit()
    conn.close()

def test_save_audio_file(tmp_path):
    file_path = save_audio_file("test_file.mp3", b"audio_content")
    assert os.path.exists(file_path)
    assert open(file_path, "rb").read() == b"audio_content"

def test_clean_old_cache(tmp_path):
    db_path = os.path.join(str(tmp_path), "test_cache_storage.db")
    
    expired_file = save_audio_file("expired.mp3", b"expired")
    valid_file = save_audio_file("valid.mp3", b"valid")
    
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    now = time.time()
    expired_time = now - (10 * 24 * 60 * 60)
    cursor.execute(
        "INSERT INTO cache_index VALUES (?, ?, ?, ?)",
        ("key_exp", expired_file, expired_time, expired_time)
    )
    cursor.execute(
        "INSERT INTO cache_index VALUES (?, ?, ?, ?)",
        ("key_val", valid_file, now, now)
    )
    conn.commit()
    conn.close()
    
    clean_old_cache(max_age_days=7)
    
    assert not os.path.exists(expired_file)
    assert os.path.exists(valid_file)
    
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    cursor.execute("SELECT key FROM cache_index")
    keys = [row[0] for row in cursor.fetchall()]
    conn.close()
    
    assert "key_val" in keys
    assert "key_exp" not in keys

def test_run_storage_cleanup_job():
    run_storage_cleanup_job()
