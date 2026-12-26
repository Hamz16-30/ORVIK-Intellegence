"""Tests for Phase 3 SQLite persistence and CSV ingestion."""

from __future__ import annotations

from pathlib import Path

from orvik.storage.database import SQLiteRepository
from orvik.storage.ingest import parse_csv_bytes


def test_csv_bad_encoding_missing_fields_and_idempotent_reimport(tmp_path: Path):
    db_file = tmp_path / "orvik_test.db"
    csv_text = (
        "name,website,city,country,phone,email,category\n"
        "Café Müller GmbH,https://www.cafe-muller.de,Berlin,Germany,+49 30 123456,info@cafe-muller.de,cafe\n"
        ",https://missing-name.example,London,UK,,,\n"
        "Acme Robotics,acme.io,Munich,Germany,555-0199,hi@acme.io,robotics\n"
        "Acme Robotics Ltd,http://www.acme.io/,Munich,Germany,555-0199,hi@acme.io,robotics\n"
    )
    # Test cp1252 encoding
    raw = csv_text.encode("cp1252")
    records, skipped = parse_csv_bytes(raw)
    assert skipped == 1
    assert len(records) == 2  # Both Acme rows normalize to same domain ID

    repo = SQLiteRepository(db_file)
    repo.upsert_many("companies", records)
    repo.upsert_many("companies", records)  # Re-import must create no duplicates
    loaded = repo.load_all("companies")
    assert len(loaded) == 2
    repo.close()

    # Restart recovery
    repo2 = SQLiteRepository(db_file)
    loaded2 = repo2.load_all("companies")
    assert len(loaded2) == 2
    names = {r["name"] for r in loaded2}
    assert "Café Müller GmbH" in names
    repo2.delete_by_id("companies", loaded2[0]["id"])
    assert len(repo2.load_all("companies")) == 1
    repo2.close()
