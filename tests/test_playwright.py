import time
import multiprocessing
import pytest
import uvicorn
from playwright.sync_api import sync_playwright

def run_server(port):
    # Khởi chạy server trên cổng chỉ định với chế độ log warning để tránh rác output
    uvicorn.run("app.main:app", host="127.0.0.1", port=port, log_level="warning")

@pytest.fixture(scope="session")
def server_url():
    port = 8002
    proc = multiprocessing.Process(target=run_server, args=(port,), daemon=True)
    proc.start()
    # Chờ server khởi động hoàn tất
    time.sleep(2.0)
    yield f"http://127.0.0.1:{port}"
    proc.terminate()
    proc.join()

def test_demo_page_loads(server_url):
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.goto(f"{server_url}/demo/")
        
        # Kiểm tra tiêu đề trang
        assert "TTS Supertonic" in page.title()
        
        # Kiểm tra tiêu đề chính hiển thị chính xác
        header = page.locator("header h1")
        assert header.inner_text() == "Supertonic TTS"
        
        # Kiểm tra các thành phần giao diện thiết yếu
        assert page.locator("#text-input").is_visible()
        assert page.locator("#voice-select").is_visible()
        assert page.locator("#format-select").is_visible()
        assert page.locator("#speed-range").is_visible()
        assert page.locator("#pitch-range").is_visible()
        assert page.locator("#btn-generate").is_visible()
        assert page.locator("#btn-stream").is_visible()
        assert page.locator("#audio-player").is_visible()
        
        browser.close()

def test_generate_audio_via_ui(server_url):
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.goto(f"{server_url}/demo/")
        
        # Điền text đầu vào
        page.fill("#text-input", "Xin chào thế giới từ Playwright browser test")
        
        # Click nút Generate
        page.click("#btn-generate")
        
        # Chờ status box hiển thị thông điệp thành công
        page.wait_for_selector("#status-box:has-text('thành công')", timeout=15000)
        
        # Kiểm tra các thông số đo lường hiệu năng
        metric_gen = page.locator("#metric-gen-ms").inner_text()
        assert "ms" in metric_gen
        
        metric_cache = page.locator("#metric-cache").inner_text()
        assert metric_cache in ["HIT", "MISS"]
        
        # Kiểm tra nguồn âm thanh audio player được cập nhật đường dẫn tĩnh
        audio_src = page.locator("#audio-player").get_attribute("src")
        assert audio_src is not None
        assert audio_src.endswith(".mp3") or audio_src.endswith(".wav")
        
        browser.close()

def test_stream_audio_via_ui(server_url):
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.goto(f"{server_url}/demo/")
        
        # Điền text đầu vào
        page.fill("#text-input", "Kiểm thử truyền luồng âm thanh trực tiếp từ trình duyệt")
        
        # Click nút Stream
        page.click("#btn-stream")

        # Phát native: <audio src> được gán thẳng URL stream (không còn blob).
        # Chờ src trỏ tới endpoint stream (tín hiệu sớm, không phụ thuộc autoplay/ended).
        page.wait_for_function(
            "document.getElementById('audio-player').src.includes('/tts/stream')",
            timeout=15000,
        )

        # Kiểm tra nhãn cache chuyển sang chế độ STREAM
        metric_cache = page.locator("#metric-cache").inner_text()
        assert metric_cache == "STREAM"

        # Nguồn audio player phải trỏ tới endpoint stream GET (phát dần native)
        audio_src = page.locator("#audio-player").get_attribute("src")
        assert audio_src is not None
        assert "/tts/stream" in audio_src

        browser.close()
