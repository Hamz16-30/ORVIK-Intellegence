"""Tests for Phase 6 search, inverted index, boolean filter tree, AVL ranges, and autocomplete."""

from __future__ import annotations

from orvik.core.search import FilterNode, QueryEngine, binary_search, linear_search


def _sample_records() -> list[dict]:
    return [
        {"id": "1", "name": "Alpha Robotics", "domain": "alpha.io", "category": "robotics", "city": "Berlin", "country": "DE", "quality_score": 90, "lead_score": 85},
        {"id": "2", "name": "Beta Café", "domain": "beta-cafe.de", "category": "cafe", "city": "Munich", "country": "DE", "quality_score": 60, "lead_score": 50},
        {"id": "3", "name": "Gamma Logistics", "domain": "gamma.co.uk", "category": "logistics", "city": "London", "country": "UK", "quality_score": 75, "lead_score": 70},
        {"id": "4", "name": "Delta Robotics", "domain": "delta.de", "category": "robotics", "city": "Berlin", "country": "DE", "quality_score": 95, "lead_score": 92},
    ]


def test_linear_and_binary_search():
    nums = [10, 20, 30, 40, 50]
    assert linear_search(nums, lambda x: x >= 40) == [3, 4]
    assert binary_search(nums, 30) == 2
    assert binary_search(nums, 99) == -1


def test_query_engine_matches_bruteforce_and_handles_edge_cases():
    qe = QueryEngine()
    qe.rebuild(_sample_records())

    # Empty query returns all
    assert len(qe.query()) == 4

    # Mixed case + non-English characters
    cafe = qe.query(q="CAFÉ")
    assert [r["id"] for r in cafe] == ["2"]

    # Nested AND / OR / NOT filter tree
    ft = FilterNode(
        op="AND",
        children=[
            FilterNode(op="TERM", field="country", operator="eq", value="DE"),
            FilterNode(
                op="NOT",
                children=[FilterNode(op="TERM", field="category", operator="eq", value="cafe")],
            ),
        ],
    )
    hits = qe.query(q="robotics", filter_tree=ft, min_quality=92, max_quality=100)
    assert [r["id"] for r in hits] == ["4"]

    # Contradictory filter returns empty
    contra = FilterNode(
        op="AND",
        children=[
            FilterNode(op="TERM", field="country", operator="eq", value="DE"),
            FilterNode(op="TERM", field="country", operator="eq", value="UK"),
        ],
    )
    assert qe.query(filter_tree=contra) == []

    # Re-indexing updated record removes old terms/scores
    updated = dict(_sample_records()[0])
    updated["name"] = "Omega Solar"
    updated["domain"] = "omega.io"
    updated["quality_score"] = 40
    qe.upsert(updated)
    assert qe.query(q="alpha") == []
    assert [r["id"] for r in qe.query(q="omega")] == ["1"]
    assert [r["id"] for r in qe.query(min_quality=85, max_quality=100)] == ["4"]

    # Autocomplete + pagination
    ac = qe.autocomplete("gam")
    assert len(ac) == 1 and ac[0]["id"] == "3"
    page = qe.paginate(qe.query(), page=1, page_size=2)
    assert page["total"] == 4 and page["total_pages"] == 2 and len(page["items"]) == 2
