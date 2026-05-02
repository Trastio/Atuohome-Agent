import pytest
from fastapi.testclient import TestClient
from unittest.mock import AsyncMock, patch
from main import app


@pytest.fixture
def client(tmp_path):
    from src.storage.db import init_db
    db_path = tmp_path / "test_int.db"
    init_db(f"sqlite:///{db_path}")
    with TestClient(app) as c:
        yield c
    import src.storage.db as db_mod
    if db_mod._engine:
        db_mod._engine.dispose()
        db_mod._engine = None
        db_mod._SessionLocal = None


class TestHealthAndSessions:
    def test_health(self, client):
        resp = client.get("/health")
        assert resp.status_code == 200
        assert resp.json()["status"] == "ok"

    def test_create_session(self, client):
        resp = client.post("/chat/sessions", json={"mode": "chat"})
        assert resp.status_code == 200
        data = resp.json()
        assert "session_id" in data

    def test_get_session_404(self, client):
        resp = client.get("/chat/sessions/nonexistent")
        assert resp.status_code == 404


class TestTasks:
    def test_submit_and_query_task(self, client):
        resp = client.post("/tasks/submit", json={"task_type": "fetch_reviews", "params": {"series_id": "56321"}})
        assert resp.status_code == 200
        task_id = resp.json()["task_id"]

        resp2 = client.get(f"/tasks/{task_id}")
        assert resp2.status_code == 200
        assert resp2.json()["status"] == "pending"
