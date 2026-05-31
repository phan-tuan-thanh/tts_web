import pytest
import numpy as np
from app.audio import apply_fade, concatenate_pcm, encode_pcm_to_mp3

def test_apply_fade_empty():
    assert apply_fade(b"") == b""

def test_apply_fade_short():
    pcm_data = b"\x00" * 100
    res = apply_fade(pcm_data)
    assert len(res) == 100

def test_apply_fade_normal():
    pcm_data = (np.ones(1000, dtype=np.int16) * 1000).tobytes()
    res = apply_fade(pcm_data)
    assert len(res) == 2000
    samples_out = np.frombuffer(res, dtype=np.int16)
    assert samples_out[0] == 0
    assert samples_out[-1] == 0
    assert samples_out[500] == 1000

def test_concatenate_pcm():
    assert concatenate_pcm([]) == b""
    chunk1 = b"\x00" * 400
    chunk2 = b"\x00" * 400
    res = concatenate_pcm([chunk1, chunk2])
    assert len(res) == 800

def test_encode_pcm_to_mp3():
    pcm_data = (np.sin(np.linspace(0, 1, 22050)) * 32767).astype(np.int16).tobytes()
    mp3_data = encode_pcm_to_mp3(pcm_data)
    assert len(mp3_data) > 0
