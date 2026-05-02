import pytest
from contextlib import contextmanager
from fastapi.testclient import TestClient

from src.storage.db import init_db, get_session
from src.models.orm import OwnerReview, ReviewTag


@pytest.fixture
def db_url(tmp_path):
    return f"sqlite:///{tmp_path}/test.db"


@pytest.fixture
def client(db_url):
    init_db(db_url)
    from main import app
    with TestClient(app) as c:
        yield c


@contextmanager
def _session():
    """Yield a session from the same factory used by session_scope()."""
    s = get_session()
    try:
        yield s
    finally:
        s.close()


def _seed_review(session, review_id="r001", model_id="m001",
                 best="空间大", worst="噪音大"):
    r = OwnerReview(
        review_id=review_id, owner_id="车主A",
        model_full_name="比亚迪 元UP 2025款", model_id=model_id,
        best_review_text=best, worst_review_text=worst,
    )
    session.add(r)
    session.commit()
    return r


def _seed_tag(session, review_id, tag_name, sentiment, model_id="m001", confidence=0.9):
    t = ReviewTag(
        review_id=review_id, owner_id="车主A",
        model_full_name="比亚迪 元UP 2025款", model_id=model_id,
        tag_name=tag_name, sentiment=sentiment, confidence=confidence,
    )
    session.add(t)
    session.commit()
    return t


class TestHealth:
    def test_health_ok(self, client):
        resp = client.get("/health")
        assert resp.status_code == 200
        assert resp.json()["status"] == "ok"


class TestFetchTrigger:
    def test_trigger_returns_task_id(self, client):
        resp = client.post("/api/v1/reviews/fetch", json={
            "input": "https://www.autohome.com.cn/123/", "max_pages": 1
        })
        assert resp.status_code == 200
        data = resp.json()
        assert "task_id" in data
        assert len(data["task_id"]) == 8

    def test_fetch_status_returns(self, client):
        resp = client.post("/api/v1/reviews/fetch", json={"input": "元UP"})
        task_id = resp.json()["task_id"]

        status_resp = client.get(f"/api/v1/reviews/fetch/{task_id}/status")
        assert status_resp.status_code == 200
        assert status_resp.json()["status"] in ("pending", "running", "failed")

    def test_fetch_status_404(self, client):
        resp = client.get("/api/v1/reviews/fetch/nonexist/status")
        assert resp.status_code == 404


class TestListReviews:
    def test_empty_model(self, client):
        resp = client.get("/api/v1/models/m001/reviews")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] == 0
        assert data["reviews"] == []

    def test_with_reviews(self, client):
        with _session() as session:
            _seed_review(session, model_id="m002")
            _seed_tag(session, "r001", "空间", "pro", model_id="m002")
            _seed_tag(session, "r001", "噪音", "con", model_id="m002")

        resp = client.get("/api/v1/models/m002/reviews")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] == 1
        assert len(data["reviews"]) == 1
        assert len(data["reviews"][0]["tags"]) == 2

    def test_pagination(self, client):
        with _session() as session:
            for i in range(5):
                _seed_review(session, review_id=f"r{i:03d}", model_id="m003")

        resp = client.get("/api/v1/models/m003/reviews?page=1&page_size=2")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] == 5
        assert len(data["reviews"]) == 2
        assert data["page"] == 1
        assert data["page_size"] == 2


class TestAnalysis:
    def test_analysis_empty(self, client):
        resp = client.get("/api/v1/models/m004/reviews/analysis")
        assert resp.status_code == 200
        data = resp.json()
        assert data["review_count"] == 0
        assert data["insufficient_data"] is True
        assert data["top_pros"] == []
        assert data["top_cons"] == []

    def test_analysis_with_data(self, client):
        with _session() as session:
            for i in range(5):
                rid = f"a{i:03d}"
                _seed_review(session, review_id=rid, model_id="m005")
                _seed_tag(session, rid, "空间大", "pro", model_id="m005")
                _seed_tag(session, rid, "油耗低", "pro", model_id="m005")
                _seed_tag(session, rid, "噪音大", "con", model_id="m005")

        resp = client.get("/api/v1/models/m005/reviews/analysis?top_n=5")
        assert resp.status_code == 200
        data = resp.json()
        assert data["review_count"] == 5
        assert data["insufficient_data"] is False
        assert len(data["top_pros"]) == 2
        assert len(data["top_cons"]) == 1
        assert data["top_pros"][0]["tag"] in ("空间大", "油耗低")
        assert data["top_cons"][0]["tag"] == "噪音大"


class TestVisualization:
    def test_viz_endpoint(self, client):
        with _session() as session:
            for i in range(6):
                rid = f"v{i:03d}"
                _seed_review(session, review_id=rid, model_id="m006",
                             best="空间大 油耗低 外观漂亮",
                             worst="噪音大 减震硬")
                _seed_tag(session, rid, "空间", "pro", model_id="m006")
                _seed_tag(session, rid, "油耗", "pro", model_id="m006")
                _seed_tag(session, rid, "噪音", "con", model_id="m006")

        resp = client.get("/api/v1/models/m006/reviews/visualization")
        assert resp.status_code == 200
        data = resp.json()
        assert data["model_id"] == "m006"
        assert data["review_count"] == 6
        assert data["insufficient_data"] is False
        assert "bar_chart" in data
        assert "pro_wordcloud_b64" in data
        assert "con_wordcloud_b64" in data


class TestDashboard:
    def test_dashboard_page(self, client):
        with _session() as session:
            for i in range(6):
                rid = f"d{i:03d}"
                _seed_review(session, review_id=rid, model_id="m007",
                             best="空间宽敞 动力充沛", worst="噪音偏大 油耗偏高")
                _seed_tag(session, rid, "空间", "pro", model_id="m007")
                _seed_tag(session, rid, "噪音", "con", model_id="m007")

        resp = client.get("/dashboard/m007")
        assert resp.status_code == 200
        assert "text/html" in resp.headers["content-type"]

    def test_dashboard_insufficient(self, client):
        resp = client.get("/dashboard/m008")
        assert resp.status_code == 200
        assert "数据不足" in resp.text
