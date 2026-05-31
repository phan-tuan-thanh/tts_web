# Round 1 — Review khởi tạo (Initial) — TTS Supertonic (MVP)

**Ngày review:** 2026-05-31
**Phạm vi:** Code khởi tạo do Gemini agent sinh (`app/`, `tests/`, `Dockerfile`, `docker-compose.yml`, `requirements.txt`)
**Người review:** Claude Code
**Trạng thái tổng quan:** Kiến trúc đúng hướng, nhưng **chưa chạy được** do 4 lỗi blocker. Cần sửa trước khi merge.

---

## Bảng tổng hợp

| # | Mức độ | Vị trí | Vấn đề | Trạng thái |
|---|--------|--------|--------|------------|
| 1 | 🔴 Blocker | `Dockerfile:24` | `COPY model/` nhưng thư mục không tồn tại → build fail | [ ] |
| 2 | 🔴 Blocker | `app/main.py:213` | Thiếu `import sqlite3` → `/healthz` luôn 503 | [ ] |
| 3 | 🔴 Blocker | `app/main.py:229` | Thiếu `import INTRA_OP_THREADS` → NameError | [ ] |
| 4 | 🔴 Blocker | `tests/test_text_pipeline.py:16` | Test fail: regex nuốt ranh giới câu sau `v.v.` | [ ] |
| 5 | 🟠 Major | `app/main.py:54-60` | CORS `*` + `allow_credentials=True` không hợp lệ | [ ] |
| 6 | 🟠 Major | `app/audio.py:59-62` | Thiếu `lameenc` → ghi PCM thô gắn nhãn `.mp3` (cache poisoning) | [ ] |
| 7 | 🟠 Major | `app/main.py:189-198` | Client ngắt stream giữa chừng → cache file MP3 dở dang | [ ] |
| 8 | 🟠 Major | `app/engine.py:71-127` | `_real_infer_sync` chưa hiện thực + warmup rỗng | [ ] |
| 9 | 🟠 Major | `tests/` | Thiếu `test_cache.py`, coverage < 80% theo thiết kế | [ ] |
| 10 | 🟡 Minor | `app/main.py:6,11` | Import thừa `BackgroundTasks`, `MAX_CHARS` | [ ] |
| 11 | 🟡 Minor | nhiều file | `logging.basicConfig` gọi lặp; thiếu `.gitignore` | [ ] |
| 12 | 🟡 Minor | `app/cache.py:15` | Stats hits/misses chỉ ở RAM, mất khi restart | [ ] |

---

## 🔴 Blocker

### Issue #1 — Docker build fail vì thiếu thư mục `model/`

**File:** `Dockerfile:24`
**Mô tả:** Dòng `COPY model/ /app/model/` tham chiếu thư mục `model/` không tồn tại trong repo (đã xác nhận `ls: model/: No such file or directory`). Docker build dừng ngay tại bước này.

**Giải pháp (chọn 1):**

**Cách A — Tạo placeholder để giữ thư mục (khuyến nghị cho MVP):**
```bash
mkdir -p model
touch model/.gitkeep
```
Và sửa `.dockerignore` để KHÔNG loại trừ `model/` (hiện không loại trừ, OK). Giữ nguyên dòng COPY.

**Cách B — Bỏ COPY, nạp model qua volume (linh hoạt hơn cho production):**
```dockerfile
# Bỏ dòng: COPY model/ /app/model/
RUN mkdir -p /app/model
```
Rồi mount trong `docker-compose.yml`:
```yaml
    volumes:
      - tts_audio_volume:/data/audio
      - ./model:/app/model:ro   # mount model từ host, read-only
```

> Khuyến nghị **Cách A** cho MVP (mock mode không cần model thật), kèm Cách B ghi chú cho production.

---

### Issue #2 — `/healthz` luôn trả 503 vì thiếu `import sqlite3`

