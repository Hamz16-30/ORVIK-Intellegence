"""Load a real, licensed public dataset (>=15,000 records) into ORVIK Intelligence SQLite storage.

Supported sources & licenses:
  - gleif            : GLEIF Golden Copy CSV/ZIP (CC0 1.0)
  - companies-house  : UK Companies House Basic Company Data CSV/ZIP (OGL v3.0)
  - osm              : OpenStreetMap Overpass API (ODbL 1.0, © OpenStreetMap contributors)
  - csv              : Any local CSV or ZIP containing a CSV

Usage examples:
  python scripts/load_dataset.py --source gleif --file path/to/gleif.zip --limit 15000
  python scripts/load_dataset.py --source companies-house --file path/to/BasicCompanyData.zip --limit 20000
  python scripts/load_dataset.py --source osm --limit 15000
"""

from __future__ import annotations

import argparse
import csv
import io
import sys
import zipfile
from pathlib import Path
from typing import Any, Iterator

# Ensure repo root is on sys.path when executed directly as a script
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from orvik.services.osm import fetch_osm_businesses
from orvik.storage.database import SQLiteRepository
from orvik.storage.ingest import normalize_company_record

SOURCE_META: dict[str, dict[str, str]] = {
    "gleif": {
        "license": "CC0 1.0",
        "attribution": "Global Legal Entity Identifier Foundation (GLEIF) Golden Copy",
        "default_source_name": "gleif_golden_copy",
    },
    "companies-house": {
        "license": "OGL v3.0",
        "attribution": "Contains public sector information licensed under the Open Government Licence v3.0 (UK Companies House)",
        "default_source_name": "uk_companies_house",
    },
    "osm": {
        "license": "ODbL 1.0",
        "attribution": "© OpenStreetMap contributors",
        "default_source_name": "openstreetmap",
    },
    "csv": {
        "license": "User-supplied",
        "attribution": "Local CSV file",
        "default_source_name": "csv_import",
    },
}


def _iter_csv_rows(path: Path) -> Iterator[dict[str, Any]]:
    """Stream rows from a .csv or .zip containing a .csv without loading multi-GB files into RAM."""
    if path.suffix.lower() == ".zip":
        with zipfile.ZipFile(path, "r") as zf:
            csv_names = [n for n in zf.namelist() if n.lower().endswith(".csv")]
            if not csv_names:
                raise ValueError(f"No CSV file found inside archive: {path}")
            with zf.open(csv_names[0], "r") as bin_fh:
                text_fh = io.TextIOWrapper(bin_fh, encoding="utf-8-sig", errors="replace", newline="")
                yield from csv.DictReader(text_fh)
    else:
        with path.open("r", encoding="utf-8-sig", errors="replace", newline="") as fh:
            yield from csv.DictReader(fh)


def load_dataset_into_db(
    source: str,
    db_path: str | Path = "data/orvik.db",
    file_path: str | Path | None = None,
    limit: int = 15_000,
    batch_size: int = 1000,
) -> dict[str, Any]:
    src = source.strip().lower()
    if src not in SOURCE_META:
        raise ValueError(f"Unsupported source '{source}'. Choose from: {', '.join(SOURCE_META)}")
    meta = SOURCE_META[src]
    repo = SQLiteRepository(db_path)
    imported = 0
    skipped = 0

    try:
        if src == "osm":
            # Tile major European & UK city bounding boxes (Overpass ODbL 1.0)
            bboxes = [
                (52.45, 13.30, 52.58, 13.50),  # Berlin center
                (51.48, -0.18, 51.55, -0.05),  # London center
                (48.82, 2.28, 48.89, 2.40),    # Paris center
                (52.34, 4.85, 52.40, 4.95),    # Amsterdam center
                (48.10, 11.50, 48.18, 11.65),  # Munich center
            ]
            for bbox in bboxes:
                if imported >= limit:
                    break
                remaining = limit - imported
                chunk = fetch_osm_businesses(bbox=bbox, limit=min(2000, remaining))
                if chunk:
                    repo.upsert_many("companies", chunk)
                    imported += len(chunk)
        else:
            if not file_path:
                raise ValueError(f"--file is required for source '{src}'.")
            path = Path(file_path)
            if not path.exists():
                raise FileNotFoundError(f"Dataset file not found: {path}")

            batch: list[dict[str, Any]] = []
            for row in _iter_csv_rows(path):
                if imported >= limit:
                    break
                rec = normalize_company_record(row, default_source=meta["default_source_name"])
                if rec is None:
                    skipped += 1
                    continue
                batch.append(rec)
                imported += 1
                if len(batch) >= batch_size:
                    repo.upsert_many("companies", batch)
                    batch.clear()
            if batch:
                repo.upsert_many("companies", batch)
    finally:
        repo.close()

    return {
        "source": src,
        "license": meta["license"],
        "attribution": meta["attribution"],
        "imported": imported,
        "skipped": skipped,
        "db_path": str(db_path),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Load a real licensed dataset into ORVIK Intelligence.")
    parser.add_argument("--source", choices=list(SOURCE_META.keys()), default="gleif")
    parser.add_argument("--file", dest="file_path", default=None, help="Path to local CSV or ZIP dataset.")
    parser.add_argument("--db", dest="db_path", default="data/orvik.db", help="Target SQLite DB path.")
    parser.add_argument("--limit", type=int, default=15_000, help="Maximum records to load (default 15,000).")
    args = parser.parse_args()

    result = load_dataset_into_db(
        source=args.source,
        db_path=args.db_path,
        file_path=args.file_path,
        limit=args.limit,
    )
    print(f"[OK] Source:      {result['source']} ({result['license']})")
    print(f"[OK] Attribution: {result['attribution']}")
    print(f"[OK] Imported:    {result['imported']:,} (skipped: {result['skipped']:,})")
    print(f"[OK] Database:    {result['db_path']}")
    if result["imported"] < 15_000:
        print("[WARN] Fewer than 15,000 records loaded.")


if __name__ == "__main__":
    main()
