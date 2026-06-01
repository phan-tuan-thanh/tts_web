import pytest
import app.engine as eng
from app.engine import SupertonicEngine
from app.config import INTRA_OP_THREADS


@pytest.fixture(autouse=True)
def reset_engine_state(monkeypatch):
    # Ép MOCK mode cho toàn bộ test suite: trỏ MODEL_DIR sang đường dẫn không tồn tại
    # để test nhanh & xác định, không phụ thuộc model Supertonic 380MB có mặt hay không.
    monkeypatch.setattr(eng, "MODEL_DIR", "/nonexistent/supertonic-onnx", raising=False)

    e = SupertonicEngine()
    e.mock_mode = True
    e.not_ready = False
    e.session = None
    e.tts = None
    e.intra_op_threads = INTRA_OP_THREADS
    yield
    e.mock_mode = True
    e.not_ready = False
    e.session = None
    e.tts = None
    e.intra_op_threads = INTRA_OP_THREADS