**File:** `app/main.py:213`
**Mô tả:** Hàm `health_check` gọi `sqlite3.connect(cache.db_path)` nhưng `main.py` không import `sqlite3`. `NameError` bị `except Exception` nuốt → `db_ok=False` → endpoint luôn raise 503. Hậu quả: `HEALTHCHECK` trong Docker (`Dockerfile:31`) luôn fail, container bị đánh dấu unhealthy.

**Giải pháp:** Thêm import. Tốt nhất là tái sử dụng kết nối qua một method của `TTSCache` thay vì truy cập `db_path` trực tiếp từ main.

```python
# app/main.py — phần import đầu file
import sqlite3
from app.config import AUDIO_DIR, MAX_CHARS, INTRA_OP_THREADS   # bổ sung INTRA_OP_THREADS (xem #3)
```

**Cải tiến (khuyến nghị):** thêm health-check method trong `TTSCache` để đóng gói logic DB:
```python
# app/cache.py
def ping(self) -> bool:
    """Kiểm tra kết nối DB cho health check."""
    try:
        conn = sqlite3.connect(self.db_path)
        conn.execute("SELECT 1")
        conn.close()
        return True
    except Exception:
        return False
```
```python
# app/main.py — health_check()
db_ok = cache.ping()
```

---

### Issue #3 — `/healthz` NameError vì thiếu `import INTRA_OP_THREADS`

**File:** `app/main.py:229`
**Mô tả:** Dùng `INTRA_OP_THREADS` khi `engine.session is None` (mock mode) nhưng chỉ import `AUDIO_DIR, MAX_CHARS` ở dòng 11. Hiện lỗi bị che bởi Issue #2; sau khi sửa #2 sẽ lộ ra.

**Giải pháp:** Đã gộp vào import ở #2:
```python
from app.config import AUDIO_DIR, MAX_CHARS, INTRA_OP_THREADS
```

---

### Issue #4 — Unit test fail: regex nuốt ranh giới câu sau `v.v.`

**File:** `tests/test_text_pipeline.py:16`, logic tại `app/text_pipeline.py:5,19-28`
**Mô tả:** Test assert `len(sentences) == 3` nhưng thực tế trả về **2**. `ABBREV_PATTERN` bảo vệ dấu chấm của `v.v.`, nhưng trong câu test dấu chấm cuối `v.v.` lại **chính là ranh giới câu thật**, nên hai câu bị dính:
```
['Tôi sống ở TP. HCM.', 'Nơi đây rất nhộn nhịp, năng động, v.v. Bạn có thích nơi này không?']
```
Đây là bài toán nhập nhằng cố hữu: regex thuần không phân biệt được "v.v." giữa câu vs cuối câu.

**Giải pháp (chọn 1):**

**Cách A — Sửa test cho khớp hành vi thực tế của fallback regex** (chấp nhận giới hạn của regex, vì production dùng `underthesea`):
```python
def test_regex_split_sentences():
    # Fallback regex bảo vệ viết tắt nhưng KHÔNG tách được câu ngay sau "v.v."
    # (giới hạn đã biết; production dùng underthesea cho độ chính xác cao hơn).
    text = "Tôi sống ở TP. HCM. Nơi đây rất nhộn nhịp, năng động, v.v. Bạn có thích nơi này không?"
    sentences = regex_split_sentences(text)
    assert sentences[0] == "Tôi sống ở TP. HCM."
    assert "v.v." in sentences[1]            # viết tắt được giữ nguyên
    assert len(sentences) == 2               # giới hạn đã biết của fallback
```

**Cách B — Cải thiện regex: chỉ bảo vệ viết tắt khi KHÔNG theo sau bởi chữ hoa + đầu câu** (phức tạp, dễ sinh lỗi khác; **không khuyến nghị** cho MVP).

**Cách C — Bổ sung test dùng `underthesea`** (đường đi production), đánh dấu skip nếu chưa cài:
```python
def test_underthesea_split():
    pytest.importorskip("underthesea")
    from app.text_pipeline import get_sentences
    text = "Tôi sống ở TP. HCM. Nơi đây rất nhộn nhịp, v.v. Bạn có thích không?"
    assert len(get_sentences(text)) >= 2
```

