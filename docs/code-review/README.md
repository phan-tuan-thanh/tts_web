# Code Review — TTS Supertonic

Tổng hợp các vòng review code cho dự án TTS Supertonic. Đọc theo thứ tự số.

| Round | Tài liệu | Phạm vi | Kết quả |
|-------|----------|---------|---------|
| 1 | [01-initial-review.md](./01-initial-review.md) | Code khởi tạo từ Gemini agent | 4 blocker + 5 major/minor + 3 cleanup |
| 2 | [02-post-fix-review.md](./02-post-fix-review.md) | Sau khi fix Round 1 | 4 blocker đã xong; còn 5 điểm (Issue #1 = mock im lặng) |
| 3 | [03-engine-3state-review.md](./03-engine-3state-review.md) | Fix Engine 3 trạng thái (MOCK/ONNX/NOT_READY) + main.py + tests | Thiết kế đúng; còn 4 điểm (Issue #1 = latent 500 healthz) |

---

## Dòng thời gian

```
Round 1 (initial)         Round 2 (post-fix)          Round 3 (3-state engine)
   │                          │                            │
   ├─ 4 blocker  ───fix──▶    ✅ đã xong                   │
   ├─ CORS, cache poison ─▶   ✅ đã xong                   │
   └─ thiếu test  ───────▶    ✅ +6 file test             │
                              │                            │
                              ├─ #1 mock im thầm ──fix──▶  ✅ Engine 3 trạng thái
                              ├─ #4 dead code ────fix──▶   ✅ đã xong
                              ├─ #5 stream guard ─fix──▶   ✅ đã xong
                              ├─ #2 cov gate ─────────────▶ ⬜ còn mở
                              └─ #3 chunk>max_len ────────▶ ⬜ còn mở
                                                           │
                                                           ├─ #1 healthz 500 (ONNX) ⬜
                                                           ├─ #2 test rò rỉ state  ⬜
                                                           ├─ #3 guard 503 chưa test ⬜
                                                           └─ #4 test trùng         ⬜
```

---

## Các issue đang MỞ (cần xử lý)

| Ưu tiên | Nguồn | Vị trí | Vấn đề |
|---------|-------|--------|--------|
| 🟠 1 | R3 #1 | `app/main.py:255` | `get_session_options()` không hợp lệ → `/healthz` 500 khi bật ONNX |
| 🟠 2 | R3 #2 | `tests/test_engine.py:24-33` | Test rò rỉ state singleton (thiếu `try/finally`) |
| 🟡 3 | R3 #3 | `main.py` guards + `pytest.ini` | Nhánh 503/NOT_READY chưa có test + gate coverage |
| 🟡 4 | R2 #2 | `pytest.ini:2` | `--cov-fail-under=80` có thể làm CI đỏ dù test xanh |
| 🟡 5 | R2 #3 | `app/text_pipeline.py:106-120` | Chunk vượt `max_len` khi 1 token quá dài |
| 🟢 6 | R3 #4 | `tests/test_engine.py` | 2 test trùng nhau |

## Các issue đã ĐÓNG

- **R1:** thiếu `model/`, `/healthz` 503 (thiếu `import sqlite3`), thiếu `INTRA_OP_THREADS`, test regex fail, CORS, cache poisoning (lameenc + stream ngắt giữa chừng), thiếu test.
- **R2:** #1 mock im lặng (→ Engine 3 trạng thái), #4 dead code, #5 stream guard chunk rỗng.

---

## Quy ước

- Mỗi round là một file `NN-<tên>.md`, đánh số tăng dần theo thời gian.
- Mức độ: 🔴 Blocker · 🟠 Major · 🟡 Minor · 🟢 Cleanup.
- Khi tạo round mới: copy bảng "issue đang MỞ" ở đây, cập nhật trạng thái, và thêm dòng vào bảng tổng + dòng thời gian phía trên.
