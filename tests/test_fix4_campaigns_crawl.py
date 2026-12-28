"""Failing test for Fix 4: campaigns must run real crawls and report their results."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from orvik.api.app import create_app


def test_campaign_runs_crawl_and_shows_results(tmp_path: Path):
    app = create_app(db_path=tmp_path / "camp_fix4.db")
    client = TestClient(app)
    try:
        r = client.post("/api/campaigns", json={
            "name": "Example Discovery",
            "target_category": "software",
            "target_country": "DE",
            "seed_url": "https://example.com",
        })
        assert r.status_code == 201
        cid = r.json()["id"]

        run_res = client.post(f"/api/campaigns/{cid}/run", json={
            "seed_url": "https://example.com",
            "mode": "bfs",
            "max_depth": 0,
            "max_pages": 1,
        })
        assert run_res.status_code == 200
        job = run_res.json()["job"]
        assert job["seed_url"] == "https://example.com"

        res = client.get(f"/api/campaigns/{cid}/results")
        assert res.status_code == 200
        body = res.json()
        assert body["campaign"]["id"] == cid
        assert len(body["jobs"]) == 1
        assert body["jobs"][0]["id"] == job["id"]
        assert "pages_fetched" in body["summary"]
    finally:
        app.state.platform.close()