> Khuyến nghị **Cách A + C**: chấp nhận giới hạn fallback một cách tường minh, đồng thời test đường production.

---

## 🟠 Major

### Issue #5 — CORS cấu hình không hợp lệ

**File:** `app/main.py:54-60`
**Mô tả:** `allow_origins=["*"]` đi cùng `allow_credentials=True` là tổ hợp bị spec CORS cấm; trình duyệt sẽ bỏ qua credentials. Ngoài ra mở `*` cho mọi method/header là quá rộng.

**Giải pháp:**
```python
import os
ALLOWED_ORIGINS = os.environ.get("ALLOWED_ORIGINS", "*").split(",")

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=False,          # MVP không dùng cookie/credential
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)
```

---

### Issue #6 — Cache poisoning khi thiếu `lameenc`

**File:** `app/audio.py:59-62`
**Mô tả:** Khi `import lameenc` lỗi, hàm trả về **PCM thô nhưng đặt phần mở rộng `.mp3`**. File hỏng này được lưu xuống đĩa và ghi vào cache index → các request sau cache hit trả về file MP3 không phát được.

**Giải pháp:** Fail rõ ràng thay vì fallback âm thầm.
```python
def encode_pcm_to_mp3(pcm_data: bytes, sample_rate: int = 22050) -> bytes:
    try:
        import lameenc
    except ImportError as e:
        raise RuntimeError(
            "Thiếu thư viện 'lameenc' — bắt buộc để mã hóa MP3. "
            "Cài đặt: pip install lameenc"
        ) from e

    encoder = lameenc.Encoder()
    encoder.set_in_sample_rate(sample_rate)
    encoder.set_channels(1)
    encoder.set_bit_rate(128)
    encoder.set_quality(2)
    return encoder.encode(pcm_data) + encoder.flush()
```

---

### Issue #7 — Stream bị ngắt giữa chừng vẫn được cache như file hoàn chỉnh

**File:** `app/main.py:189-198`
**Mô tả:** Trong `gen_streaming`, nếu client disconnect, generator dừng nhưng phần `accumulated_mp3` dở dang vẫn được `save_audio_file` + `set_cached_audio` → cache chứa file MP3 thiếu nội dung.

**Giải pháp:** Chỉ ghi cache khi generator chạy đến hết (flush thành công). Dùng cờ hoàn tất và bọc try/finally để phát hiện hủy.
```python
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
        for chunk_text in process_text_to_chunks(request.text):
            pcm = await engine.infer(chunk_text, request.voice_id, request.speed, request.pitch)
            mp3_chunk = enc.encode(apply_fade(pcm, engine.sample_rate))
            accumulated_mp3 += mp3_chunk
            yield mp3_chunk

        flush_chunk = enc.flush()
        accumulated_mp3 += flush_chunk
        yield flush_chunk
        completed = True
    finally:
        # Chỉ cache khi đã stream trọn vẹn (tránh cache file dở dang khi client ngắt)
        if completed:
            try:
                task_id = cache.generate_key(
                    request.text, request.voice_id, request.speed, request.pitch, "mp3"
                )
                saved_path = save_audio_file(f"{task_id}.mp3", accumulated_mp3)
                cache.set_cached_audio(
                    request.text, request.voice_id, request.speed, request.pitch, "mp3", saved_path
                )
            except Exception as e:
                logger.error(f"❌ Lỗi khi cache luồng stream: {e}")
```

---

### Issue #8 — Engine thật chưa hiện thực + warmup rỗng

**File:** `app/engine.py:71-84` (warmup), `app/engine.py:119-127` (`_real_infer_sync`)
**Mô tả:** `_real_infer_sync` raise `NotImplementedError`; `warmup` chỉ là comment. Hệ thống chỉ chạy MOCK; khi nạp model thật, `/tts` và `/tts/stream` sẽ trả 500. Đây là placeholder, không phải "đã xong".

