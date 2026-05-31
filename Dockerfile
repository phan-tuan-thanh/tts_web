FROM python:3.12-slim AS runtime

# Thiết lập các biến môi trường cấu hình tối ưu
ENV INTRA_OP_THREADS=4 \
    AUDIO_DIR=/data/audio \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Cài đặt curl phục vụ cho sức khỏe HEALTHCHECK
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Cài đặt dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Tạo thư mục lưu trữ cache âm thanh
RUN mkdir -p /data/audio

# Copy source code và model
COPY app/ /app/app/
# Chừa sẵn thư mục model (nếu user copy model thật vào)
COPY model/ /app/model/

EXPOSE 8000

# Thiết lập healthcheck trỏ vào endpoint /healthz
# --start-period=10s để chờ nạp model/warmup
HEALTHCHECK --interval=30s --timeout=5s --retries=3 --start-period=15s \
    CMD curl -f http://localhost:8000/healthz || exit 1

# Khởi chạy duy nhất 1 uvicorn worker để kiểm soát thread contention
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
