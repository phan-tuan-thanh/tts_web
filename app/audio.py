import numpy as np
import logging

logger = logging.getLogger("tts_audio")

def apply_fade(pcm_data: bytes, sample_rate: int = 22050, fade_ms: int = 5) -> bytes:
    """Áp dụng fade-in/fade-out 5ms ở đầu/cuối của chunk PCM 16-bit mono để khử tiếng click."""
    if not pcm_data:
        return pcm_data
    
    # Chuyển đổi bytes PCM sang numpy array int16
    samples = np.frombuffer(pcm_data, dtype=np.int16).copy()
    num_samples = len(samples)
    
    # Số sample tương ứng với số ms fade
    fade_samples = int(sample_rate * fade_ms / 1000)
    if num_samples < fade_samples * 2:
        # Nếu câu quá ngắn, không thực hiện fade lớn hơn tổng chiều dài
        fade_samples = num_samples // 2
        
    if fade_samples <= 0:
        return pcm_data

    # Áp dụng fade-in tuyến tính
    fade_in_curve = np.linspace(0.0, 1.0, fade_samples)
    samples[:fade_samples] = (samples[:fade_samples] * fade_in_curve).astype(np.int16)
    
    # Áp dụng fade-out tuyến tính
    fade_out_curve = np.linspace(1.0, 0.0, fade_samples)
    samples[-fade_samples:] = (samples[-fade_samples:] * fade_out_curve).astype(np.int16)
    
    return samples.tobytes()

def concatenate_pcm(chunks: list[bytes], sample_rate: int = 22050, fade_ms: int = 5) -> bytes:
    """Nối nhiều khối PCM 16-bit mono lại với nhau có áp dụng fade chống click ở mép nối."""
    if not chunks:
        return b""
    
    processed_chunks = []
    for chunk in chunks:
        processed_chunks.append(apply_fade(chunk, sample_rate, fade_ms))
        
    return b"".join(processed_chunks)

def encode_pcm_to_mp3(pcm_data: bytes, sample_rate: int = 22050) -> bytes:
    """Mã hóa PCM 16-bit mono thành MP3 sử dụng thư viện lameenc (in-RAM, không dùng subprocess)."""
    try:
        import lameenc
    except ImportError as e:
        raise RuntimeError(
            "Thiếu thư viện 'lameenc' — bắt buộc để mã hóa MP3. "
            "Cài đặt: pip install lameenc"
        ) from e
        
    encoder = lameenc.Encoder()
    encoder.set_in_sample_rate(sample_rate)
    encoder.set_channels(1)  # Mono
    encoder.set_bit_rate(128)
    encoder.set_quality(2)  # Chất lượng cao
    
    mp3_data = encoder.encode(pcm_data)
    mp3_data += encoder.flush()
    return mp3_data