**Giải pháp:**
1. **Ngắn hạn:** Ghi chú rõ trạng thái placeholder trong README/docstring + log cảnh báo khi load model thật mà `_real_infer_sync` chưa cài.
2. **Khi tích hợp model thật:** hiện thực tokenize → `session.run` → trích PCM, và bật warmup thật:
```python
async def warmup(self):
    if self.mock_mode:
        return
    try:
        await self.infer("xin chào", "default", 1.0, 1.0)  # mồi cấp phát bộ nhớ ORT
        logger.info("✅ Warmup thành công.")
    except Exception as e:
        logger.warning(f"⚠️ Warmup lỗi (signature khác?): {e}")
```
3. Cân nhắc cho `_real_infer_sync` fallback về mock + log lỗi thay vì raise, để startup không sập (tùy chính sách).

---

### Issue #9 — Thiếu test theo thiết kế (coverage < 80%)

**File:** `tests/`
**Mô tả:** Thiết kế yêu cầu `test_cache.py` và coverage ≥ 80% (xem requirements US/AC). Hiện chỉ có `test_text_pipeline.py` (đang fail). Cache/engine/audio/storage chưa có test.

**Giải pháp:** Bổ sung `tests/test_cache.py` (key đồng nhất sau NFC, hit/miss, xóa index khi mất file):
```python
import unicodedata
from app.cache import TTSCache

def test_key_stable_after_nfc(tmp_path, monkeypatch):
    monkeypatch.setenv("AUDIO_DIR", str(tmp_path))
    c = TTSCache()
    nfc = "Tiếng Việt"
    nfd = unicodedata.normalize("NFD", nfc)
    assert c.generate_key(nfc, "default", 1.0, 1.0, "mp3") == \
           c.generate_key(nfd, "default", 1.0, 1.0, "mp3")

def test_set_get_hit(tmp_path):
    c = TTSCache()
    f = tmp_path / "a.mp3"; f.write_bytes(b"x")
    c.set_cached_audio("hello", "default", 1.0, 1.0, "mp3", str(f))
    assert c.get_cached_audio("hello", "default", 1.0, 1.0, "mp3") == str(f)
    assert c.get_stats()["hits"] == 1
```
Thêm cấu hình coverage và cài `pytest-cov`:
```ini
# pytest.ini
[pytest]
addopts = --cov=app --cov-report=term-missing --cov-fail-under=80
```
> Lưu ý: `pytest` chưa cài trong môi trường local (Python 3.14, `No module named pytest`). Cần tạo venv Python 3.12 + `pip install -r requirements.txt pytest-cov` để chạy CI.

---

## 🟡 Minor

### Issue #10 — Import thừa
**File:** `app/main.py:6,11` — `BackgroundTasks` và `MAX_CHARS` không dùng. Xóa để gọn.

### Issue #11 — `logging.basicConfig` lặp + thiếu `.gitignore`
- `logging.basicConfig` được gọi ở cả `main.py` và `engine.py`; chỉ nên cấu hình một lần ở entrypoint.
- Thêm `.gitignore`:
```gitignore
__pycache__/
*.pyc
.pytest_cache/
.venv/
data/
*.db
*.log
```

### Issue #12 — Stats chỉ ở RAM
**File:** `app/cache.py:15` — `hits/misses` reset khi restart container. Chấp nhận được ở MVP; nếu cần bền vững, lưu counter vào bảng SQLite riêng.

---

## Thứ tự ưu tiên đề xuất
1. **Sửa ngay (blocker, nhanh):** #1 → #2 → #3 → #4
2. **Tránh dữ liệu hỏng:** #6, #7
3. **Hoàn thiện/đúng chuẩn:** #5, #8, #9
4. **Dọn dẹp:** #10, #11, #12

## Cần làm để verify lại
- [ ] Tạo venv Python **3.12**, `pip install -r requirements.txt pytest pytest-cov`
- [ ] `pytest -q` xanh toàn bộ
- [ ] `docker build .` thành công
- [ ] `curl localhost:8000/healthz` trả `200 healthy`
