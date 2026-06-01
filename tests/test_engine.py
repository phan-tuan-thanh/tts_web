import pytest
from app.engine import SupertonicEngine

@pytest.mark.anyio
async def test_engine_singleton():
    e1 = SupertonicEngine()
    e2 = SupertonicEngine()
    assert e1 is e2

@pytest.mark.anyio
async def test_engine_initialize_mock():
    # conftest ép MODEL_DIR không tồn tại -> initialize() phải vào MOCK mode.
    e = SupertonicEngine()
    await e.initialize()
    assert e.mock_mode is True
    assert e.not_ready is False

@pytest.mark.anyio
async def test_engine_inference_mock():
    e = SupertonicEngine()
    await e.initialize()
    pcm = await e.infer("xin chào", "default", 1.0, 1.0)
    assert len(pcm) > 0
    assert len(pcm) % 2 == 0

@pytest.mark.anyio
async def test_engine_not_ready_raises():
    """NOT_READY: có model nhưng pipeline chưa sẵn sàng -> infer() raise, KHÔNG serve mock.

    conftest.reset_engine_state lo việc khôi phục trạng thái singleton sau test.
    """
    e = SupertonicEngine()
    e.not_ready = True
    e.mock_mode = False
    with pytest.raises(NotImplementedError) as excinfo:
        await e.infer("thử nghiệm", "default", 1.0, 1.0)
    assert "Engine NOT_READY" in str(excinfo.value)
