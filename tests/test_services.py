"""Tests for Phases 7, 8, and 10 service orchestrator."""

from __future__ import annotations

from pathlib import Path

from orvik.services.platform import OrvikPlatform


def test_dedup_merge_undo_leads_graph_scheduler_export(tmp_path: Path):
    plat = OrvikPlatform(db_path=tmp_path / "srv.db")
    try:
        a = plat.add_company({
            "name": "Northwind Robotics",
            "website": "https://northwind-a.io",
            "city": "Berlin",
            "country": "DE",
            "address": "10 Alexanderplatz",
            "postcode": "10178",
            "category": "robotics",
            "phone": "+49 30 5550101",
            "email": "hello@northwind-a.io",
            "brand": "Northwind",
        })
        b = plat.add_company({
            "name": "Northwind Robotic",
            "website": "https://northwind-b.io",
            "city": "Berlin",
            "country": "DE",
            "address": "10 Alexanderplatz",
            "postcode": "10178",
            "category": "robotics",
            "brand": "Northwind",
        })
        c = plat.add_company({
            "name": "=CMD|' /C calc'!A0",
            "website": "https://formula.example",
            "city": "London",
            "country": "UK",
            "category": "software",
        })

        # Duplicates via Union-Find + Levenshtein
        dups = plat.find_duplicates(max_edit_distance=2)
        assert len(dups) == 1
        member_ids = {m["id"] for m in dups[0]["members"]}
        assert member_ids == {a["id"], b["id"]}

        # Merge + undo
        merged_res = plat.merge_companies(a["id"], b["id"])
        assert plat.list_companies()["total"] == 2
        plat.undo_merge(merged_res["undo_id"])
        assert plat.list_companies()["total"] == 3

        # Leads ranked by BinaryHeap
        ranked = plat.list_leads_ranked()
        assert ranked[0]["id"] == a["id"]
        assert ranked[0]["lead_score"] >= ranked[1]["lead_score"]

        # Evidence-labeled relationship graph
        plat.rebuild_evidence_graph()
        rel = plat.get_relationship_view(center_id=a["id"], target_id=b["id"])
        assert rel["path"] == [a["id"], b["id"]]
        assert any(e["edge_type"] in ("same_address", "same_brand") for e in rel["edges"])

        # Scheduler persisted via min-heap
        s1 = plat.add_schedule("Hourly Check", "https://example.com", interval_seconds=3600, priority=5)
        s2 = plat.add_schedule("Quick Check", "https://example.com", interval_seconds=60, priority=1)
        ordered = plat.list_schedules()
        assert ordered[0]["id"] == s2["id"] and ordered[1]["id"] == s1["id"]

        # Dashboard aggregates & formula-neutralized CSV export
        stats = plat.dashboard_stats()
        assert stats["total_companies"] == 3
        csv_out = plat.export_companies_csv([c])
        assert "'=CMD|" in csv_out

        # Timeline LinkedList recorded events
        events = plat.list_timeline(limit=10)
        assert len(events) >= 5
    finally:
        plat.close()
