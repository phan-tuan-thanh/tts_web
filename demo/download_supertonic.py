import os
import sys
import ssl

# Bypass SSL verification for macOS certificate issues
ssl._create_default_https_context = ssl._create_unverified_context

try:
    from huggingface_hub import snapshot_download
except ImportError:
    print("❌ Thư viện 'huggingface_hub' chưa được cài đặt. Vui lòng chạy file setup_model.sh trước.")
    sys.exit(1)

def main():
    repo_id = "Supertone/supertonic-3"
    # Lưu vào thư mục model/supertonic-3 ở gốc dự án
    local_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "../model/supertonic-3"))

    print(f"🚀 Đang bắt đầu tải toàn bộ mô hình {repo_id} từ Hugging Face...")
    print(f"📂 Vị trí lưu trữ: {local_dir}")
    print("⏳ Quá trình tải xuống có thể mất vài phút (khoảng 400 MB), vui lòng chờ...")

    try:
        snapshot_download(
            repo_id=repo_id,
            local_dir=local_dir,
            local_dir_use_symlinks=False,
            ignore_patterns=["*.md", ".git*"]
        )
        print("\n" + "="*50)
        print("✅ Tải xuống thành công mô hình Supertonic 3!")
        print("📂 Các file ONNX và cấu hình hiện đã sẵn sàng tại:")
        print(f"   👉 {local_dir}")
        print("="*50)
    except Exception as e:
        print(f"\n❌ Lỗi trong quá trình tải xuống: {e}")
        sys.exit(1)

if __name__ == "__main__":
    main()
