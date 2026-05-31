import os

# Đường dẫn thư mục âm thanh
AUDIO_DIR = os.environ.get("AUDIO_DIR", "./data/audio")
# Đảm bảo thư mục tồn tại
os.makedirs(AUDIO_DIR, exist_ok=True)

# Số luồng ONNX Runtime intra_op
INTRA_OP_THREADS = int(os.environ.get("INTRA_OP_THREADS", os.cpu_count() or 4))

# Độ dài ký tự tối đa (mặc định 5000, cho phép cấu hình)
MAX_CHARS = int(os.environ.get("MAX_CHARS", "5000"))

# Đường dẫn mô hình ONNX
MODEL_PATH = os.environ.get("MODEL_PATH", "./model/supertonic_model.onnx")

# Đường dẫn SQLite database cho cache index
CACHE_DB_PATH = os.path.join(AUDIO_DIR, "cache_index.db")
