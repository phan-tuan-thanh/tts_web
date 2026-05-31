# Code Review (Lần 2 — sau khi fix) — TTS Supertonic

**Ngày review:** 2026-05-31
**Phạm vi:** Rà soát lại sau khi đã fix các issue ở [code-review-issues-20260531.md](./code-review-issues-20260531.md)
**Phương pháp:** High-effort recall review (đọc toàn bộ `app/`, `tests/`, config; trace các code path đã thay đổi; verify trực tiếp bằng chạy thử)
**Người review:** Claude Code

---

## Kết luận nhanh

✅ **4 blocker + các major chính đã được fix đúng.** Đã verify:
- `model/.gitkeep` → Docker `COPY model/` build được.
- `cache.ping()` thay cho `sqlite3` thiếu import → `/healthz` hoạt động.
- `INTRA_OP_THREADS` đã import vào `main.py`.
- Test regex sửa khớp hành vi thật (chạy thử: trả về 2 câu, giữ nguyên `v.v.`).
- CORS hợp lệ, `encode_pcm_to_mp3` raise rõ ràng, stream chỉ cache khi `completed=True`, bổ sung 6 file test.

⚠️ **Không phát sinh bug mới do các fix.** Còn lại 5 điểm dưới đây, trong đó **#1 cần xử lý trước khi tích hợp model thật**.

---

## Bảng tổng hợp

| # | Mức độ | Vị trí | Vấn đề | Trạng thái |
|---|--------|--------|--------|------------|
| 1 | 🟠 Major | `app/engine.py:116-124` | Model thật → `_real_infer_sync` âm thầm trả audio MOCK (chỉ log), HTTP 200 | [ ] |
| 2 | 🟡 Minor | `pytest.ini:2` | `--cov-fail-under=80` có thể làm `pytest` exit ≠ 0 dù test xanh | [ ] |
| 3 | 🟡 Minor | `app/text_pipeline.py:106-120` | Chunk vượt `max_len` khi 1 token dài hơn `max_len` | [ ] |
| 4 | 🟢 Cleanup | `app/main.py:7,112,117` | Import thừa `FileResponse` + biến chết `media_type` | [ ] |
| 5 | 🟢 Cleanup | `app/main.py:172` | `/tts/stream` thiếu guard chunk rỗng (khả năng chạm thấp) | [ ] |

---

## 🟠 Issue #1 — Model thật trả audio MOCK âm thầm (quan trọng nhất)

**File:** `app/engine.py:116-124`

**Mô tả:** Trong `initialize()`, khi nạp được model ONNX thật, `mock_mode` được set `False`. Mọi request sau đó đi vào `_real_infer_sync` — nhưng hàm này hiện chỉ **log error rồi gọi `_mock_infer_sync`**:

```python
def _real_infer_sync(self, text, voice_id, speed, pitch) -> bytes:
    logger.error("⚠️ _real_infer_sync chưa được cấu hình ... fallback về mock.")
    return self._mock_infer_sync(text, speed)
```

**Hậu quả:** Khi deploy với model thật nhưng chưa hiện thực signature, hệ thống trả **sóng sine 440Hz giả lập** kèm `HTTP 200` và RTF "như thật". Lỗi hoàn toàn vô hình với client — tệ hơn việc fail thẳng, vì người dùng nhận audio rác mà tưởng thành công, chỉ có log server ghi nhận.

**Giải pháp (khuyến nghị):** Thay fallback im lặng bằng cờ trạng thái rõ ràng. Engine **không** được tự nhận `mock_mode=False` khi `_real_infer_sync` chưa sẵn sàng.

```python
class SupertonicEngine:
    def __init__(self):
        ...
        self.real_infer_ready = False   # chỉ True khi đã cài signature thật

    def _real_infer_sync(self, text, voice_id, speed, pitch) -> bytes:
        if not self.real_infer_ready:
            raise NotImplementedError(
                "Supertonic inference chưa được cấu hình signature. "
                "Hãy hiện thực _real_infer_sync trước khi nạp model thật."
            )
        # ... tokenize -> session.run -> trả PCM bytes ...
```

Và xử lý ở tầng API để trả lỗi tường minh thay vì 200:

```python
# app/main.py — trong /tts và /tts/stream
except NotImplementedError as e:
    raise HTTPException(status_code=503,
                        detail="Engine chưa sẵn sàng phục vụ (real inference chưa cấu hình).")
```

**Phương án thay thế (nếu cố tình muốn chạy demo bằng mock):** giữ fallback nhưng **đặt `mock_mode=True` ngay khi phát hiện chưa cấu hình**, để `/healthz` và `/stats` báo trung thực `engine_mode = MOCK`, tránh "nói dối" trạng thái.

---

## 🟡 Issue #2 — Ngưỡng coverage có thể làm CI fail dù test xanh

**File:** `pytest.ini:2`

**Mô tả:** `addopts = ... --cov-fail-under=80`. Khi chạy `pytest`, nếu coverage tổng < 80% thì lệnh **exit code ≠ 0** dù mọi test đều pass. Các nhánh chưa cover (nạp ONNX, `_real_infer_sync`, nhánh WAV + `add_wav_header`, các path lỗi của stream) có thể kéo coverage xuống dưới 80% → CI báo đỏ mà không có test nào fail, gây khó hiểu.

**Giải pháp (chọn 1):**

