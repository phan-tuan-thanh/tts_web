import os
import hashlib
import sqlite3
import time
import logging
from app.config import CACHE_DB_PATH, TTS_TOTAL_STEP
from app.text_pipeline import normalize_text

logger = logging.getLogger("tts_cache")

class TTSCache:
    def __init__(self):
        self.db_path = CACHE_DB_PATH
        self._init_db()
        # Stats được lưu trong bộ nhớ RAM, sẽ bị reset khi ứng dụng restart.
        # Đối với production, khuyến nghị lưu trữ lâu dài trong một bảng SQLite riêng hoặc hệ thống metric.
        self.stats = {"hits": 0, "misses": 0}

    def _init_db(self):
        """Khởi tạo SQLite database để quản lý index cache."""
        try:
            conn = sqlite3.connect(self.db_path)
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
            logger.info(f"💾 Đã khởi tạo cache database tại {self.db_path}")
        except Exception as e:
            logger.error(f"❌ Lỗi khi khởi tạo database: {e}")

    def ping(self) -> bool:
        """Kiểm tra kết nối DB cho health check."""
        try:
            conn = sqlite3.connect(self.db_path)
            conn.execute("SELECT 1")
            conn.close()
            return True
        except Exception:
            return False

    def generate_key(
        self, text: str, voice_id: str, speed: float, pitch: float, output_format: str,
        total_step: int = None,
    ) -> str:
        """Sinh mã SHA-256 duy nhất dựa trên các tham số đầu vào đã được chuẩn hóa.

        total_step được đưa vào key để bản stream (ít bước) và bản tải file (nhiều bước)
        KHÔNG dùng chung cache (vì âm thanh khác nhau).
        """
        # 1. Chuẩn hóa văn bản sang NFC trước khi hash
        normalized_text = normalize_text(text)
        step = total_step if total_step is not None else TTS_TOTAL_STEP

        # 2. Tạo chuỗi cấu hình đồng nhất
        config_str = (
            f"text={normalized_text}|voice={voice_id}|"
            f"speed={speed:.2f}|pitch={pitch:.2f}|format={output_format}|step={step}"
        )
        
        # 3. Hash SHA-256
        hasher = hashlib.sha256()
        hasher.update(config_str.encode("utf-8"))
        return hasher.hexdigest()

    def get_cached_audio(
        self, text: str, voice_id: str, speed: float, pitch: float, output_format: str,
        total_step: int = None,
    ) -> str | None:
        """Kiểm tra cache hit và trả về đường dẫn file âm thanh nếu có."""
        key = self.generate_key(text, voice_id, speed, pitch, output_format, total_step)
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            cursor.execute(
                "SELECT file_path FROM cache_index WHERE key = ?", (key,)
            )
            row = cursor.fetchone()
            
            if row:
                file_path = row[0]
                # Kiểm tra xem file thật sự tồn tại trên đĩa không
                if os.path.exists(file_path):
                    # Cập nhật thời gian truy cập gần nhất (cho thuật toán LRU dọn rác)
                    cursor.execute(
                        "UPDATE cache_index SET last_accessed = ? WHERE key = ?",
                        (time.time(), key),
                    )
                    conn.commit()
                    conn.close()
                    self.stats["hits"] += 1
                    logger.info(f"🎯 Cache HIT: {key}")
                    return file_path
                else:
                    # Nếu file trên đĩa đã bị xóa, xóa index khỏi DB
                    cursor.execute("DELETE FROM cache_index WHERE key = ?", (key,))
                    conn.commit()
            
            conn.close()
        except Exception as e:
            logger.error(f"❌ Lỗi khi truy vấn cache: {e}")
            
        self.stats["misses"] += 1
        logger.info(f"💨 Cache MISS cho key: {key[:8]}...")
        return None

    def set_cached_audio(
        self,
        text: str,
        voice_id: str,
        speed: float,
        pitch: float,
        output_format: str,
        file_path: str,
        total_step: int = None,
    ):
        """Lưu đường dẫn file âm thanh vào index cache."""
        key = self.generate_key(text, voice_id, speed, pitch, output_format, total_step)
        now = time.time()
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT OR REPLACE INTO cache_index (key, file_path, created_at, last_accessed)
                VALUES (?, ?, ?, ?)
                """,
                (key, file_path, now, now),
            )
            conn.commit()
            conn.close()
            logger.info(f"📝 Đã lưu index cache cho key: {key}")
        except Exception as e:
            logger.error(f"❌ Lỗi khi lưu cache: {e}")

    def get_stats(self) -> dict:
        """Lấy thông số thống kê về cache."""
        total = self.stats["hits"] + self.stats["misses"]
        hit_rate = (self.stats["hits"] / total * 100) if total > 0 else 0.0
        
        # Đếm số lượng record trong SQLite
        total_records = 0
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*) FROM cache_index")
            total_records = cursor.fetchone()[0]
            conn.close()
        except Exception:
            pass
            
        return {
            "total_requests": total,
            "hits": self.stats["hits"],
            "misses": self.stats["misses"],
            "hit_rate_percent": round(hit_rate, 2),
            "cached_files_count": total_records,
        }
