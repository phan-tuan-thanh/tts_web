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
async def test_engine_real_infer_fallback():
    e = SupertonicEngine()
    e.mock_mode = False
    pcm = await e.infer("thử nghiệm", "default", 1.0, 1.0)
    assert len(pcm) > 0
    e.mock_mode = True
