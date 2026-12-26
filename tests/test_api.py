"""End-to-end API & hardening tests (Phase 11)."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from orvik.api.app import create_app


def test_end_to_end_api_flow_and_core_constraints(tmp_path: Path):
    app = create_app(db_path=tmp_path / "api_e2e.db")
    client = TestClient(app)

    # 1. UI serves cleanly with zero CDN dependencies or fictional user
    home = client.get("/")
    assert home.status_code == 200
    assert "ORVIK Intelligence" in home.text
    assert "Henrik Lindqvist" not in home.text
    assert "cdn.tailwindcss.com" not in home.text
    assert "unpkg.com" not in home.text

    # 2. Health check starts empty (no fake preloaded data)
    h = client.get("/api/health").json()
    assert h["status"] == "ok" and h["companies"] == 0

    # 3. Add company + duplicate + CSV import
    r1 = client.post("/api/companies", json={
        "name": "Zephyr Labs",
        "website": "https://zephyr.io",
        "category": "software",
        "city": "Berlin",
        "country": "DE",
        "address": "12 Torstrasse",
        "phone": "+49 30 999888",
        "email": "hi@zephyr.io",
    })
    assert r1.status_code == 201
    cid = r1.json()["id"]

    csv_data = (
        "name,website,category,city,country,address\n"
        "Zephyr Lab,https://zephyr-alt.io,software,Berlin,DE,12 Torstrasse\n"
        "Solstice Energy,https://solstice.co.uk,energy,London,UK,5 Fleet St\n"
    ).encode("utf-8")
    imp = client.post("/api/import/csv", files={"file": ("sample.csv", csv_data, "text/csv")})
    assert imp.status_code == 200 and imp.json()["imported"] == 2

    # 4. Search, autocomplete, sorting, and profile
    listing = client.get("/api/companies?sort_by=quality_score&sort_dir=desc&algorithm=counting").json()
    assert listing["total"] == 3
    assert listing["sort_stats"]["algorithm"] == "counting"

    ac = client.get("/api/autocomplete?q=zeph").json()
    assert len(ac["items"]) >= 1

    prof = client.get(f"/api/companies/{cid}")
    assert prof.status_code == 200
    assert prof.json()["company"]["id"] == cid

    missing = client.get("/api/companies/cmp_doesnotexist")
    assert missing.status_code == 404
    assert "error" in missing.json()

    # 5. Relationships, duplicates, leads, benchmark, export
    rel = client.get(f"/api/relationships?center_id={cid}").json()
    assert rel["total_nodes"] == 3
    assert rel["total_edges"] >= 1

    dups = client.get("/api/quality/duplicates").json()
    assert len(dups["groups"]) == 1

    leads = client.get("/api/leads").json()
    assert leads["items"][0]["id"] == cid

    bench = client.get("/api/bench/sorting?run=true&sizes=50,120&distribution=random&repeats=2").json()
    assert len(bench["results"]) == 18  # 9 algos * 2 sizes

    exp_csv = client.get("/api/export?format=csv")
    assert exp_csv.status_code == 200 and "Zephyr Labs" in exp_csv.text

    exp_json = client.get("/api/export?format=json")
    assert exp_json.status_code == 200 and len(exp_json.json()) == 3

    # 6. Core package must NEVER import fastapi or sqlite3
    core_dir = Path(__file__).resolve().parent.parent / "orvik" / "core"
    for py_file in core_dir.glob("*.py"):
        src = py_file.read_text(encoding="utf-8")
        assert "import fastapi" not in src and "from fastapi" not in src
        assert "import sqlite3" not in src and "from sqlite3" not in src

    app.state.platform.close()
