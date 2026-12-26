"""Optional OpenStreetMap Overpass API fetcher (ODbL 1.0).

Attribution required when displaying OSM data: '© OpenStreetMap contributors'.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

import requests

from orvik.storage.ingest import normalize_company_record, utc_now_iso

OVERPASS_URL = "https://overpass-api.de/api/interpreter"


def fetch_osm_businesses(
    bbox: tuple[float, float, float, float],
    limit: int = 200,
    timeout_sec: float = 20.0,
) -> list[dict[str, Any]]:
    """Fetch named offices/shops/amenities inside (south, west, north, east) bbox."""
    south, west, north, east = bbox
    query = (
        f"[out:json][timeout:{int(timeout_sec)}];"
        f"("
        f'  node["name"]["office"]({south},{west},{north},{east});'
        f'  node["name"]["shop"]({south},{west},{north},{east});'
        f'  node["name"]["amenity"~"bank|clinic|pharmacy|restaurant|cafe|hotel"]({south},{west},{north},{east});'
        f");"
        f"out body {max(1, min(limit, 2000))};"
    )
    resp = requests.post(
        OVERPASS_URL,
        data={"data": query},
        headers={"User-Agent": "ORVIK-Intelligence/1.0 (academic DSA project)"},
        timeout=timeout_sec,
    )
    resp.raise_for_status()
    payload = resp.json()
    now = utc_now_iso()
    records: list[dict[str, Any]] = []
    for el in payload.get("elements", []):
        tags = el.get("tags") or {}
        if not tags.get("name"):
            continue
        el_type = el.get("type", "node")
        el_id = el.get("id", "")
        raw = dict(tags)
        raw["source_name"] = "openstreetmap"
        raw["source_url"] = f"https://www.openstreetmap.org/{quote(str(el_type))}/{quote(str(el_id))}"
        raw["fetched_at"] = now
        norm = normalize_company_record(raw, default_source="openstreetmap")
        if norm is not None:
            records.append(norm)
    return records
