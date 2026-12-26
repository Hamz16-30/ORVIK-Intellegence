"""Phase 11 hardening, SQLite purity, UI hygiene, and 15k/30k scale tests."""

from __future__ import annotations

import re
from pathlib import Path

from fastapi.testclient import TestClient

from orvik.api.app import create_app
from orvik.core.search import QueryEngine
from orvik.core.sorting import counting_sort


def _make_records(n: int) -> list[dict]:
    countries = ("DE", "UK", "FR", "NL", "PK")
    cats = ("software", "logistics", "clinic", "cafe", "retail")
    return [
        {
            "id": f"cmp_{i:06d}",
            "name": f"Entity {i}",
            "domain": f"entity-{i}.example",
            "category": cats[i % len(cats)],
            "city": "City",
            "country": countries[i % len(countries)],
            "quality_score": i % 101,
            "lead_score": (i * 3) % 101,
            "lead_stage": "New",
            "deleted": 0,
            "merged_into": "",
        }
        for i in range(n)
    ]


def test_scale_15k_and_30k_query_range_and_sort():
    for n in (15_000, 30_000):
        recs = _make_records(n)
        qe = QueryEngine()
        qe.rebuild(recs)
        assert len(qe.query()) == n

        # AVL range query must equal brute-force count
        hi = qe.query(min_quality=90, max_quality=100)
        expected = sum(1 for r in recs if 90 <= r["quality_score"] <= 100)
        assert len(hi) == expected

        # Counting sort on integer quality score must be non-decreasing
        sorted_hi, _ = counting_sort(hi, key=lambda r: r["quality_score"])
        assert sorted_hi[0]["quality_score"] == 90
        assert sorted_hi[-1]["quality_score"] == 100

        # Pagination slice check
        page = qe.paginate(sorted_hi, page=2, page_size=50)
        assert len(page["items"]) == 50
        assert page["total"] == expected


def test_sqlite_repository_has_no_sql_shortcuts():
    import ast

    db_py = Path(__file__).resolve().parent.parent / "orvik" / "storage" / "database.py"
    tree = ast.parse(db_py.read_text(encoding="utf-8"))
    sql_chunks: list[str] = []
    for node in ast.walk(tree):
        # Inspect string constants inside calls to execute/executemany/executescript
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            if node.func.attr in ("execute", "executemany", "executescript"):
                for arg in node.args:
                    if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                        sql_chunks.append(arg.value)
                    elif isinstance(arg, ast.JoinedStr):
                        for part in arg.values:
                            if isinstance(part, ast.Constant) and isinstance(part.value, str):
                                sql_chunks.append(part.value)
    sql_text = "\n".join(sql_chunks)
    for forbidden in ("ORDER BY", "GROUP BY", " JOIN ", " LIKE "):
        assert forbidden not in sql_text.upper(), f"Forbidden SQL keyword found: {forbidden}"
    # Only WHERE allowed is primary key delete
    where_matches = re.findall(r"WHERE\s+([A-Za-z_]+\s*=\s*\?)", sql_text, re.I)
    assert all(m.strip().lower().startswith("id") for m in where_matches)


def test_web_folder_has_no_sample_data_or_external_cdns():
    web_dir = Path(__file__).resolve().parent.parent / "orvik" / "web"
    banned = ["Henrik Lindqvist", "Krono Systems", "cdn.tailwindcss.com", "fonts.googleapis.com", "unpkg.com"]
    for p in web_dir.rglob("*"):
        if p.is_file() and p.suffix in (".html", ".js", ".css"):
            txt = p.read_text(encoding="utf-8")
            for token in banned:
                assert token not in txt, f"Found banned token {token!r} in {p.name}"


def test_extended_endpoints_campaigns_collections_undos_analyzer(tmp_path: Path):
    app = create_app(db_path=tmp_path / "ext.db")
    client = TestClient(app)

    # Campaigns
    r = client.post("/api/campaigns", json={"name": "DE Robotics", "target_country": "DE", "target_category": "robotics"})
    assert r.status_code == 201
    camps = client.get("/api/campaigns").json()["items"]
    assert len(camps) == 1 and camps[0]["name"] == "DE Robotics"

    # Saved collections
    c = client.post("/api/collections", json={"name": "Top Leads", "company_ids": ["cmp_1"], "query": {"country": "DE"}})
    assert c.status_code == 200
    assert len(client.get("/api/collections").json()["items"]) == 1

    # Merge undo list endpoint
    assert client.get("/api/quality/undos").json()["items"] == []

    # Website analyzer endpoint
    az = client.get("/api/analyzer/links").json()
    assert az["node_count"] == 0 and az["edge_count"] == 0

    app.state.platform.close()
