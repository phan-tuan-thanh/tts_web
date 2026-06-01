import os
import time
import logging
import asyncio
import numpy as np
import anyio
from app.config import (
    MODEL_DIR, VOICE_DIR, INTRA_OP_THREADS,
    DEFAULT_LANG, DEFAULT_VOICE, TTS_TOTAL_STEP, SPEED_BASE,
)
from app.supertonic import SupertonicTTS

# Setup log
logger = logging.getLogger("tts_engine")

class SupertonicEngine:
    _instance = None
    _lock = asyncio.Lock()

    # Hằng số ở mức code: bật True KHI và CHỈ KHI _real_infer_sync đã được
    # hiện thực đúng signature thực tế của Supertonic. Dùng để chặn việc deploy
    # nhầm model thật trong khi code inference chưa sẵn sàng.
    REAL_INFER_READY = True

    def __new__(cls, *args, **kwargs):
        if not cls._instance:
            cls._instance = super(SupertonicEngine, cls).__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        if self._initialized:
            return
        self.session = None
        # 3 trạng thái hoạt động của engine:
        #   MOCK     : mock_mode=True,  not_ready=False -> phục vụ mock có chủ đích (không có file model)
        #   ONNX     : mock_mode=False, not_ready=False -> inference thật
        #   NOT_READY: mock_mode=False, not_ready=True  -> có model nhưng signature chưa cấu hình -> 503
        self.mock_mode = True
        self.not_ready = False
        self.intra_op_threads = INTRA_OP_THREADS
        self.tts = None  # SupertonicTTS (chỉ tạo ở ONNX mode)
        self.semaphore = asyncio.Semaphore(1)  # Giới hạn 1 inference tuần tự trên CPU
        self.sample_rate = 22050  # MOCK: 22050Hz; ONNX: cập nhật theo tts.json (44100)
        self._initialized = True

    async def initialize(self):
        """Khởi tạo session ONNX Runtime hoặc bật chế độ Mock nếu không tìm thấy mô hình."""
        async with self._lock:
            # Đã ở trạng thái cuối (ONNX đã tải hoặc NOT_READY) -> bỏ qua
            if self.session is not None or self.not_ready or not self.mock_mode:
                return

            # --- Trạng thái MOCK: không có model -> mock CÓ CHỦ ĐÍCH ---
            if not SupertonicTTS.required_files_exist(MODEL_DIR):
                logger.warning(
                    f"⚠️ Không tìm thấy đầy đủ model Supertonic tại '{MODEL_DIR}'. "
                    "Hệ thống sẽ chạy ở chế độ MOCK (giả lập âm thanh PCM)."
                )
                self.mock_mode = True
                self.not_ready = False
                return

            # --- Trạng thái NOT_READY: có model nhưng code chưa sẵn sàng -> fail loud ---
            if not self.REAL_INFER_READY:
                logger.error(
                    f"❌ Tìm thấy model tại '{MODEL_DIR}' nhưng pipeline inference chưa sẵn sàng. "
                    "Engine -> NOT_READY (mọi request trả 503). KHÔNG tải ONNX session."
                )
                self.mock_mode = False
                self.not_ready = True
                return

            # --- Trạng thái ONNX: tải pipeline 4 model Supertonic + warmup ---
            try:
                import onnxruntime as ort

                logger.info(f"🚀 Đang tải pipeline Supertonic-3 từ '{MODEL_DIR}'...")
                opts = ort.SessionOptions()
                opts.intra_op_num_threads = INTRA_OP_THREADS
                opts.inter_op_num_threads = 1
                opts.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
                opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL

                self.tts = SupertonicTTS(
                    MODEL_DIR, VOICE_DIR, opts, ["CPUExecutionProvider"]
                )
                self.session = self.tts.vocoder_ort  # đánh dấu đã load (dùng cho guard initialize)
                self.sample_rate = self.tts.sample_rate
                self.intra_op_threads = INTRA_OP_THREADS
                self.mock_mode = False
                self.not_ready = False
                logger.info(
                    f"✅ Đã load Supertonic-3 thành công (sample_rate={self.sample_rate}Hz)."
                )

                # Chạy warmup
                await self.warmup()
            except Exception as e:
                # Có model nhưng không tải/khởi tạo được -> KHÔNG âm thầm về MOCK (fail loud)
                logger.error(f"❌ Lỗi khi tải pipeline Supertonic: {e}. Engine -> NOT_READY (trả 503).")
                self.tts = None
                self.session = None
                self.mock_mode = False
                self.not_ready = True

    async def warmup(self):
        """Chạy warmup mồi để ORT cấp phát bộ nhớ ổn định."""
        if self.mock_mode:
            logger.info("🔥 Bỏ qua warmup thực tế vì đang chạy chế độ MOCK.")
            return
        logger.info("🔥 Đang thực hiện warmup model thực tế...")
        try:
            # Mồi cấp phát bộ nhớ cho ORT qua infer
            await self.infer("xin chào", "default", 1.0, 1.0)
            logger.info("✅ Đã warmup thành công.")
        except Exception as e:
            logger.warning(f"⚠️ Warmup gặp lỗi nhẹ ( signature khác biệt hoặc lỗi inference ): {e}")

    async def infer(
        self, text: str, voice_id: str, speed: float, pitch: float, total_step: int = None
    ) -> bytes:
        """Thực hiện inference tuần tự thông qua Semaphore, chạy trên thread pool.

        total_step=None -> dùng TTS_TOTAL_STEP (tải file chất lượng cao);
        truyền số nhỏ hơn (vd STREAM_TOTAL_STEP) cho luồng stream realtime.
        """
        # NOT_READY: có model nhưng signature chưa cấu hình -> fail loud, không serve mock
        if self.not_ready:
            raise NotImplementedError(
                "Engine NOT_READY: tìm thấy model nhưng _real_infer_sync chưa cấu hình "
                "signature thực tế của Supertonic."
            )
        async with self.semaphore:
            if self.mock_mode:
                # Giả lập thời gian chạy CPU-bound bằng anyio.to_thread
                return await anyio.to_thread.run_sync(
                    self._mock_infer_sync, text, speed
                )
            else:
                return await anyio.to_thread.run_sync(
                    self._real_infer_sync, text, voice_id, speed, pitch, total_step
                )

    def voice_available(self, voice_id: str) -> bool:
        """True nếu voice dùng được. MOCK chấp nhận mọi voice; ONNX kiểm tra file tồn tại."""
        if self.mock_mode or self.tts is None:
            return True
        voice = DEFAULT_VOICE if voice_id == "default" else voice_id
        return self.tts.has_voice(voice)

    def _mock_infer_sync(self, text: str, speed: float) -> bytes:
        """Giả lập inference tính toán sinh ra sóng hình sin PCM 16-bit mono."""
        # Giả lập latency CPU-bound: ~50ms mỗi 10 ký tự, tối thiểu 100ms
        char_count = len(text)
        duration_factor = 1.0 / speed
        gen_time = max(0.1, (char_count * 0.005) * duration_factor)
        time.sleep(gen_time)  # Sleep thực sự để giả lập tính toán CPU-bound

        # Giả lập âm thanh: 22050Hz, thời lượng tỷ lệ thuận với số từ
        words_count = len(text.split())
        audio_duration = max(0.5, words_count * 0.4) * duration_factor
        
        t = np.linspace(0, audio_duration, int(self.sample_rate * audio_duration), False)
        # Tạo sóng sine tần số 440Hz (nốt La)
        tone = np.sin(2 * np.pi * 440 * t)
        
        # Chuyển đổi sang PCM 16-bit
        pcm_data = (tone * 32767).astype(np.int16).tobytes()
        return pcm_data

    def _real_infer_sync(
        self, text: str, voice_id: str, speed: float, pitch: float, total_step: int = None
    ) -> bytes:
        """Tổng hợp giọng thật qua pipeline Supertonic-3, trả PCM 16-bit mono bytes.

        Lưu ý: Supertonic không hỗ trợ điều chỉnh pitch -> tham số pitch bị bỏ qua.
        """
        # voice_id="default" -> dùng voice mặc định trong config
        voice = DEFAULT_VOICE if voice_id == "default" else voice_id
        # speed thực tế = speed tương đối từ request * hệ số nền (bù duration dài của tiếng Việt)
        effective_speed = speed * SPEED_BASE
        steps = total_step if total_step is not None else TTS_TOTAL_STEP
        wav = self.tts.synthesize(
            text=text,
            lang=DEFAULT_LANG,
            voice_id=voice,
            speed=effective_speed,
            total_step=steps,
        )
        # waveform float32 [-1, 1] -> PCM 16-bit mono
        pcm16 = (np.clip(wav, -1.0, 1.0) * 32767.0).astype(np.int16)
        return pcm16.tobytes()
