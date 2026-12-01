from __future__ import annotations

from fastapi.testclient import TestClient

from backend.main import app


def test_health_and_config_endpoints():
    with TestClient(app) as client:
        r = client.get("/api/health")
        assert r.status_code == 200
        body = r.json()
        assert body["status"] == "ok"

        cfg = client.get("/api/config")
        assert cfg.status_code == 200
        assert cfg.json()["gemini_model"] == "gemini-3.8-flash"

        models = client.get("/api/models")
        assert models.status_code == 200
        assert any(m["id"] == "gemini-3.8-flash" for m in models.json())

        probe = client.post("/api/test-ai")
        assert probe.status_code == 200
        assert probe.json()["ok"] is False


def test_simulator_switch_and_ask_coach():
    with TestClient(app) as client:
        patch = client.patch(
            "/api/config",
            json={"data_source": "simulator", "voice_enabled": False},
        )
        assert patch.status_code == 200
        assert patch.json()["data_source"] == "simulator"

        ans = client.post("/api/ask", json={"question": "Should I reset before Dragon?"})
        assert ans.status_code == 200
        callout = ans.json()
        assert callout["priority"] == "qa"
        assert len(callout["text"]) > 5

        with client.websocket_connect("/ws") as ws:
            init_msg = ws.receive_json()
            assert init_msg["type"] == "init"
            assert "config" in init_msg["payload"]
            assert "state" in init_msg["payload"]
