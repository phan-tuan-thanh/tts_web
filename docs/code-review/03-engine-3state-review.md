# Round 3 — Review fix Engine 3 trạng thái — TTS Supertonic

**Ngày review:** 2026-05-31
**Phạm vi:** Rà soát các fix cho [02-post-fix-review.md](./02-post-fix-review.md) — trọng tâm là thiết kế Engine 3 trạng thái (MOCK / ONNX / NOT_READY) giải quyết Issue #1, cùng các edit kèm theo cho `main.py` (#4, #5) và `tests/test_engine.py`.
**Phương pháp:** High-effort recall review (đọc toàn bộ `app/engine.py`, `app/main.py`, `tests/test_engine.py`; trace code path; verify logic 3 trạng thái).
**Người review:** Claude Code

---

## Kết luận nhanh

✅ **Thiết kế Engine 3 trạng thái ĐÚNG** và giải quyết triệt để Issue #1 (không còn fallback-mock im lặng):
- `MOCK`: không có file model → mock có chủ đích, `/healthz` 200.
- `ONNX`: load model thật + warmup → real inference.
- `NOT_READY`: có file model nhưng `REAL_INFER_READY=False` (chưa code signature) → **không** tải ONNX session, `infer()` ném `NotImplementedError`, API trả **503**.
- Load ONNX thất bại cũng vào `NOT_READY` (fail loud, không âm thầm về MOCK) — nhất quán.
- Issue #4 (dead code `FileResponse`/`media_type`) và #5 (guard chunk rỗng `/tts/stream`) đã xử lý gọn; guard 503 ở `/tts/stream` đặt **trước** `StreamingResponse` (đúng — không thể đổi status sau khi gửi header 200).

⚠️ Còn **4 điểm** cần xử lý, trong đó **#1 là lỗi latent 500 ở `/healthz`** sẽ kích hoạt đúng lúc bật ONNX mode.

---

## Bảng tổng hợp

| # | Mức độ | Vị trí | Vấn đề | Trạng thái |
|---|--------|--------|--------|------------|
| 1 | 🟠 Major | `app/main.py:255` | `engine.session.get_session_options()` không phải method hợp lệ của ORT → `/healthz` 500 khi bật ONNX | [ ] |
| 2 | 🟠 Major | `tests/test_engine.py:24-33` | Test đổi state singleton dùng chung, không có `try/finally` → fail lan truyền sang test_main | [ ] |
| 3 | 🟡 Minor | `app/main.py:73,155,240` + `pytest.ini` | Các nhánh 503/NOT_READY mới **chưa có test** + gate `--cov-fail-under=80` còn mở | [ ] |
| 4 | 🟢 Cleanup | `tests/test_engine.py:24-33, 44-52` | 2 test trùng nhau (cùng kiểm tra `not_ready → NotImplementedError`) | [ ] |

> Ngoài ra, **Issue #2 (pytest.ini) và #3 (chunk > max_len) ở Round 2 vẫn còn mở** — không phải regression nhưng nên đóng nốt (xem [02-post-fix-review.md](./02-post-fix-review.md)).

---

## 🟠 Issue #1 — `/healthz` ném AttributeError (500) khi bật ONNX mode

**File:** `app/main.py:255` (trong hàm `health_check` — hàm này vừa được sửa để thêm guard NOT_READY, nên nằm trong phạm vi review)

**Mô tả:** Dòng trả về của `/healthz`:
```python
"intra_op_threads": engine.session.get_session_options().intra_op_num_threads
                    if engine.session else INTRA_OP_THREADS
```
`InferenceSession` của ONNX Runtime **không có method `get_session_options()`**. Khi `engine.session` khác `None` (đã load model thật ở ONNX mode), biểu thức này ném `AttributeError`.

**Hậu quả:** `/healthz` trả **500** đúng trong **ONNX mode** — chính là chế độ production mà toàn bộ thay đổi này hướng tới. Docker `HEALTHCHECK` sẽ fail → container bị đánh dấu unhealthy. Hiện đang **latent** vì `REAL_INFER_READY=False` nên chưa bao giờ vào ONNX mode, nhưng sẽ kích hoạt ngay khi bật.

**Giải pháp:** Lưu lại số threads (hoặc `SessionOptions`) lên `self` lúc load, rồi đọc lại — không gọi method không tồn tại.

```python
# app/engine.py — trong nhánh ONNX của initialize()
opts.intra_op_num_threads = INTRA_OP_THREADS
...
self.session = ort.InferenceSession(MODEL_PATH, sess_options=opts, providers=["CPUExecutionProvider"])
self.intra_op_threads = INTRA_OP_THREADS   # lưu lại để healthz đọc
self.mock_mode = False
self.not_ready = False
```
```python
# app/engine.py — __init__: khởi tạo mặc định
self.intra_op_threads = INTRA_OP_THREADS
```
```python
# app/main.py — /healthz
return {
    "status": "healthy",
    "engine_mode": "MOCK" if engine.mock_mode else "ONNX",
    "intra_op_threads": engine.intra_op_threads,
}
```

---

## 🟠 Issue #2 — Test làm rò rỉ state của singleton dùng chung

**File:** `tests/test_engine.py:24-33` (`test_engine_real_infer_not_ready`)

