#!/bin/bash

# Thư mục chứa script này và thư mục gốc của dự án
DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
ROOT_DIR="$DIR/.."

echo "=================================================="
echo "🚀 ĐANG KHỞI CHẠY TTS SUPERTONIC DEMO SERVER"
echo "=================================================="

# 1. Xác định python và uvicorn
if [ -d "$ROOT_DIR/.venv" ]; then
    UVICORN_BIN="$ROOT_DIR/.venv/bin/uvicorn"
else
    UVICORN_BIN="uvicorn"
fi

# 2. Xử lý tắt tiến trình uvicorn khi nhấn CTRL+C
cleanup() {
    echo -e "\n🛑 Đang dừng server..."
    if [ ! -z "$SERVER_PID" ]; then
        kill "$SERVER_PID" 2>/dev/null || true
    fi
    exit 0
}
trap cleanup INT TERM

# 3. Khởi chạy uvicorn server trong background
# cd về thư mục gốc để các đường dẫn tương đối (AUDIO_DIR ./data/audio, MODEL_PATH ./model)
# luôn được tạo/đọc đúng vị trí, không phụ thuộc nơi gọi script.
echo "⚡ Khởi động FastAPI..."
cd "$ROOT_DIR" || exit 1
PYTHONPATH="$ROOT_DIR" $UVICORN_BIN app.main:app --host 127.0.0.1 --port 8000 &
SERVER_PID=$!

# Chờ 2 giây để server khởi động hoàn tất
sleep 2

# 4. Tự động mở trình duyệt (chỉ chạy trên macOS bằng lệnh 'open')
DEMO_URL="http://127.0.0.1:8000/demo/"
echo "🌐 Đang mở giao diện demo tại: $DEMO_URL"
if [ "$(uname)" == "Darwin" ]; then
    open "$DEMO_URL"
else
    echo "💡 Vui lòng mở trình duyệt và truy cập: $DEMO_URL"
fi

echo -e "\n👉 Nhấn CTRL+C để tắt server bất kỳ lúc nào."
echo "--------------------------------------------------"

# Đợi tiến trình server chạy
wait "$SERVER_PID"
