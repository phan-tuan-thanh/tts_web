import pytest
from app.engine import SupertonicEngine
from app.config import INTRA_OP_THREADS

@pytest.fixture(autouse=True)
def reset_engine_state():
    e = SupertonicEngine()
    e.mock_mode = True
    e.not_ready = False
    e.session = None
    e.intra_op_threads = INTRA_OP_THREADS
    yield
    e.mock_mode = True
    e.not_ready = False
    e.session = None
    e.intra_op_threads = INTRA_OP_THREADS
