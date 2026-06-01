#!/bin/bash

echo "=================================================="
echo "🛑 ĐANG DỪNG HỆ THỐNG TTS SUPERTONIC SERVER"
echo "=================================================="

# Cổng mặc định của ứng dụng
PORT=8000

# Tìm PID của tiến trình đang lắng nghe trên cổng 8000
PID=$(lsof -t -i :$PORT 2>/dev/null || true)

if [ -z "$PID" ]; then
    # Thử tìm theo tên uvicorn
    PID=$(pgrep -f "uvicorn.*app.main:app" || true)
fi

if [ -n "$PID" ]; then
    echo "⚡ Tìm thấy tiến trình Server đang chạy (PID: $PID)."
    echo "⏳ Đang gửi tín hiệu dừng tiến trình..."
    kill $PID 2>/dev/null || kill -9 $PID 2>/dev/null || true
    sleep 1
    
    # Kiểm tra lại xem đã dừng hẳn chưa
    STILL_RUNNING=$(lsof -t -i :$PORT 2>/dev/null || true)
    if [ -z "$STILL_RUNNING" ]; then
        echo "✅ Đã dừng Server thành công và giải phóng cổng $PORT!"
    else
        echo "❌ Lỗi: Không thể tắt tiến trình $PID. Vui lòng tắt thủ công bằng lệnh: kill -9 $PID"
    fi
else
    echo "ℹ️  Không phát hiện thấy Server TTS nào đang chạy trên cổng $PORT."
fi
echo "=================================================="
