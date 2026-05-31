import pytest
from pydantic import ValidationError
from app.schemas import TTSRequest, TTSResponse
from app.config import MAX_CHARS

def test_tts_request_valid():
    req = TTSRequest(text="Xin chào", voice_id="default", speed=1.2, pitch=0.8, output_format="mp3")
    assert req.text == "Xin chào"
    assert req.speed == 1.2
    assert req.output_format == "mp3"

def test_tts_request_empty_text():
    with pytest.raises(ValidationError):
        TTSRequest(text="")

def test_tts_request_too_long_text():
    with pytest.raises(ValidationError):
        TTSRequest(text="a" * (MAX_CHARS + 1))

def test_tts_request_invalid_format():
    with pytest.raises(ValidationError):
        TTSRequest(text="hello", output_format="flac")

def test_tts_response():
    resp = TTSResponse(
        task_id="abc",
        audio_url="/static/abc.mp3",
        rtf=0.5,
        gen_ms=120.0,
        cache_hit=False
    )
    assert resp.task_id == "abc"
    assert resp.cache_hit is False
