# Requirements — Khởi tạo ngữ cảnh dự án
**Date**: 2026-05-31 19:26:54  |  **Task ID**: 20260531-192654-init-project  |  Status: APPROVED

---

## 📋 Tổng quan
> Khởi tạo thông tin dự án và steering data cho Agent.

## 👤 User Stories

### US-1: Cấu hình thông tin dự án
> **As a** developer, **I want to** cấu hình đầy đủ thông tin dự án, **so that** Agent hiểu rõ ngữ cảnh và tuân thủ quy tắc.

#### Acceptance Criteria
- [x] **Given** file project.context.json rỗng, **When** hoàn thành phỏng vấn, **Then** tất cả trường trong file đều có giá trị.

## 📝 Câu hỏi phỏng vấn Steering Data
- [x] Tên dự án và mục tiêu cốt lõi là gì?
  - Tên dự án: **TTS Supertonic**
  - Mục tiêu cốt lõi: Phát triển hệ thống Text-to-Speech (TTS) dựa trên Supertonic ONNX cho giai đoạn MVP (1 CPU server, 1 FastAPI process, single worker) đảm bảo hiệu năng cao (RTF < 1.0), không chặn event loop, chunking text thông minh và có lộ trình nâng cấp lên production rõ ràng.
- [x] Tech stack chính (Language, Framework, Database, Infrastructure)?
  - **Language**: Python 3.12 (slim image)
  - **Framework**: FastAPI (web application), Uvicorn (web server, 1 worker), AnyIO (async thread pool)
  - **Model engine**: ONNX Runtime (CPUExecutionProvider, ORT_SEQUENTIAL execution mode)
  - **NLP/Text processing**: `underthesea` (tách câu tiếng Việt)
  - **Audio/Encoding**: `lameenc` (encode PCM to MP3 in RAM for streaming), `pydub` (for stitching & crossfading chunks in download path)
  - **Database/Cache**: SQLite hoặc in-memory dict mapping SHA-256 hash của normalized text (NFC) sang đường dẫn file audio local.
  - **Infrastructure/Deployment**: Docker (1 container, resource limit CPU: 4), Docker Compose (1 service + audio volume), local file system storage (`/data/audio`).
- [x] Quy định về coding style, commit message và branch naming?
  - **Coding Style**: Python chuẩn PEP 8.
  - **Branch naming**: `feature/*`, `bugfix/*`, `hotfix/*`
  - **Commit message format**: Theo chuẩn Conventional Commits (e.g. `feat: ...`, `fix: ...`).
- [x] Architecture patterns (folder structure, design pattern, state management)?
  - **Folder structure**:
    - `app/`: chứa code ứng dụng (`main.py`, `config.py`, `schemas.py`, `engine.py`, `text_pipeline.py`, `cache.py`, `audio.py`, `storage.py`)
    - `model/`: chứa file model ONNX (`supertonic_model.onnx`)
    - `tests/`: chứa test suite (`test_text_pipeline.py`, `test_cache.py`)
  - **Design pattern**: Singleton cho Supertonic Engine (warmup lúc startup), Dependency Injection/Module boundaries rõ ràng (tách biệt logic text pipeline, cache, engine, storage).
  - **State management / Concurrency**: `asyncio.Semaphore` để giới hạn số inference đồng thời, chạy inference CPU-bound trên thread pool thông qua `anyio.to_thread.run_sync`.
- [x] Testing strategy (framework, coverage minimum)?
  - **Framework**: `pytest`
  - **Coverage minimum**: 80%
  - **Test cases chính**: `text_pipeline` (tách câu viết tắt, xử lý câu dài), `cache` (chuẩn hóa NFC, hash key đồng nhất).
- [x] API conventions (REST/GraphQL, versioning, error format)?
  - **Style**: RESTful API
  - **API Endpoints**:
    - `POST /tts`: Tải file MP3 đầy đủ
    - `POST /tts/stream`: Stream từng chunk MP3 (StreamingResponse, persistent lameenc encoder)
    - `GET /healthz`: Kiểm tra tình trạng dịch vụ (health check)
    - `GET /stats`: Lấy thống kê hiệu năng (request count, cache hit rate, RTF, gen_ms)
  - **Versioning**: Không áp dụng ở MVP (hoặc `/v1`)
  - **Error format**: JSON standard error `{"detail": "error message"}`
- [x] Môi trường chạy thử (Staging) và chạy thật (Production)?
  - **Staging**: Docker container trên 1 CPU machine.
  - **Production**: Containerized với Docker Compose, giới hạn resource `--cpus=4` tương ứng `INTRA_OP_THREADS=4` trong application container.

---

## 🔏 Approval

| | |
|-|-|
| **Approved by** | thanhphan |
| **Approved at** | 2026-05-31 19:27:42 |
