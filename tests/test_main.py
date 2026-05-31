import pytest
from fastapi.testclient import TestClient
from app.main import app, cache

@pytest.fixture(autouse=True)
def mock_app_db(tmp_path, monkeypatch):
    test_db = tmp_path / "test_main_cache.db"
    monkeypatch.setattr(cache, "db_path", str(test_db))
    cache._init_db()

def test_healthz():
    with TestClient(app) as client:
        response = client.get("/healthz")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "healthy"
        assert "engine_mode" in data

def test_stats():
    with TestClient(app) as client:
        response = client.get("/stats")
        assert response.status_code == 200
        data = response.json()
        assert "total_requests" in data
        assert "hits" in data

def test_generate_tts():
    with TestClient(app) as client:
        payload = {
            "text": "Chào bạn, đây là kiểm thử sinh âm thanh.",
            "voice_id": "default",
            "speed": 1.0,
            "pitch": 1.0,
            "output_format": "mp3"
        }
        response = client.post("/tts", json=payload)
        assert response.status_code == 200
        data = response.json()
        assert "audio_url" in data
        assert data["cache_hit"] is False
        
        response_hit = client.post("/tts", json=payload)
        assert response_hit.status_code == 200
        data_hit = response_hit.json()
        assert data_hit["cache_hit"] is True

def test_stream_tts():
    with TestClient(app) as client:
        payload = {
            "text": "Kiểm tra stream trực tiếp.",
            "voice_id": "default",
            "speed": 1.0,
            "pitch": 1.0,
            "output_format": "mp3"
        }
        response = client.post("/tts/stream", json=payload)
        assert response.status_code == 200
        content = response.content
        assert len(content) > 0

def test_generate_tts_wav():
    with TestClient(app) as client:
        payload = {
            "text": "Chào bạn, đây là kiểm thử WAV.",
            "voice_id": "default",
            "speed": 1.0,
            "pitch": 1.0,
            "output_format": "wav"
        }
        response = client.post("/tts", json=payload)
        assert response.status_code == 200
        data = response.json()
        assert "audio_url" in data
        assert data["audio_url"].endswith(".wav")

def test_empty_text_guard(monkeypatch):
    import app.main as app_module
    # Mock process_text_to_chunks to return empty list
    monkeypatch.setattr(app_module, "process_text_to_chunks", lambda text, **kwargs: [])
    
    with TestClient(app) as client:
        payload = {
            "text": "Valid text but mock empty",
            "voice_id": "default",
            "speed": 1.0,
            "pitch": 1.0,
            "output_format": "mp3"
        }
        response1 = client.post("/tts", json=payload)
        assert response1.status_code == 400
        assert "không hợp lệ" in response1.json()["detail"]

        response2 = client.post("/tts/stream", json=payload)
        assert response2.status_code == 400
        assert "không hợp lệ" in response2.json()["detail"]

def test_not_ready_endpoints(monkeypatch):
    from app.main import engine
    monkeypatch.setattr(engine, "not_ready", True)
    with TestClient(app) as client:
        payload = {
            "text": "Kiểm thử not ready.",
            "voice_id": "default",
            "speed": 1.0,
            "pitch": 1.0,
            "output_format": "mp3"
        }
        resp_tts = client.post("/tts", json=payload)
        assert resp_tts.status_code == 503
        assert "chưa sẵn sàng" in resp_tts.json()["detail"]

        resp_stream = client.post("/tts/stream", json=payload)
        assert resp_stream.status_code == 503
        assert "chưa sẵn sàng" in resp_stream.json()["detail"]

        resp_healthz = client.get("/healthz")
        assert resp_healthz.status_code == 503
        assert "NOT_READY" in resp_healthz.json()["detail"]
