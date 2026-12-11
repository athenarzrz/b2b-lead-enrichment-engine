from pathlib import Path

from fastapi.testclient import TestClient

from lead_enrichment.config import get_settings
from lead_enrichment.web import app


def test_web_v2_endpoints_and_crud(tmp_path: Path, monkeypatch) -> None:
    db_path = tmp_path / "web_v2.db"
    monkeypatch.setenv("LEAD_DB_PATH", str(db_path))
    get_settings.cache_clear()

    client = TestClient(app)

    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["version"] == "0.2.0"

    enrich = client.post("/api/webhook/enrich", json={"urls": [], "demo": True})
    assert enrich.status_code == 200
    body = enrich.json()
    assert body["mode"] == "demo"
    assert body["succeeded"] >= 8
    assert body["high_icp_count"] >= 2

    stats = client.get("/api/stats")
    assert stats.status_code == 200
    assert stats.json()["total_leads"] >= 8
    assert stats.json()["total_runs"] == 1

    runs = client.get("/api/runs")
    assert runs.status_code == 200
    assert len(runs.json()) == 1

    leads = client.get("/api/leads", params={"min_score": 75, "mx_only": True})
    assert leads.status_code == 200
    items = leads.json()
    assert len(items) >= 2
    assert all(i["icp_score"] >= 75 and i["mx_valid"] is True for i in items)

    detail = client.get("/api/leads/northstarrevops.co")
    assert detail.status_code == 200
    assert detail.json()["cold_email"]["subject"]

    deleted = client.delete("/api/leads/localbakerydemo.org")
    assert deleted.status_code == 200
    assert client.get("/api/leads/localbakerydemo.org").status_code == 404

    csv_resp = client.get("/api/export/csv")
    assert csv_resp.status_code == 200
    assert "cold_email_subject" in csv_resp.text

    dash = client.get("/")
    assert dash.status_code == 200
    assert "Live Niche Discovery" in dash.text
