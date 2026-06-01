import os
import time
import logging
import asyncio
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware

from app.config import AUDIO_DIR, INTRA_OP_THREADS, STREAM_TOTAL_STEP
from app.schemas import TTSRequest, TTSResponse
from app.engine import SupertonicEngine
from app.text_pipeline import process_text_to_chunks
from app.cache import TTSCache
from app.audio import apply_fade, concatenate_pcm, encode_pcm_to_mp3
from app.storage import save_audio_file, run_storage_cleanup_job

# Thiết lập logs
logger = logging.getLogger("tts_main")
logging.basicConfig(level=logging.INFO)

# Khởi tạo Cache và Engine Singleton
cache = TTSCache()
engine = SupertonicEngine()

# Quản lý vòng đời ứng dụng (startup/shutdown)
@asynccontextmanager
async def lifespan(app: FastAPI):
    # Khởi tạo engine (load model ONNX hoặc chạy Mock)
    await engine.initialize()
    
    # Khởi tạo background task dọn dẹp bộ nhớ định kỳ mỗi 24h
    async def periodic_cleanup():
        while True:
            try:
                run_storage_cleanup_job()
            except Exception as e:
                logger.error(f"❌ Lỗi khi dọn dẹp định kỳ: {e}")
            await asyncio.sleep(24 * 60 * 60)  # Chạy lại sau 24 giờ
            
    cleanup_task = asyncio.create_task(periodic_cleanup())
    yield
    cleanup_task.cancel()

app = FastAPI(
    title="TTS Supertonic Web API",
    description="Hệ thống Text-to-Speech hiệu năng cao tối ưu hóa CPU cho giai đoạn MVP",
    version="1.0.0",
    lifespan=lifespan
)

# CORS Middleware cho trình duyệt
ALLOWED_ORIGINS = os.environ.get("ALLOWED_ORIGINS", "*").split(",")

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

# Phơi thư mục static để client có thể truy cập file audio tải về
app.mount("/static", StaticFiles(directory=AUDIO_DIR), name="static")

# Phơi thư mục demo để client truy cập giao diện kiểm thử.
# Dùng đường dẫn TUYỆT ĐỐI (theo vị trí file) để không phụ thuộc cwd khi chạy uvicorn,
# và CHỈ mount khi thư mục tồn tại (Docker image không copy demo/ -> tránh crash khi khởi động).
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEMO_DIR = os.path.join(BASE_DIR, "demo")
if os.path.isdir(DEMO_DIR):
    app.mount("/demo", StaticFiles(directory=DEMO_DIR, html=True), name="demo")
else:
    logger.warning(f"⚠️ Không tìm thấy thư mục demo tại '{DEMO_DIR}', bỏ qua mount /demo.")

