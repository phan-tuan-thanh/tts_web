# Thiết Kế Hệ Thống TTS Supertonic — MVP gọn, có lối nâng lên Production

Tài liệu này thiết kế hệ thống Text-to-Speech (TTS) dùng **Supertonic** ([GitHub](https://github.com/supertone-inc/supertonic)) cho giai đoạn **MVP / nội bộ nhỏ**: chạy trên **1 CPU server**, backend **Python**.

Triết lý: **bắt đầu đơn giản nhất có thể mà vẫn đúng kỹ thuật**, không dựng sẵn hạ tầng quy mô lớn. Mỗi phần đều ghi rõ *“khi nào thì nâng cấp”* để có lối lên Production khi traffic thực sự tăng — xem [Mục 9](#9-lối-nâng-cấp-lên-production-scale-up-path).

> ⚠️ **Cần kiểm chứng từ repo Supertonic trước khi code:**
> - Thông số mô hình (số tham số, dung lượng `.onnx`) — lấy số thật, đừng áng chừng.
> - **Số lượng file model:** nhiều TTS dạng pipeline gồm *nhiều* file `.onnx` (vd text encoder / acoustic / vocoder) + tokenizer + voice embedding, **không phải 1 file duy nhất**. Tài liệu này giả định `supertonic_model.onnx` cho gọn — kiểm tra cấu trúc thật để chỉnh `engine.py` và phần COPY trong Dockerfile.
> - **Sample rate** (vd 22050/24000 Hz) — phải khớp giữa output model và tham số `lameenc`/`pydub`, nếu sai sẽ méo giọng/sai tốc độ.

---

## 1. Tổng Quan

Supertonic là mô hình TTS nhẹ chạy trên **ONNX Runtime (ORT)**, khởi động nhanh, tiêu thụ ít bộ nhớ, RTF < 1.0 ngay trên CPU thường.

**Đặc tính cần nhớ ở Production:** TTS là tác vụ **nặng tính toán (CPU-bound)**. Sai lầm nguy hiểm nhất là **chạy inference đồng bộ ngay trên luồng xử lý HTTP** — chỉ vài request đồng thời là event loop bị nghẽn, latency tăng vọt. Toàn bộ thiết kế dưới đây xoay quanh việc **tách inference ra khỏi luồng web** và **kiểm soát số inference chạy song song** cho khớp với số nhân CPU.

---

## 2. Kiến Trúc MVP (1 Process, 1 Máy)

Với MVP, **không cần** message broker ngoài, worker pool tách rời, S3 hay CDN. Tất cả gói gọn trong **một tiến trình Python** với một hàng đợi nội bộ và một storage trên đĩa.

```mermaid
graph TD
    Client[Client / Web Browser] -->|1. POST /tts| API[FastAPI App]
    API -->|2. Hash & check cache| Cache[Cache Index<br/>SQLite hoặc dict + đĩa]
    Cache -->|Hit: trả URL/stream| Client

    subgraph "Cache Miss (trong cùng 1 process)"
        API -->|3. Chuẩn hóa + cắt chunk| Text[Text Pipeline]
        Text -->|4. Đưa vào hàng đợi nội bộ| Q[asyncio.Queue<br/>+ Semaphore giới hạn đồng thời]
        Q -->|5. Inference tuần tự| Engine[Supertonic ONNX<br/>Singleton, đã warmup]
        Engine -->|6. Ghi file .wav/.mp3| Disk[(Đĩa local: /data/audio)]
    end

    API -->|7. Stream từng chunk / trả file| Client
```

**Các thành phần:**

1. **FastAPI app (1 process):** nhận request, validate, chuẩn hóa text, kiểm tra cache, điều phối inference, trả kết quả. **Không bao giờ** gọi `session.run()` trực tiếp trong handler async — luôn đẩy qua thread pool (xem Mục 3).
2. **Hàng đợi nội bộ + Semaphore:** `asyncio.Semaphore` (hoặc `asyncio.Queue` + vài worker task) để **giới hạn số inference chạy đồng thời**. Đây là “message queue” của MVP — đủ dùng cho 1 máy, không cần Redis/RabbitMQ.
3. **Supertonic Engine (Singleton):** load 1 lần lúc khởi động, giữ trong RAM suốt vòng đời tiến trình.
4. **Storage:** thư mục trên đĩa (vd `/data/audio`). FastAPI serve file tĩnh, hoặc đặt nginx phía trước. Chưa cần S3/CDN.
5. **Cache index:** SQLite hoặc `dict` in-memory ánh xạ `hash → đường dẫn file`. Lên một bậc thì thay bằng Redis.

---

## 3. Tối Ưu ONNX Runtime trên CPU

### A. Singleton + Warmup (bắt buộc)

- Load mô hình **một lần duy nhất** lúc khởi động, **không** khởi tạo lại theo từng request.
- Chạy 1 lần inference “mồi” (warmup) với câu ngắn ngay sau khi load để ORT cấp phát buffer & ổn định, tránh request thật đầu tiên bị chậm.

### B. Khóa luồng CPU — và phối hợp với mức đồng thời

Mặc định ORT chiếm hết các nhân CPU. Khi nhiều inference chạy cùng lúc, chúng **tranh nhau cùng số nhân đó** (thread contention) khiến *tất cả* đều chậm. Quy tắc:

> **Tổng luồng tính toán ≈ số nhân vật lý.**
> `số_inference_đồng_thời × intra_op_num_threads ≈ số_nhân_vật_lý`

Với MVP nội bộ nhỏ, **ưu tiên latency thấp cho từng request** → cấu hình đơn giản và đúng nhất:

- **Cho 1 request dùng toàn bộ nhân, chạy inference tuần tự** (`Semaphore(1)`):
  - `intra_op_num_threads = số_nhân_vật_lý` (vd máy 4 nhân → đặt 4)
  - Mỗi câu/chunk được sinh nhanh nhất; không có contention vì chỉ 1 inference chạy tại một thời điểm.
- Khi cần throughput hơn latency, đổi sang vd `Semaphore(2)` + `intra_op_num_threads = số_nhân / 2`.

```python
import os
import onnxruntime as ort

# ⚠️ KHÔNG dùng trực tiếp os.cpu_count() khi chạy trong Docker:
# os.cpu_count() trả về số nhân của HOST, bỏ qua giới hạn --cpus của container
# (CFS quota không được os.cpu_count()/sched_getaffinity phản ánh).
# → Ưu tiên đọc từ env INTRA_OP_THREADS (đặt khớp --cpus ở Mục 8), fallback mới dùng os.cpu_count().
INTRA_OP_THREADS = int(os.environ.get("INTRA_OP_THREADS", os.cpu_count() or 4))

opts = ort.SessionOptions()
opts.intra_op_num_threads = INTRA_OP_THREADS   # 1 inference tuần tự dùng hết nhân được cấp
opts.inter_op_num_threads = 1
opts.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL

session = ort.InferenceSession(
    "supertonic_model.onnx",
    sess_options=opts,
    providers=["CPUExecutionProvider"],
)
```

> 🐳 **Lưu ý Docker (quan trọng):** đây là lỗi dễ gặp khi deploy. Trên host 32 nhân nhưng container giới hạn 4 nhân, `os.cpu_count()` vẫn trả 32 → ORT tạo 32 threads tranh chấp trên 4 nhân thật, contention nặng, latency tăng vọt. Vì vậy **luôn đặt `INTRA_OP_THREADS` qua env khớp với `--cpus`** (xem Mục 8).

> ⚠️ **Chỉ chạy 1 uvicorn worker cho MVP.** Nếu chạy `uvicorn --workers N`, **mỗi worker là 1 process riêng**: load model N lần (×N RAM) và mỗi process có `Semaphore` riêng → tổng inference đồng thời = N, **phá vỡ ngân sách** `đồng_thời × intra_op ≈ số nhân` và gây contention. Trên 1 CPU: giữ **workers=1**, mở rộng nội bộ bằng thread pool + `Semaphore` (không phải bằng nhiều uvicorn worker). Khi cần nhiều process/máy → đó là lúc lên kiến trúc worker tách rời ở [Mục 9](#9-lối-nâng-cấp-lên-production-scale-up-path).

### C. Không chặn event loop

Vì handler FastAPI là async còn `session.run()` là blocking + CPU-bound, **luôn chạy inference trong thread pool**. ONNX Runtime giải phóng GIL khi tính toán nên thread thực sự song song được:

```python
import anyio

async def infer(inputs):
    # đẩy việc CPU-bound ra thread, giữ event loop rảnh để nhận request khác
    return await anyio.to_thread.run_sync(lambda: session.run(None, inputs))
```

`Semaphore` ở Mục 3.B bọc quanh lời gọi này để giữ tổng số inference đồng thời đúng mức.

> **Khi nào nâng cấp GPU / Dynamic Batching?** Chỉ khi 1 CPU không kham nổi traffic. Lúc đó chuyển sang `CUDAExecutionProvider`/`TensorRTExecutionProvider` và gom request thành batch — xem [Mục 9](#9-lối-nâng-cấp-lên-production-scale-up-path). Với MVP đây là YAGNI.

---

## 4. Xử Lý Văn Bản Dài (Chunking & Streaming)

Mô hình TTS thường giảm chất lượng / tăng thời gian phi tuyến khi đầu vào quá dài. Cần chuẩn hóa + cắt thành chunk hợp lý trước khi inference.

### A. Cắt câu tiếng Việt — dùng thư viện, đừng tự viết regex mong manh

> ❌ **Tránh dùng regex lookbehind cho từ viết tắt như bản nháp cũ.** Python `re` **không hỗ trợ lookbehind độ dài thay đổi**; biểu thức kiểu `(?<!TP|ThS|PGS|v\.v)` (các nhánh khác độ dài) sẽ ném `re.error`. Đây là lỗi chắc chắn crash.

**Cách 1 — Khuyên dùng: `underthesea`** (tách câu tiếng Việt bằng ML nhẹ, đã xử lý sẵn nhiều từ viết tắt):

```python
from underthesea import sent_tokenize
sentences = sent_tokenize(text)
```

> Lưu ý: `nltk`/`spacy` mặc định **không** tách câu tiếng Việt tốt — đừng dùng cho bước này. (Bản nháp cũ mâu thuẫn ở chỗ này: mục chunking ghi `underthesea`, checklist lại ghi `nltk/spacy`.)

**Cách 2 — Không muốn thêm dependency: bảo vệ dấu chấm viết tắt rồi mới tách** (an toàn, không dùng lookbehind biến thiên):

```python
import re

# \b (word boundary) + IGNORECASE: bảo vệ cả "TP." lẫn "tp." (thường),
# capture group \1 giữ nguyên hoa/thường gốc.
ABBREV_PATTERN = re.compile(
    r"\b(TP|Q|H|P|ThS|TS|GS|PGS|đ/c|v\.v|tr|đ)\.", re.IGNORECASE
)

def split_sentences(text: str) -> list[str]:
    # 1) Thay tạm dấu '.' trong từ viết tắt bằng placeholder (không phá case)
    protected = ABBREV_PATTERN.sub(r"\1<DOT>", text)
    # 2) Tách ở . ? ! và xuống dòng
    parts = re.split(r"(?<=[\.\?\!])\s+|\n+", protected)
    # 3) Khôi phục placeholder
    return [p.replace("<DOT>", ".").strip() for p in parts if p.strip()]
```

> Phiên bản đầu dùng `str.replace(ab + ".")` **phân biệt hoa/thường** nên "tp. hcm" viết thường không được bảo vệ và bị cắt nhầm — bản trên đã sửa bằng `re.IGNORECASE`. Nếu cần lookbehind biến thiên, dùng module `regex` (bên thứ ba) thay cho `re`.

### B. Ngắt hơi cho câu quá dài

Nếu một câu vẫn dài hơn ~**150 ký tự**, cắt tiếp tại (theo thứ tự ưu tiên): `;` → `:` → `,` → trong/ngoài ngoặc. Nếu vẫn không có điểm ngắt, cắt tại các liên từ tần suất cao: `và`, `hoặc`, `nhưng`, `mà`, `nên`, `vì`, `tuy nhiên`, `đồng thời`. Mục tiêu: mỗi chunk gọn để mô hình ổn định và người nghe không bị “ngợp”.

### C. Inference & ghép/stream — **tuần tự**, không song song

> 🔁 **Sửa mâu thuẫn của bản cũ:** bản cũ vừa nói “chạy chunk song song nhiều worker rồi ghép”, vừa nói “stream chunk 1 trước”. Hai chiến lược này **xung đột**, và trên **1 CPU** thì xử lý song song **không nhanh hơn** (CPU đã bão hòa) mà còn phá thứ tự phát. Với MVP, đúng nhất là **xử lý chunk tuần tự**.

Hai đường ra (chọn theo nhu cầu UX):

- **Đường tải file (download):** sinh tuần tự tất cả chunk → ghép thành 1 file. Thêm **fade-in/out ~5–10ms** ở điểm nối để tránh tiếng “click” số.
  > 💡 **Tối ưu — bỏ hẳn ffmpeg/pydub:** thay vì `pydub` (vốn spawn ffmpeg), có thể **nối PCM bằng `numpy`** (concatenate + áp fade ở mép bằng phép nhân mảng) rồi **encode một lần bằng `lameenc`**. Cách này dùng lại đúng encoder của đường streaming, **không subprocess**, và cho phép **gỡ `ffmpeg` + `pydub` khỏi image** (nhẹ hơn, ít dependency hơn). Nếu chọn cách này, sửa lại dòng cài `ffmpeg` ở Dockerfile (Mục 8) và bỏ `pydub` khỏi `requirements.txt`.
- **Đường streaming (TTFB thấp):** sinh chunk 1 → stream ngay → trong lúc client phát chunk 1 thì sinh chunk 2… Dùng `StreamingResponse`.

  > 🎵 **Chọn định dạng cho đúng client:**
  > - `audio/L16` (raw PCM) **KHÔNG** phát được bằng thẻ `<audio>` mặc định của trình duyệt — phải tự decode bằng Web Audio API. Chỉ dùng nếu client là code JS tùy biến.
  > - Để browser phát ngay, dùng **MP3 (`audio/mpeg`)** hoặc **Ogg/Opus** vì frame tự chứa header, stream được.
  >
  > ⚡ **Hiệu năng — đừng spawn ffmpeg mỗi chunk:** lưu ý `pydub.export(format="mp3")` **gọi subprocess ffmpeg bên dưới**; gọi cho từng chunk nhỏ sẽ tốn CPU vì fork/exec liên tục, **và** mỗi lần export MP3 độc lập còn chèn encoder delay/padding + frame header → nối lại dễ sinh khoảng lặng/“click” ở điểm nối. Cách đúng: dùng **một encoder `lameenc` bền vững (persistent), encode PCM→MP3 trong RAM** xuyên suốt các chunk:

```python
import lameenc
from fastapi.responses import StreamingResponse

async def stream_tts(text: str):
    async def gen():
        enc = lameenc.Encoder()              # MỘT encoder cho cả stream, tránh gap/header lặp
        enc.set_in_sample_rate(22050); enc.set_channels(1)
        enc.set_bit_rate(128); enc.set_quality(2)
        for chunk in split_sentences(text):  # tuần tự
            pcm = await infer_to_pcm(chunk)  # bytes PCM 16-bit
            yield enc.encode(pcm)            # MP3 frames trong RAM, không subprocess
        yield enc.flush()
    return StreamingResponse(gen(), media_type="audio/mpeg")
```

  > Với MVP, nếu chưa cần streaming gapless, đơn giản nhất là **đường download trả 1 file MP3 hoàn chỉnh** — tránh hẳn rắc rối nối mảnh.
  >
  > 🔗 **Stream nhưng vẫn nên ghi cache:** trong lúc `yield` từng mảnh MP3 về client, hãy **tee song song bytes ra file trên đĩa** (Mục 5) để request giống hệt lần sau là cache hit, khỏi sinh lại. Nếu không, đường streaming sẽ luôn miss cache.

---

## 5. Caching (giữ — rất đáng giá kể cả ở MVP)

TTS rất hợp cache vì văn bản hay lặp lại.

**Cache key** — chỉ **một** lần SHA-256 là đủ định danh duy nhất (không cần hash lồng hash):
```
key = SHA256(normalized_text + voice_id + speed + pitch + output_format)
```
- **Normalized text:** lower-case, bỏ khoảng trắng thừa, **chuẩn hóa Unicode về NFC** trước khi hash. Quan trọng: iOS/Safari hay gửi text dạng **NFD (decomposed)** còn Windows/Android gửi **NFC (pre-composed)** — cùng một câu nhìn giống nhau nhưng khác byte → nếu không chuẩn hóa sẽ tính ra 2 key khác nhau và **giảm cache hit**.
- **MVP store:** SQLite (hoặc `dict` + file JSON) ánh xạ `hash → đường dẫn file`; file âm thanh nằm trên đĩa.
- **Dọn rác:** một cron nhỏ xóa file quá hạn (vd > 7 ngày) và không được hit gần đây.

> **Khi nào nâng cấp?** Khi chạy nhiều process/máy → chuyển index sang **Redis** (TTL ~30 ngày) và file sang **object storage + CDN** để cache dùng chung.

---

## 6. Giám Sát ở mức MVP

Chưa cần Prometheus + Grafana. Dùng **log có cấu trúc** (JSON) ghi mỗi request:

- `rtf` = thời gian sinh / thời lượng audio
- `gen_ms`, `text_len`, `n_chunks`
- `cache_hit` (true/false)
- `error` (nếu có)

Vài counter in-memory (tổng request, tỉ lệ cache hit) phơi qua endpoint `/healthz` & `/stats` là đủ để theo dõi. Khi lên nhiều máy mới gắn Prometheus exporter.

**Ngưỡng tham khảo (tự đo trên máy thật để chốt SLA, đừng coi là cam kết cứng):**

| Metric | Ý nghĩa | Tham chiếu |
|---|---|---|
| RTF | thời gian sinh / thời lượng | < 1.0 (đo thực tế trên CPU của bạn) |
| TTFB (có streaming) | tới byte âm thanh đầu tiên | càng thấp càng tốt; phụ thuộc tốc độ sinh chunk 1 |
| Cache hit rate | % phục vụ từ cache | tùy đặc thù dữ liệu — đo rồi mới đặt mục tiêu |
| Error rate | lỗi sinh/ghép | < 1% |

---

## 7. Check-list Triển Khai MVP

1. [ ] **Đóng gói model:** đưa file `.onnx` vào Docker image (qua Git LFS hoặc tải lúc build) để khởi động không phụ thuộc mạng.
2. [ ] **ONNX:** Singleton + warmup; đặt `intra_op_num_threads = INTRA_OP_THREADS` (env, khớp `--cpus`), `inter_op_num_threads = 1`, `ORT_SEQUENTIAL`. Chạy **1 uvicorn worker**.
3. [ ] **Không chặn event loop:** mọi `session.run()` chạy qua thread pool, bọc bởi `Semaphore`.
4. [ ] **Text pipeline:** chuẩn hóa Unicode/khoảng trắng + cắt câu bằng `underthesea` (hoặc cách placeholder ở Mục 4.A). **Không dùng** regex lookbehind biến thiên.
5. [ ] **Storage:** thư mục đĩa + serve tĩnh; cron dọn file > 7 ngày.
6. [ ] **Cache:** SHA-256 + SQLite/dict; kiểm tra trước khi inference.
7. [ ] **Streaming endpoint (tùy chọn):** stream **MP3** (`lameenc` persistent) tuần tự để giảm TTFB; nhớ tee bytes ra cache.
8. [ ] **Rate limit cơ bản:** giới hạn ký tự/request (vd ≤ 5000) và request/phút theo IP/API key để bảo vệ CPU.

---

## 8. Triển Khai bằng Docker

Thiết kế MVP gói trong **1 tiến trình** nên chỉ cần **1 container duy nhất** (chưa cần queue/DB ngoài). Vài điểm đặc thù cho TTS cần lưu ý:

| Vấn đề | Cách xử lý trong Docker |
|---|---|
| **File model (~100MB)** | Copy thẳng vào image lúc build → khởi động không phụ thuộc mạng. Với Docker thường **đơn giản hơn Git LFS** (chỉ cần file nằm trong build context, hoặc tải 1 lần ở stage build). |
| **Khóa thread CPU** | `intra_op_num_threads` phải khớp số nhân **được cấp cho container** (`--cpus`), không phải số nhân máy host. Truyền qua biến môi trường `INTRA_OP_THREADS`. |
| **Audio + cache trên đĩa** | Mount **volume** cho `/data/audio` để file không mất khi restart/redeploy container. |
| **Warmup** | Chạy trong app lúc `startup` (không phải trong Dockerfile) vì cần model đã load vào RAM. |
| **Health check** | `HEALTHCHECK` trỏ tới endpoint `/healthz`. |
| **Kích thước image** | Dùng `python:*-slim`; chỉ cài `ffmpeg` ở runtime **nếu** dùng `pydub` cho đường download. Nếu nối PCM bằng `numpy` + encode `lameenc` (Mục 4.C) thì **bỏ được `ffmpeg`** → image nhẹ hơn. |

### A. Dockerfile (phác thảo)

```dockerfile
FROM python:3.12-slim AS runtime
ENV INTRA_OP_THREADS=4 \
    AUDIO_DIR=/data/audio \
    PYTHONUNBUFFERED=1
WORKDIR /app

# ffmpeg cho pydub (ghép chunk + fade chống click); curl cho healthcheck
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY model/supertonic_model.onnx /app/model/   # model nằm sẵn trong image
COPY app/ /app/app/

EXPOSE 8000
# --start-period: chừa thời gian cho load model + warmup, tránh bị đánh "unhealthy" lúc khởi động
HEALTHCHECK --interval=30s --timeout=5s --retries=3 --start-period=40s \
    CMD curl -f http://localhost:8000/healthz || exit 1
# 1 worker: model chỉ load 1 lần, đúng ngân sách thread (xem Mục 3.B)
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
```

> **App phải đọc** `INTRA_OP_THREADS` và `AUDIO_DIR` từ env (xem Mục 3.B) để cấu hình khớp với `--cpus` và volume.

### B. docker-compose.yml (MVP — 1 service + volume)

```yaml
services:
  tts:
    build: .
    ports:
      - "8000:8000"
    environment:
      INTRA_OP_THREADS: "4"      # = cpus ở dưới
      AUDIO_DIR: /data/audio
    volumes:
      - tts_audio:/data/audio    # giữ file âm thanh & cache qua các lần restart
    deploy:
      resources:
        limits:
          cpus: "4"              # khớp INTRA_OP_THREADS
    restart: unless-stopped

volumes:
  tts_audio:
```

```bash
docker compose up -d --build      # build + chạy nền
docker compose logs -f tts        # xem log (RTF, cache hit...)
```

### C. .dockerignore (giữ build context gọn)

```
.git
.venv
__pycache__/
*.pyc
data/            # KHÔNG copy audio sinh ra vào image
docs/
*.md
```

> **Khi scale lên (Mục 9):** cùng `docker-compose.yml` này tách thành nhiều service — `api`, `worker` (scale ngang bằng `--scale worker=N`), `redis` — hoặc chuyển sang Kubernetes. Image worker dùng lại Dockerfile trên, chỉ đổi `CMD` thành lệnh chạy Celery/RQ worker.

---

## 9. Lối Nâng Cấp Lên Production (Scale-up Path)

Khi nào vượt MVP? Tín hiệu: 1 CPU không kịp xử lý hàng đợi nội bộ (queue wait tăng), cần nhiều máy, cần HA. Khi đó nâng **từng phần**, không cần đập đi làm lại:

| Thành phần | MVP (hiện tại) | Production khi cần scale |
|---|---|---|
| Hàng đợi | `asyncio.Queue` + `Semaphore` in-process | **Redis + Celery/RQ** (hoặc BullMQ nếu Node), worker tách process |
| Worker | Thread pool trong API | **Worker pool stateless** đóng Docker, scale ngang |
| Storage | Đĩa local | **S3/MinIO + CDN** (Cloudflare/CloudFront) |
| Cache index | SQLite/dict | **Redis** (TTL 30 ngày), dùng chung nhiều node |
| Trạng thái task | Trong RAM | **Redis/PostgreSQL** lưu status job |
| Inference | CPU, tuần tự | **GPU (T4/A10G)** + **Dynamic Batching** (gom request trong cửa sổ ~10ms) |
| Auto-scale | — | Scale theo **độ dài hàng đợi** (vd > 20 tasks → thêm worker), không chỉ theo CPU |
| Giám sát | Log + /stats | **Prometheus + Grafana**, alert theo SLA |
| Độ bền | 1 máy | **Fallback** sang cloud TTS (Google/Azure) khi cụm quá tải |

**Nguyên tắc chuyển tiếp:** giữ ranh giới module rõ ràng ngay từ MVP — tầng `text pipeline`, `cache`, `inference`, `storage` tách hàm/độc lập — để khi scale chỉ cần thay phần *triển khai* (vd `InProcessQueue` → `CeleryQueue`, `DiskStorage` → `S3Storage`) mà không sửa logic nghiệp vụ.

---

## Tóm tắt thay đổi so với bản nháp trước

- **Cắt over-engineering cho MVP:** bỏ RabbitMQ/Celery, worker pool tách rời, S3/CDN, PostgreSQL, auto-scaling, Prometheus/Grafana, fallback cloud — chuyển hết thành “lối nâng cấp” ở Mục 9.
- **Thêm hướng dẫn Docker (Mục 8):** đóng gói 1 container + volume cho MVP, với lưu ý riêng cho TTS (khớp thread–CPU, volume audio, model trong image).
- **Sửa lỗi chắc chắn crash:** regex lookbehind biến thiên trong `re` → thay bằng `underthesea` hoặc kỹ thuật placeholder.
- **Thống nhất thư viện NLP:** chỉ dùng `underthesea` cho tiếng Việt; bỏ `nltk/spacy` mâu thuẫn trong checklist cũ.
- **Sửa mâu thuẫn kiến trúc:** chunk **xử lý tuần tự** (không song song trên 1 CPU) để hợp với streaming và không phá thứ tự phát.
- **Làm rõ quan hệ threading–đồng thời:** `đồng_thời × intra_op ≈ số nhân`; thêm yêu cầu **không chặn event loop**.
- **Trung thực số liệu:** đánh dấu thông số mô hình và các ngưỡng SLA là *cần đo/kiểm chứng*, không khẳng định cứng.

### Cập nhật theo review kỹ thuật (vòng 2)

- **Thread trong Docker (Mục 3.B):** code mẫu nay đọc `INTRA_OP_THREADS` từ env (fallback `os.cpu_count()`), vì `os.cpu_count()` trả số nhân *host* chứ không theo `--cpus` → tránh thread contention nặng.
- **Streaming playability (Mục 4.C):** bỏ `audio/L16` (browser không phát trực tiếp); dùng **MP3 qua một encoder `lameenc` persistent trong RAM** — không spawn ffmpeg mỗi chunk, không gap/click ở điểm nối.
- **Regex viết tắt (Mục 4.A):** thay `str.replace` (phân biệt hoa/thường) bằng `re.sub` + `IGNORECASE` để bảo vệ cả "tp." viết thường.
- **Cache key (Mục 5):** sửa diễn đạt "SHA256 lồng SHA256" → chỉ một lần SHA-256; nói rõ lý do NFC (iOS NFD vs Windows/Android NFC) tăng cache hit.

---

## Phụ lục A — Scaffold mã nguồn `app/` và thứ tự triển khai

Phần này cụ thể hóa kiến trúc Mục 2 thành cấu trúc thư mục và **thứ tự build** để code tăng dần, mỗi bước chạy/test được trước khi sang bước sau.

### A.1. Cấu trúc thư mục

```
tts_web/
├── app/
│   ├── __init__.py
│   ├── main.py            # FastAPI app: routes, startup (load+warmup), DI
│   ├── config.py          # đọc env: INTRA_OP_THREADS, AUDIO_DIR, MAX_CHARS...
│   ├── schemas.py         # Pydantic request/response (TTSRequest, ...)
│   ├── engine.py          # Supertonic ONNX: singleton, warmup, infer() qua thread pool + Semaphore
│   ├── text_pipeline.py   # normalize() + split_sentences() + sub-clause chunking
│   ├── cache.py           # hash key (SHA-256) + store (SQLite/dict → đường dẫn file)
│   ├── audio.py           # ghép chunk (pydub) + fade chống click; helper PCM cho streaming
│   └── storage.py         # ghi/đọc file trong AUDIO_DIR, dọn file quá hạn
├── model/
│   └── supertonic_model.onnx
├── tests/
│   ├── test_text_pipeline.py   # ca quan trọng: viết tắt (TP., v.v.), câu dài
│   └── test_cache.py           # cùng input → cùng hash; chuẩn hóa text
├── requirements.txt
├── Dockerfile
├── docker-compose.yml
└── .dockerignore
```

> Mỗi module ánh xạ 1–1 với một thành phần ở Mục 2, và có ranh giới rõ để khi scale (Mục 9) chỉ thay *triển khai* (vd `cache.py`: SQLite → Redis; `storage.py`: đĩa → S3) mà không đụng route/logic.

### A.2. Thứ tự build (mỗi bước test được ngay)

1. **`config.py` + `schemas.py`** — khung cấu hình & hợp đồng dữ liệu. Chốt input/output trước (text, voice_id, speed, pitch, format).
2. **`text_pipeline.py`** — thuần Python, **không phụ thuộc model** → viết test trước (TDD) cho từ viết tắt và câu dài (Mục 4.A/4.B). Đây là phần dễ sai nhất, làm sớm.
3. **`engine.py`** — load Singleton + warmup + `infer()` chạy qua thread pool, bọc `Semaphore` (Mục 3). Kiểm thử bằng 1 câu ngắn → ra audio.
4. **`cache.py` + `storage.py`** — hash key + lưu/đọc file trên đĩa; cache lookup trước khi gọi engine.
5. **`audio.py`** — ghép nhiều chunk + fade (đường download); helper PCM (đường streaming).
6. **`main.py`** — ráp tất cả: `startup` load+warmup; route `POST /tts` (download), `POST /tts/stream` (streaming), `GET /healthz`, `GET /stats`; rate limit cơ bản.
7. **`requirements.txt`** — chốt dependency: `fastapi`, `uvicorn`, `onnxruntime`, `underthesea`, `pydub`, `lameenc` (encode MP3 in-RAM cho streaming, không spawn ffmpeg), `anyio` (và `numpy`).
8. **Docker hóa** — `Dockerfile` + `docker-compose.yml` + `.dockerignore` (Mục 8), chạy `docker compose up --build` để xác nhận end-to-end.

> Nguyên tắc: hoàn tất + test bước trước mới sang bước sau; `text_pipeline` và `cache` nên có unit test vì là nơi lỗi âm thầm (cắt câu sai, cache key lệch) khó phát hiện ở runtime.
