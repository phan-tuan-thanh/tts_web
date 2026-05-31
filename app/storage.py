import os
import time
import sqlite3
import logging
from app.config import AUDIO_DIR, CACHE_DB_PATH

logger = logging.getLogger("tts_storage")

def save_audio_file(file_name: str, data: bytes) -> str:
    """Lưu trữ dữ liệu âm thanh bytes vào đĩa local."""
    file_path = os.path.join(AUDIO_DIR, file_name)
    with open(file_path, "wb") as f:
        f.write(data)
    logger.info(f"💾 Đã lưu file âm thanh tại: {file_path}")
    return file_path

def clean_old_cache(max_age_days: int = 7):
    """Xóa các file âm thanh và bản ghi cache không được truy cập trong vòng N ngày."""
    now = time.time()
    cutoff_time = now - (max_age_days * 24 * 60 * 60)
    
    try:
        conn = sqlite3.connect(CACHE_DB_PATH)
        cursor = conn.cursor()
        
        # Tìm các record cần xóa (dựa vào last_accessed)
        cursor.execute(
            "SELECT key, file_path FROM cache_index WHERE last_accessed < ?",
            (cutoff_time,),
        )
        expired_records = cursor.fetchall()
        
        deleted_count = 0
        for key, file_path in expired_records:
            # Xóa file trên đĩa
            if os.path.exists(file_path):
                try:
                    os.remove(file_path)
                    logger.info(f"🗑️ Đã xóa file hết hạn: {file_path}")
                except Exception as e:
                    logger.error(f"❌ Không thể xóa file {file_path}: {e}")
            
            # Xóa record trong DB
            cursor.execute("DELETE FROM cache_index WHERE key = ?", (key,))
            deleted_count += 1
            
        conn.commit()
        conn.close()
        
        if deleted_count > 0:
            logger.info(f"🧹 Đã dọn dẹp {deleted_count} cache files hết hạn.")
    except Exception as e:
        logger.error(f"❌ Lỗi khi dọn dẹp cache: {e}")

def run_storage_cleanup_job():
    """Hàm wrapper chạy định kỳ trong background task."""
    logger.info("⏰ Bắt đầu tiến trình dọn dẹp đĩa định kỳ...")
    clean_old_cache(max_age_days=7)