@app.post("/tts", response_model=TTSResponse, summary="Tải xuống file âm thanh hoàn chỉnh")
async def generate_tts(request: TTSRequest):
    """API sinh ra file âm thanh hoàn chỉnh, hỗ trợ lưu cache."""
    start_time = time.time()

    # 0. Engine NOT_READY (có model nhưng signature chưa cấu hình) -> fail loud
    if engine.not_ready:
        raise HTTPException(
            status_code=503,
            detail="Engine chưa sẵn sàng phục vụ (real inference chưa cấu hình).",
        )

    # 0b. Voice không tồn tại -> 400 rõ ràng (tránh 500 giữa chừng)
    if not engine.voice_available(request.voice_id):
        raise HTTPException(
            status_code=400, detail=f"Giọng đọc '{request.voice_id}' không tồn tại."
        )

    # 1. Kiểm tra cache hit
    cached_path = cache.get_cached_audio(
        request.text, request.voice_id, request.speed, request.pitch, request.output_format
    )
    
    if cached_path:
        duration = time.time() - start_time
        file_name = os.path.basename(cached_path)
        return TTSResponse(
            task_id=cache.generate_key(request.text, request.voice_id, request.speed, request.pitch, request.output_format),
            audio_url=f"/static/{file_name}",
            rtf=0.0,  # Cache hit thì RTF là 0
            gen_ms=duration * 1000,
            cache_hit=True
        )

    # 2. Xử lý text pipeline
    chunks = process_text_to_chunks(request.text)
    if not chunks:
        raise HTTPException(status_code=400, detail="Văn bản sau khi chuẩn hóa không hợp lệ")

    # 3. Sinh âm thanh tuần tự qua các chunk (Inference)
    pcm_chunks = []
    try:
        for chunk_text in chunks:
            pcm = await engine.infer(
                chunk_text, request.voice_id, request.speed, request.pitch
            )
            pcm_chunks.append(pcm)
    except Exception as e:
        logger.error(f"❌ Lỗi trong quá trình inference: {e}")
        raise HTTPException(status_code=500, detail=f"Lỗi xử lý âm thanh: {str(e)}")

    # 4. Nối các chunk PCM và áp dụng fade-in/fade-out
    full_pcm = concatenate_pcm(pcm_chunks, engine.sample_rate)
    
    # 5. Mã hóa sang định dạng yêu cầu
    if request.output_format.lower() == "mp3":
        audio_data = encode_pcm_to_mp3(full_pcm, engine.sample_rate)
        file_ext = "mp3"
    else:
        # Nếu là wav, ta viết header wav (ở đây giả định wav 16-bit mono 22050Hz)
        audio_data = add_wav_header(full_pcm, engine.sample_rate)
        file_ext = "wav"

    # 6. Lưu file vào đĩa
    task_id = cache.generate_key(
        request.text, request.voice_id, request.speed, request.pitch, request.output_format
    )
    file_name = f"{task_id}.{file_ext}"
    saved_path = save_audio_file(file_name, audio_data)
    
    # 7. Lưu index vào cache
    cache.set_cached_audio(
        request.text, request.voice_id, request.speed, request.pitch, request.output_format, saved_path
    )
    
    # Tính toán chỉ số RTF
    gen_time_sec = time.time() - start_time
    audio_len_sec = len(full_pcm) / (engine.sample_rate * 2)  # 16-bit mono -> 2 bytes per sample
    rtf = gen_time_sec / audio_len_sec if audio_len_sec > 0 else 0.0

    return TTSResponse(
        task_id=task_id,
        audio_url=f"/static/{file_name}",
        rtf=round(rtf, 4),
        gen_ms=round(gen_time_sec * 1000, 2),
        cache_hit=False
    )

def _build_stream_response(request: TTSRequest) -> StreamingResponse:
    """Tạo StreamingResponse MP3 phát dần theo từng chunk (dùng chung cho GET & POST).

    Dùng STREAM_TOTAL_STEP (ít bước hơn /tts) để RTF gần realtime, giảm khựng khi phát.
    """
    # 0. Engine NOT_READY -> trả 503 TRƯỚC khi mở StreamingResponse
    if engine.not_ready:
        raise HTTPException(
            status_code=503,
            detail="Engine chưa sẵn sàng phục vụ (real inference chưa cấu hình).",
        )

    # 0b. Voice không tồn tại -> 400 rõ ràng (trước khi mở stream)
    if not engine.voice_available(request.voice_id):
        raise HTTPException(
            status_code=400, detail=f"Giọng đọc '{request.voice_id}' không tồn tại."
        )

    # 1. Cache hit (key kèm STREAM_TOTAL_STEP nên không lẫn với bản tải /tts)
    cached_path = cache.get_cached_audio(
        request.text, request.voice_id, request.speed, request.pitch, "mp3",
        total_step=STREAM_TOTAL_STEP,
    )
    if cached_path:
        def file_iterator():
            with open(cached_path, "rb") as f:
                while chunk := f.read(4096):
                    yield chunk
        return StreamingResponse(file_iterator(), media_type="audio/mpeg")

    # 2. Tách chunk + guard rỗng (raise 400 TRƯỚC khi mở stream)
    chunks = process_text_to_chunks(request.text)
    if not chunks:
        raise HTTPException(status_code=400, detail="Văn bản sau khi chuẩn hóa không hợp lệ")

    # 3. Generator phát dần từng chunk MP3
    async def gen_streaming():
        import lameenc
        enc = lameenc.Encoder()
        enc.set_in_sample_rate(engine.sample_rate)
        enc.set_channels(1)
        enc.set_bit_rate(128)
        enc.set_quality(2)

        accumulated_mp3 = b""
        completed = False
        try:
            for chunk_text in chunks:
                pcm = await engine.infer(
                    chunk_text, request.voice_id, request.speed, request.pitch,
                    total_step=STREAM_TOTAL_STEP,
                )
                pcm_faded = apply_fade(pcm, engine.sample_rate)
                mp3_chunk = bytes(enc.encode(pcm_faded))
                accumulated_mp3 += mp3_chunk
                yield mp3_chunk

            flush_chunk = bytes(enc.flush())
            accumulated_mp3 += flush_chunk
            yield flush_chunk
            completed = True
        finally:
            # Chỉ cache khi stream trọn vẹn (tránh cache file dở khi client ngắt)
            if completed:
                task_id = cache.generate_key(
                    request.text, request.voice_id, request.speed, request.pitch, "mp3",
                    total_step=STREAM_TOTAL_STEP,
                )
                try:
                    saved_path = save_audio_file(f"{task_id}.mp3", accumulated_mp3)
                    cache.set_cached_audio(
                        request.text, request.voice_id, request.speed, request.pitch, "mp3",
                        saved_path, total_step=STREAM_TOTAL_STEP,
                    )
                except Exception as e:
                    logger.error(f"❌ Lỗi khi tự động cache luồng stream: {e}")

    return StreamingResponse(gen_streaming(), media_type="audio/mpeg")


