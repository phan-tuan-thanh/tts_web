import os

# Đường dẫn thư mục âm thanh
AUDIO_DIR = os.environ.get("AUDIO_DIR", "./data/audio")
# Đảm bảo thư mục tồn tại
os.makedirs(AUDIO_DIR, exist_ok=True)

# Số luồng ONNX Runtime intra_op
INTRA_OP_THREADS = int(os.environ.get("INTRA_OP_THREADS", os.cpu_count() or 4))

# Độ dài ký tự tối đa (mặc định 5000, cho phép cấu hình)
MAX_CHARS = int(os.environ.get("MAX_CHARS", "5000"))

# --- Supertonic-3 (pipeline 4 model ONNX) ---
# Thư mục chứa các file ONNX + tokenizer + config (text_encoder.onnx, duration_predictor.onnx,
# vector_estimator.onnx, vocoder.onnx, tts.json, unicode_indexer.json).
MODEL_DIR = os.environ.get("MODEL_DIR", "./model/supertonic-3/onnx")
# Thư mục chứa các voice style (F1.json, M1.json, ...).
VOICE_DIR = os.environ.get("VOICE_DIR", "./model/supertonic-3/voice_styles")
# Ngôn ngữ mặc định (mã ISO Supertonic hỗ trợ: en, vi, ko, ja, ...).
DEFAULT_LANG = os.environ.get("DEFAULT_LANG", "vi")
# Voice mặc định khi request gửi voice_id="default".
DEFAULT_VOICE = os.environ.get("DEFAULT_VOICE", "F1")
# Số bước ODE flow-matching (cao hơn = chất lượng tốt hơn nhưng chậm hơn). Reference mặc định 8;
# tiếng Việt cần ~32 để hết hiện tượng "giật/lèm bèm".
TTS_TOTAL_STEP = int(os.environ.get("TTS_TOTAL_STEP", "32"))
# Số bước cho endpoint stream: thấp hơn để RTF gần < 1 (phát gần realtime, ít khựng).
STREAM_TOTAL_STEP = int(os.environ.get("STREAM_TOTAL_STEP", "16"))
# Hệ số tốc độ nền: duration predictor tiếng Việt dự đoán hơi dài gây "lắp từ" -> nhân nền 1.5
# cho tự nhiên. speed thực tế = request.speed * SPEED_BASE (UI vẫn chỉnh tương đối được).
SPEED_BASE = float(os.environ.get("SPEED_BASE", "1.5"))

# Đường dẫn SQLite database cho cache index
CACHE_DB_PATH = os.path.join(AUDIO_DIR, "cache_index.db")