**Mô tả:** Engine là singleton ở mức module, **dùng chung cho toàn bộ test suite**. Test này đổi state rồi chỉ reset ở **cuối**, **không có `try/finally`**:
```python
async def test_engine_real_infer_not_ready():
    e = SupertonicEngine()
    e.not_ready = True
    e.mock_mode = False
    with pytest.raises(NotImplementedError) as excinfo:
        await e.infer("thử nghiệm", "default", 1.0, 1.0)
    assert "Engine NOT_READY" in str(excinfo.value)
    e.not_ready = False   # <-- không chạy nếu assert phía trên fail
    e.mock_mode = True
```

**Hậu quả:** Nếu `NotImplementedError` không được ném ra, hoặc assert thông điệp (dòng 31) fail → 2 dòng reset không chạy → singleton kẹt `not_ready=True`. `test_main.py` chạy **sau** `test_engine` (thứ tự alphabet); `lifespan → initialize()` bị guard `not_ready` chặn ngay → `/healthz`, `/tts`, `/tts/stream` đều trả **503** → `test_healthz`/`test_generate_tts`/`test_stream_tts` fail hàng loạt, **che mất** lỗi gốc.

**Giải pháp:** Bọc `try/finally` (giống 2 test mới khác trong cùng file đã làm đúng):
```python
async def test_engine_real_infer_not_ready():
    e = SupertonicEngine()
    e.not_ready = True
    e.mock_mode = False
    try:
        with pytest.raises(NotImplementedError) as excinfo:
            await e.infer("thử nghiệm", "default", 1.0, 1.0)
        assert "Engine NOT_READY" in str(excinfo.value)
    finally:
        e.not_ready = False
        e.mock_mode = True
```
> **Giải pháp gốc rễ (khuyến nghị):** thêm một fixture `autouse` ở `tests/conftest.py` reset state engine trước/sau mỗi test, để không test nào phải tự lo việc dọn dẹp:
> ```python
> # tests/conftest.py
> import pytest
> from app.engine import SupertonicEngine
>
> @pytest.fixture(autouse=True)
> def reset_engine_state():
>     e = SupertonicEngine()
>     e.mock_mode, e.not_ready, e.session = True, False, None
>     yield
>     e.mock_mode, e.not_ready, e.session = True, False, None
> ```

---

## 🟡 Issue #3 — Các nhánh 503/NOT_READY mới chưa có test + gate coverage

**File:** `app/main.py:73` (`/tts`), `:155` (`/tts/stream`), `:240` (`/healthz`); `app/engine.py` nhánh NOT_READY; `pytest.ini`

**Mô tả:** Không có test nào ép `engine.not_ready=True` rồi gọi API, nên **3 guard 503** và **nhánh NOT_READY trong `initialize()`** chưa từng chạy dưới pytest. Hành vi an toàn cốt lõi của fix **chưa được verify**, đồng thời các dòng chưa cover kéo coverage xuống — kết hợp gate `--cov-fail-under=80` (Issue #2 Round 2 còn mở) → `pytest` có thể exit ≠ 0 dù test xanh.

**Giải pháp:** Thêm test API cho trạng thái NOT_READY (nhớ reset state):
```python
# tests/test_main.py
def test_not_ready_returns_503(monkeypatch):
    from app.main import engine
    monkeypatch.setattr(engine, "not_ready", True)   # monkeypatch tự khôi phục sau test
    with TestClient(app) as client:
        assert client.get("/healthz").status_code == 503
        r = client.post("/tts", json={"text": "xin chào", "output_format": "mp3"})
        assert r.status_code == 503
        rs = client.post("/tts/stream", json={"text": "xin chào", "output_format": "mp3"})
        assert rs.status_code == 503
```
> Dùng `monkeypatch.setattr` thay vì gán trực tiếp để pytest tự khôi phục `not_ready` sau test (an toàn cho singleton). Đồng thời xử lý nốt **Issue #2 Round 2** (tách gate coverage khỏi addopts mặc định).

---

## 🟢 Issue #4 — Test trùng lặp

**File:** `tests/test_engine.py:24-33` và `:44-52`

**Mô tả:** `test_engine_real_infer_not_ready` (24-33) và `test_engine_not_ready_raises` (44-52) kiểm tra **cùng một hành vi** (`not_ready=True → infer() ném NotImplementedError`), chỉ khác kiểu reset. Gây dư thừa và mơ hồ test nào là "chuẩn".

**Giải pháp:** Giữ bản có `try/finally` (44-52), bỏ bản 24-33; hoặc gộp assertion thông điệp `"Engine NOT_READY"` vào bản giữ lại. Nếu đã áp dụng fixture `reset_engine_state` ở Issue #2 thì chỉ cần 1 test duy nhất cho hành vi này.

---

## Thứ tự ưu tiên

1. **Trước khi bật ONNX mode (production):** #1 (latent 500 ở `/healthz`).
2. **Trước khi tin vào test suite:** #2 (rò rỉ state) → tốt nhất là thêm `conftest.py` reset fixture.
3. **Hoàn thiện độ tin cậy:** #3 (test cho guard 503) + đóng nốt Issue #2/#3 của Round 2.
4. **Dọn dẹp:** #4.

## Checklist verify
- [ ] `pytest` xanh; có test cho trạng thái NOT_READY (503 ở `/tts`, `/tts/stream`, `/healthz`).
- [ ] `/healthz` ở ONNX mode trả 200 (không AttributeError) — sau khi sửa #1.
- [ ] Reset state engine giữa các test (không rò rỉ NOT_READY/mock_mode).
- [ ] `docker build .` thành công.