@app.post("/tts/stream", summary="Stream MP3 (POST, dùng cho API/script)")
async def stream_tts(request: TTSRequest):
    """API streaming MP3 cho TTFB thấp (gọi bằng POST + JSON body)."""
    return _build_stream_response(request)


@app.get("/tts/stream", summary="Stream MP3 (GET, để <audio> phát native dần)")
async def stream_tts_get(
    text: str = Query(..., description="Văn bản cần đọc"),
    voice_id: str = Query("default"),
    speed: float = Query(1.0, ge=0.5, le=2.0),
    pitch: float = Query(1.0, ge=0.5, le=1.5),
):
    """Bản GET để gán thẳng vào <audio src> — trình duyệt tự decode & phát dần."""
    request = TTSRequest(
        text=text, voice_id=voice_id, speed=speed, pitch=pitch, output_format="mp3"
    )
    return _build_stream_response(request)

@app.get("/healthz", summary="Kiểm tra trạng thái hệ thống")
async def health_check():
    """Kiểm tra sức khỏe dịch vụ, quyền ghi thư mục và kết nối DB."""
    # Kiểm tra thư mục chứa file
    write_ok = os.access(AUDIO_DIR, os.W_OK)
    
    # Kiểm tra database
    db_ok = cache.ping()

    # Engine NOT_READY: có model nhưng signature chưa cấu hình -> báo 503 tường minh
    if engine.not_ready:
        raise HTTPException(
            status_code=503,
            detail="Engine NOT_READY: tìm thấy model nhưng real inference chưa cấu hình.",
        )

    if not write_ok or not db_ok:
        raise HTTPException(
            status_code=503,
            detail=f"Dịch vụ không ổn định. Ghi ổ đĩa: {write_ok}, Kết nối DB: {db_ok}"
        )

    return {
        "status": "healthy",
        "engine_mode": "MOCK" if engine.mock_mode else "ONNX",
        "intra_op_threads": engine.intra_op_threads
    }

@app.get("/stats", summary="Lấy thống kê hệ năng của cache và request")
async def get_statistics():
    """Lấy các metric giám sát cơ bản."""
    return cache.get_stats()

# Helper function để thêm wav header cho PCM raw
def add_wav_header(pcm_data: bytes, sample_rate: int = 22050) -> bytes:
    """Đóng gói dữ liệu PCM thô 16-bit mono thành định dạng WAV tiêu chuẩn."""
    import struct
    
    num_samples = len(pcm_data) // 2
    bits_per_sample = 16
    channels = 1
    
    byte_rate = sample_rate * channels * bits_per_sample // 8
    block_align = channels * bits_per_sample // 8
    
    header = struct.pack(
        '<4sI4s4sIHHIIHH4sI',
        b'RIFF',
        36 + len(pcm_data),
        b'WAVE',
        b'fmt ',
        16,
        1,  # PCM format
        channels,
        sample_rate,
        byte_rate,
        block_align,
        bits_per_sample,
        b'data',
        len(pcm_data)
    )
    return header + pcm_data
