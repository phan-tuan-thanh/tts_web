#!/bin/bash

# Thiết lập chế độ dừng khi gặp lỗi
set -e

# Lấy đường dẫn tuyệt đối của thư mục chứa script này (demo/)
DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
ROOT_DIR="$DIR/.."

echo "=================================================="
echo "🛠️  BẮT ĐẦU CẤU HÌNH & TẢI MÔ HÌNH TTS SUPERTONIC 3"
echo "=================================================="

# 1. Kiểm tra môi trường ảo .venv
if [ -d "$ROOT_DIR/.venv" ]; then
    echo "✅ Đã tìm thấy môi trường ảo .venv tại $ROOT_DIR/.venv"
    PIP_BIN="$ROOT_DIR/.venv/bin/pip"
    PYTHON_BIN="$ROOT_DIR/.venv/bin/python"
else
    echo "⚠️ Không tìm thấy thư mục .venv ở thư mục gốc."
    echo "Hệ thống sẽ thử sử dụng python3 và pip mặc định của hệ thống..."
    PIP_BIN="pip3"
    PYTHON_BIN="python3"
fi

# 2. Cài đặt thư viện huggingface_hub nếu chưa có
echo "📦 Đang cài đặt thư viện hỗ trợ download 'huggingface_hub'..."
$PIP_BIN install -q huggingface_hub

# 3. Chạy script python tải mô hình
echo "📥 Đang khởi động script tải mô hình..."
$PYTHON_BIN "$DIR/download_supertonic.py"