**Cách A — Tách coverage gate khỏi addopts mặc định** (khuyến nghị): để dev chạy `pytest` nhanh, CI mới bật gate:
```ini
# pytest.ini
[pytest]
testpaths = tests
addopts = --cov=app --cov-report=term-missing
```
```bash
# Lệnh CI riêng
pytest --cov=app --cov-fail-under=80
```

**Cách B — Bổ sung test cho các nhánh còn thiếu** để đạt ≥ 80% thật:
- Test nhánh WAV: `POST /tts` với `output_format="wav"` → kiểm tra `add_wav_header` (header `RIFF`/`WAVE`).
- Test `_real_infer_sync` qua `mock_mode=False` (đã có `test_engine_real_infer_fallback`).

**Cách C — Loại trừ dòng không cần đo** bằng `# pragma: no cover` cho khối nạp ONNX thật.

---

## 🟡 Issue #3 — Chunk có thể vượt `max_len`

**File:** `app/text_pipeline.py:106-120` (fallback cắt theo khoảng trắng)

**Mô tả:** Khi câu không có dấu câu/liên từ để cắt, hàm rơi xuống fallback cắt theo từ. Nếu **một token đơn dài hơn `max_len`** (ví dụ URL dài không khoảng trắng), token đó được thêm nguyên vẹn thành một chunk → chunk vượt `max_len`, đẩy đoạn quá dài vào engine TTS.

**Giải pháp:** Cắt cứng (hard-split) token vượt ngưỡng:
```python
# Fallback cuối cùng: cắt theo khoảng trắng, hard-split token quá dài
words = sentence.split()
chunks = []
current = ""
for word in words:
    # Hard-split nếu bản thân token đã dài hơn max_len
    while len(word) > max_len:
        if current:
            chunks.append(current); current = ""
        chunks.append(word[:max_len])
        word = word[max_len:]
    candidate = (current + " " if current else "") + word
    if len(candidate) <= max_len:
        current = candidate
    else:
        if current:
            chunks.append(current)
        current = word
if current:
    chunks.append(current)
return chunks
```

> Mức độ thấp: với `max_len=150` mặc định, hiếm gặp token > 150 ký tự. Nhưng nên chặn để bảo toàn bất biến "mọi chunk ≤ max_len".

---

## 🟢 Issue #4 — Dead code trong `main.py`

**File:** `app/main.py:7` (`FileResponse`), `app/main.py:112,117` (`media_type`)

**Mô tả:** `FileResponse` được import nhưng không dùng. Biến `media_type` được tính trong `/tts` (cả nhánh mp3 lẫn wav) nhưng **không bao giờ được trả về** — endpoint trả JSON `TTSResponse`, không phải file. Gây hiểu nhầm rằng `/tts` stream file.

**Giải pháp:** Xóa cả hai.
```python
# Dòng 7
from fastapi.responses import StreamingResponse        # bỏ FileResponse

# /tts — bỏ media_type ở cả hai nhánh
if request.output_format.lower() == "mp3":
    audio_data = encode_pcm_to_mp3(full_pcm, engine.sample_rate)
    file_ext = "mp3"
else:
    audio_data = add_wav_header(full_pcm, engine.sample_rate)
    file_ext = "wav"
```

---

## 🟢 Issue #5 — `/tts/stream` thiếu guard chunk rỗng

**File:** `app/main.py:172`

**Mô tả:** `/tts` có guard `if not chunks: raise 400`, nhưng `/tts/stream` thì không. Nếu input qua được schema (không rỗng sau `strip`) nhưng sinh ra danh sách chunk rỗng, generator chỉ phát phần `flush` rồi `completed=True` → lưu và cache một file `.mp3` rỗng.

> Khả năng chạm **thấp**: schema đã loại bỏ text rỗng/toàn khoảng trắng, nên hầu như không tới được nhánh này. Sửa để nhất quán với `/tts`.

**Giải pháp:** Thêm guard đầu generator:
```python
async def gen_streaming():
    chunks = process_text_to_chunks(request.text)
    if not chunks:
        raise HTTPException(status_code=400, detail="Văn bản sau khi chuẩn hóa không hợp lệ")
    import lameenc
    ...
```
> Lưu ý: raise `HTTPException` bên trong generator (sau khi `StreamingResponse` đã gửi header 200) sẽ không đổi được status code. Tốt hơn là **kiểm tra chunk TRƯỚC khi tạo `StreamingResponse`**:
```python
@app.post("/tts/stream")
async def stream_tts(request: TTSRequest):
    cached_path = cache.get_cached_audio(...)
    if cached_path:
        ...
    chunks = process_text_to_chunks(request.text)
    if not chunks:
        raise HTTPException(status_code=400, detail="Văn bản sau khi chuẩn hóa không hợp lệ")

    async def gen_streaming():
        # dùng lại biến chunks ở trên
        ...
    return StreamingResponse(gen_streaming(), media_type="audio/mpeg")
```

---

## Thứ tự ưu tiên

1. **Trước khi tích hợp model thật:** #1 (bắt buộc — tránh phục vụ audio rác im lặng).
2. **Trước khi bật CI gate:** #2.
3. **Khi có thời gian:** #3, #4, #5.

## Checklist verify
- [ ] `pytest` xanh và coverage ≥ 80% (hoặc tách gate theo #2).
- [ ] `docker build .` thành công.
- [ ] `curl localhost:8000/healthz` → `200 healthy`, `engine_mode` phản ánh đúng MOCK/ONNX.
- [ ] (Khi có model) `/tts` trả lỗi tường minh nếu `_real_infer_sync` chưa cấu hình — KHÔNG trả 200 + audio mock.
