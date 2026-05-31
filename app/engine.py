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

    # Hằng số ở mức code: bật True KHI và CHỈ KHI _real_infer_sync đã được
    # hiện thực đúng signature thực tế của Supertonic. Dùng để chặn việc deploy
    # nhầm model thật trong khi code inference chưa sẵn sàng.
    REAL_INFER_READY = False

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
        self.semaphore = asyncio.Semaphore(1)  # Giới hạn 1 inference tuần tự trên CPU
        self.sample_rate = 22050  # 22050Hz mono 16-bit PCM
        self._initialized = True

    async def initialize(self):
        """Khởi tạo session ONNX Runtime hoặc bật chế độ Mock nếu không tìm thấy mô hình."""
        async with self._lock:
            # Đã ở trạng thái cuối (ONNX đã tải hoặc NOT_READY) -> bỏ qua
            if self.session is not None or self.not_ready or not self.mock_mode:
                return

            # --- Trạng thái MOCK: không có file model -> mock CÓ CHỦ ĐÍCH ---
            if not os.path.exists(MODEL_PATH):
                logger.warning(
                    f"⚠️ Không tìm thấy file model ONNX tại '{MODEL_PATH}'. "
                    "Hệ thống sẽ chạy ở chế độ MOCK (giả lập âm thanh PCM)."
                )
                self.mock_mode = True
                self.not_ready = False
                return

            # --- Trạng thái NOT_READY: có model thật nhưng code chưa sẵn sàng -> fail loud ---
            if not self.REAL_INFER_READY:
                logger.error(
                    f"❌ Tìm thấy model tại '{MODEL_PATH}' nhưng _real_infer_sync chưa cấu hình "
                    "signature thực tế. Engine -> NOT_READY (mọi request trả 503). "
                    "KHÔNG tải ONNX session để tiết kiệm RAM."
                )
                self.mock_mode = False
                self.not_ready = True
                return

            # --- Trạng thái ONNX: tải model thật + warmup ---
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
                self.intra_op_threads = INTRA_OP_THREADS
                self.mock_mode = False
                self.not_ready = False
                logger.info("✅ Đã load mô hình ONNX thành công.")

                # Chạy warmup
                await self.warmup()
            except Exception as e:
                # Có model thật nhưng không tải được -> KHÔNG âm thầm về MOCK (fail loud)
                logger.error(f"❌ Lỗi khi tải mô hình ONNX: {e}. Engine -> NOT_READY (trả 503).")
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

    async def infer(self, text: str, voice_id: str, speed: float, pitch: float) -> bytes:
        """Thực hiện inference tuần tự thông qua Semaphore, chạy trên thread pool."""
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
        # TODO khi tích hợp model thật (và bật REAL_INFER_READY = True):
        #   1. Tokenize/convert text -> input_ids
        #   2. Chuẩn bị dict inputs: {"input_ids": ..., "speaker_id": ..., "speed": ..., "pitch": ...}
        #   3. outputs = self.session.run(None, inputs)
        #   4. Trích mảng numpy PCM 16-bit mono -> return .tobytes()
        # Không fallback về mock ở đây: nếu tới được đây mà chưa hiện thực thì là lỗi cấu hình.
        raise NotImplementedError(
            "Cần hiện thực _real_infer_sync theo signature thực tế của Supertonic "
            "trước khi bật REAL_INFER_READY = True."
        )
