"""Failing test for Fix 1: selected sorting algorithm must actually run, with visible cap on slow ones."""

from __future__ import annotations

from pathlib import Path

from orvik.services.platform import OrvikPlatform


def _populate(plat: OrvikPlatform, count: int) -> None:
    recs = []
    for i in range(count):
        recs.append({
            "name": f"Company {count - i:05d}",
            "website": f"https://c{i}.example",
            "category": "software",
            "city": "Berlin",
            "country": "DE",
        })
    csv_lines = ["name,website,category,city,country"]
    for r in recs:
        csv_lines.append(f"{r['name']},{r['website']},{r['category']},{r['city']},{r['country']}")
    plat.import_csv_bytes("\n".join(csv_lines).encode("utf-8"), source_name="test")


def test_selected_comparison_algorithm_actually_runs(tmp_path: Path):
    plat = OrvikPlatform(db_path=tmp_path / "sort_sel.db")
    try:
        _populate(plat, 40)
        for algo in ("bubble", "selection", "insertion", "shell", "merge", "quick", "heap"):
            res = plat.list_companies(sort_by="name", sort_dir="asc", algorithm=algo, page=1, page_size=40)
            names = [r["name"] for r in res["items"]]
            assert names == sorted(names), f"{algo} did not sort ascending"
            assert res["sort_stats"]["algorithm"] == algo, f"Expected {algo}, got {res['sort_stats']['algorithm']}"
            assert res["sort_stats"]["capped"] is False
    finally:
        plat.close()


def test_slow_algorithm_is_capped_with_visible_message(tmp_path: Path):
    plat = OrvikPlatform(db_path=tmp_path / "sort_cap.db")
    try:
        _populate(plat, 2005)
        for algo in ("bubble", "selection", "insertion"):
            res = plat.list_companies(sort_by="name", sort_dir="asc", algorithm=algo, page=1, page_size=25)
            names = [r["name"] for r in res["items"]]
            assert names == sorted(names)
            stats = res["sort_stats"]
            assert stats["capped"] is True
            assert stats["algorithm"] == "merge"
            assert algo in stats["note"].lower()
            assert "capped" in stats["note"].lower()
    finally:
        plat.close()


def test_integer_only_algorithm_on_text_field_reports_fallback(tmp_path: Path):
    plat = OrvikPlatform(db_path=tmp_path / "sort_fallback.db")
    try:
        _populate(plat, 20)
        for algo in ("counting", "radix"):
            res = plat.list_companies(sort_by="name", sort_dir="asc", algorithm=algo, page=1, page_size=20)
            names = [r["name"] for r in res["items"]]
            assert names == sorted(names)
            stats = res["sort_stats"]
            assert stats["capped"] is True
            assert stats["algorithm"] == "merge"
            assert stats["note"] != ""
    finally:
        plat.close()
