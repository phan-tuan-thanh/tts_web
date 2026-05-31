from pydantic import BaseModel, Field, field_validator
from app.config import MAX_CHARS

class TTSRequest(BaseModel):
    text: str = Field(..., description="Văn bản cần chuyển sang giọng nói")
    voice_id: str = Field("default", description="Định danh giọng đọc")
    speed: float = Field(1.0, ge=0.5, le=2.0, description="Tốc độ nói (0.5 - 2.0)")
    pitch: float = Field(1.0, ge=0.5, le=1.5, description="Cao độ nói (0.5 - 1.5)")
    output_format: str = Field("mp3", description="Định dạng đầu ra (mp3/wav)")

    @field_validator("text")
    @classmethod
    def validate_text_length(cls, v: str) -> str:
        text_len = len(v.strip())
        if text_len == 0:
            raise ValueError("Văn bản không được để trống")
        if text_len > MAX_CHARS:
            raise ValueError(f"Độ dài văn bản vượt quá giới hạn cho phép ({MAX_CHARS} ký tự)")
        return v

    @field_validator("output_format")
    @classmethod
    def validate_format(cls, v: str) -> str:
        fmt = v.lower().strip()
        if fmt not in ["mp3", "wav"]:
            raise ValueError("Chỉ hỗ trợ định dạng mp3 hoặc wav")
        return fmt

class TTSResponse(BaseModel):
    task_id: str
    audio_url: str
    rtf: float
    gen_ms: float
    cache_hit: bool
