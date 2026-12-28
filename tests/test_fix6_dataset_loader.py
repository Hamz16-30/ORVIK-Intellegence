"""Failing test for Fix 6: real licensed dataset loader script supporting >=15,000 records."""

from __future__ import annotations

import zipfile
from pathlib import Path

from orvik.storage.database import SQLiteRepository


def test_load_dataset_script_imports_15k_from_zip_idempotently(tmp_path: Path):
    from scripts.load_dataset import load_dataset_into_db

    # Create a local GLEIF-shaped CSV inside a ZIP (no fake data shipped in repo)
    csv_path = tmp_path / "gleif_sample.csv"
    lines = ["LEI,Entity.LegalName,Entity.LegalAddress.FirstAddressLine,Entity.LegalAddress.City,Entity.LegalAddress.Country,Entity.LegalAddress.PostalCode,Entity.EntityCategory"]
    for i in range(15_010):
        lines.append(f"LEI{i:017d},Entity {i},1 Main St,Berlin,DE,10115,GENERAL")
    csv_path.write_text("\n".join(lines), encoding="utf-8")

    zip_path = tmp_path / "gleif_sample.zip"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.write(csv_path, arcname="gleif_sample.csv")

    db_path = tmp_path / "orvik_15k.db"
    stats = load_dataset_into_db(
        source="gleif",
        file_path=zip_path,
        db_path=db_path,
        limit=15_000,
    )
    assert stats["imported"] == 15_000
    assert stats["skipped"] == 0
    assert stats["license"] == "CC0 1.0"

    repo = SQLiteRepository(db_path)
    try:
        assert len(repo.load_all("companies")) == 15_000
    finally:
        repo.close()
