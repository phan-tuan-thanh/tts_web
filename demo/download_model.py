import urllib.request
import os
import ssl

ssl._create_default_https_context = ssl._create_unverified_context

url = "https://github.com/onnx/models/raw/main/validated/vision/classification/mnist/model/mnist-12.onnx"
dest = os.path.abspath(os.path.join(os.path.dirname(__file__), "../model/supertonic_model.onnx"))

print(f"📥 Đang tải file ONNX giả lập từ: {url}")
print(f"📂 Lưu vào đường dẫn: {dest}")

try:
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    urllib.request.urlretrieve(url, dest)
    print("✅ Tải file model thành công!")
except Exception as e:
    print(f"❌ Lỗi khi tải file: {e}")
