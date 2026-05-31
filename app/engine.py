import os
import time
import logging
import asyncio
import numpy as np
import anyio
from app.config import MODEL_PATH, INTRA_OP_THREADS

# Setup log
logger = logging.getLogger("tts_engine")

class SupertonicEngine:
    _instance = None
    _lock = asyncio.Lock()

    def __new__(cls, *args, **kwargs):
        if not cls._instance:
            cls._instance = super(SupertonicEngine, cls).__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        if self._initialized:
            return
        self.session = None
        self.mock_mode = True
        self.semaphore = asyncio.Semaphore(1)  # Giới hạn 1 inference tuần tự trên CPU
        self.sample_rate = 22050  # 22050Hz mono 16-bit PCM
        self._initialized = True

    async def initialize(self):
        """Khởi tạo session ONNX Runtime hoặc bật chế độ Mock nếu không tìm thấy mô hình."""
        async with self._lock:
            if self.session is not None or not self.mock_mode:
                return

            if not os.path.exists(MODEL_PATH):
                logger.warning(
                    f"⚠️ Không tìm thấy file model ONNX tại '{MODEL_PATH}'. "
                    "Hệ thống sẽ chạy ở chế độ MOCK (giả lập âm thanh PCM)."
                )
                self.mock_mode = True
                return

            try:
                import onnxruntime as ort
                
                logger.info(f"🚀 Đang tải mô hình ONNX từ '{MODEL_PATH}'...")
                opts = ort.SessionOptions()
                opts.intra_op_num_threads = INTRA_OP_THREADS
                opts.inter_op_num_threads = 1
                opts.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
                opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL

                # Khởi tạo Inference Session
                self.session = ort.InferenceSession(
                    MODEL_PATH,
                    sess_options=opts,
                    providers=["CPUExecutionProvider"],
                )
                self.mock_mode = False
                logger.info("✅ Đã load mô hình ONNX thành công.")

                # Chạy warmup
                await self.warmup()
            except Exception as e:
                logger.error(f"❌ Lỗi khi tải mô hình ONNX: {e}. Chuyển sang chế độ MOCK.")
                self.mock_mode = True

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

    async def infer(self, text: str, voice_id: str, speed: float, pitch: float) -> bytes:
        """Thực hiện inference tuần tự thông qua Semaphore, chạy trên thread pool."""
        async with self.semaphore:
            if self.mock_mode:
                # Giả lập thời gian chạy CPU-bound bằng anyio.to_thread
                return await anyio.to_thread.run_sync(
                    self._mock_infer_sync, text, speed
                )
            else:
                return await anyio.to_thread.run_sync(
                    self._real_infer_sync, text, voice_id, speed, pitch
                )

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

    def _real_infer_sync(self, text: str, voice_id: str, speed: float, pitch: float) -> bytes:
        """Thực thi inference thực tế trên ONNX Runtime (cần cấu hình khớp signature của Supertonic)."""
        # Lưu ý: Cần chỉnh sửa đoạn này phù hợp với input/output signature thực tế của Supertonic.
        # Ở đây chúng ta log lỗi cảnh báo và fallback về mock_infer để tránh làm sập hệ thống khi startup
        logger.error(
            "⚠️ _real_infer_sync chưa được cấu hình signature thực tế của Supertonic! "
            "Tạm thời fallback về chế độ giả lập (mock)."
        )
        return self._mock_infer_sync(text, speed)
