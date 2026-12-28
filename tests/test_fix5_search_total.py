"""Failing test for Fix 5: global_search 'all' count must not double-count companies with domains."""

from __future__ import annotations

from pathlib import Path

from orvik.services.platform import OrvikPlatform


def test_global_search_all_count_matches_unique_results(tmp_path: Path):
    plat = OrvikPlatform(db_path=tmp_path / "search_fix5.db")
    try:
        plat.add_company({"name": "Alpha", "website": "https://alpha.io", "country": "DE"})
        plat.add_company({"name": "Beta", "website": "https://beta.io", "country": "DE"})
        plat.add_company({"name": "Gamma", "country": "DE"})

        res = plat.global_search(entity="all")
        assert res["counts"]["companies"] == 3
        assert res["counts"]["domains"] == 2
        assert res["counts"]["all"] == len(res["items"]) == 3
    finally:
        plat.close()
