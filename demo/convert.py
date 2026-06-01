import asyncio
import os
import sys

# Thêm thư mục gốc của dự án vào PYTHONPATH để import được module app
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from app.engine import SupertonicEngine
from app.text_pipeline import process_text_to_chunks
from app.audio import concatenate_pcm, encode_pcm_to_mp3

async def main():
    input_path = os.path.join(os.path.dirname(__file__), "input.txt")
    output_path = os.path.join(os.path.dirname(__file__), "output.mp3")

    if not os.path.exists(input_path):
        print(f"❌ Không tìm thấy file đầu vào: {input_path}")
        return

    # 1. Đọc nội dung file text
    with open(input_path, "r", encoding="utf-8") as f:
        text = f.read().strip()

    if not text:
        print("❌ Nội dung văn bản trong input.txt trống!")
        return

    print("📖 Đọc nội dung văn bản đầu vào thành công.")
    print("-" * 50)
    print(text)
    print("-" * 50)

    # 2. Khởi tạo Engine
    print("🚀 Đang khởi tạo TTS Engine...")
    engine = SupertonicEngine()
    await engine.initialize()

    # 3. Phân tách văn bản thành các chunk tối ưu
    print("✂️ Đang xử lý tách câu và phân nhỏ chunk...")
    chunks = process_text_to_chunks(text)
    print(f"🧩 Đã chia văn bản thành {len(chunks)} chunks.")

    # 4. Sinh âm thanh cho từng chunk
    print("🎙️ Đang tổng hợp giọng nói (offline inference)...")
    pcm_chunks = []
    for idx, chunk in enumerate(chunks, 1):
        print(f"   [Chunk {idx}/{len(chunks)}]: \"{chunk[:40]}...\"")
        pcm = await engine.infer(chunk, "default", 1.0, 1.0)
        pcm_chunks.append(pcm)

    # 5. Nối âm thanh và mã hóa sang MP3
    print("⚡ Đang nối các đoạn âm thanh và mã hóa định dạng MP3...")
    full_pcm = concatenate_pcm(pcm_chunks, engine.sample_rate)
    mp3_data = encode_pcm_to_mp3(full_pcm, engine.sample_rate)

    # 6. Lưu file MP3 kết quả
    with open(output_path, "wb") as f:
        f.write(mp3_data)

    print("-" * 50)
    print(f"✅ Hoàn thành! File MP3 đã được lưu thành công tại:")
    print(f"   👉 {os.path.abspath(output_path)}")
    print("-" * 50)

if __name__ == "__main__":
    asyncio.run(main())
