import pytest
from app.engine import SupertonicEngine

@pytest.mark.anyio
async def test_engine_singleton():
    e1 = SupertonicEngine()
    e2 = SupertonicEngine()
    assert e1 is e2

@pytest.mark.anyio
async def test_engine_initialize_mock():
    e = SupertonicEngine()
    await e.initialize()
    assert e.mock_mode is True

@pytest.mark.anyio
async def test_engine_inference_mock():
    e = SupertonicEngine()
    await e.initialize()
    pcm = await e.infer("xin chào", "default", 1.0, 1.0)
    assert len(pcm) > 0
    assert len(pcm) % 2 == 0

@pytest.mark.anyio
async def test_engine_real_infer_not_ready():
    e = SupertonicEngine()
    e.not_ready = True
    e.mock_mode = False
    with pytest.raises(NotImplementedError) as excinfo:
        await e.infer("thử nghiệm", "default", 1.0, 1.0)
    assert "Engine NOT_READY" in str(excinfo.value)

@pytest.mark.anyio
async def test_engine_real_infer_sync_not_ready():
    e = SupertonicEngine()
    with pytest.raises(NotImplementedError) as excinfo:
        e._real_infer_sync("thử nghiệm", "default", 1.0, 1.0)
    assert "Cần hiện thực _real_infer_sync" in str(excinfo.value)

@pytest.mark.anyio
async def test_engine_real_infer_not_implemented():
    """ONNX mode nhưng _real_infer_sync chưa hiện thực -> raise NotImplementedError."""
    e = SupertonicEngine()
    e.mock_mode = False
    e.not_ready = False
    with pytest.raises(NotImplementedError):
        await e.infer("thử nghiệm", "default", 1.0, 1.0)
