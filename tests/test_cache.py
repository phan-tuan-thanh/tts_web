import os
import pytest
import unicodedata
from app.cache import TTSCache

@pytest.fixture
def temp_cache(tmp_path, monkeypatch):
    db_file = tmp_path / "test_cache.db"
    monkeypatch.setattr("app.cache.CACHE_DB_PATH", str(db_file))
    cache = TTSCache()
    return cache

def test_key_stable_after_nfc(temp_cache):
    nfc = "Tiếng Việt"
    nfd = unicodedata.normalize("NFD", nfc)
    
    key_nfc = temp_cache.generate_key(nfc, "default", 1.0, 1.0, "mp3")
    key_nfd = temp_cache.generate_key(nfd, "default", 1.0, 1.0, "mp3")
    
    assert key_nfc == key_nfd

def test_set_get_hit_and_miss(temp_cache, tmp_path):
    # Tạo một file giả lập trên đĩa
    audio_file = tmp_path / "test_audio.mp3"
    audio_file.write_bytes(b"mock_mp3_data")
    
    # Lúc đầu chưa có -> Miss
    cached = temp_cache.get_cached_audio("hello", "default", 1.0, 1.0, "mp3")
    assert cached is None
    assert temp_cache.get_stats()["misses"] == 1
    
    # Ghi cache
    temp_cache.set_cached_audio("hello", "default", 1.0, 1.0, "mp3", str(audio_file))
    
    # Truy vấn lại -> Hit
    cached = temp_cache.get_cached_audio("hello", "default", 1.0, 1.0, "mp3")
    assert cached == str(audio_file)
    assert temp_cache.get_stats()["hits"] == 1
    assert temp_cache.get_stats()["cached_files_count"] == 1

def test_auto_cleanup_index_when_file_deleted(temp_cache, tmp_path):
    # Tạo file giả lập
    audio_file = tmp_path / "test_audio.mp3"
    audio_file.write_bytes(b"mock_mp3_data")
    
    # Ghi cache
    temp_cache.set_cached_audio("hello", "default", 1.0, 1.0, "mp3", str(audio_file))
    
    # Xóa file vật lý
    os.remove(audio_file)
    
    # Truy vấn lại -> Phải trả về None vì file không còn tồn tại trên đĩa
    cached = temp_cache.get_cached_audio("hello", "default", 1.0, 1.0, "mp3")
    assert cached is None
    # Index trong DB phải bị xóa
    assert temp_cache.get_stats()["cached_files_count"] == 0

def test_ping(temp_cache):
    assert temp_cache.ping() is True
    # Test ping thất bại khi db_path không hợp lệ hoặc bị khóa
    temp_cache.db_path = "/nonexistent_dir/nonexistent.db"
    assert temp_cache.ping() is False
