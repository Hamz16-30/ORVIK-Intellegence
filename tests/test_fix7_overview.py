"""Failing test for Fix 7: Overview stats and UI must match Stitch layout using only real data."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from orvik.api.app import create_app


def test_overview_stats_provide_all_stitch_kpis_and_real_distributions(tmp_path: Path):
    app = create_app(db_path=tmp_path / "overview_fix7.db")
    client = TestClient(app)
    try:
        client.post("/api/companies", json={
            "name": "Acme Robotics",
            "website": "https://acme.io",
            "category": "robotics",
            "country": "DE",
            "lead_stage": "Qualified",
        })
        client.post("/api/companies", json={
            "name": "Beta Logistics",
            "website": "https://beta.co.uk",
            "category": "logistics",
            "country": "UK",
            "lead_stage": "New",
        })
        client.post("/api/campaigns", json={
            "name": "DE Robotics",
            "target_category": "robotics",
            "target_country": "DE",
        })

        stats = client.get("/api/stats").json()
        # All 5 Stitch KPIs must be present and computed from real data
        assert stats["total_companies"] == 2
        assert stats["active_campaigns"] == 1
        assert stats["qualified_leads"] == 1
        assert stats["successful_crawls"] == 0
        assert isinstance(stats["avg_quality"], (int, float))
        assert len(stats["by_category"]) == 2
        assert len(stats["by_country"]) == 2
        assert "recent_campaigns" in stats
        assert "recent_events" in stats
    finally:
        app.state.platform.close()
