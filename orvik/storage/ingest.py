"""Validation, normalization, and idempotent CSV import."""

from __future__ import annotations

import csv
import io
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from orvik.core.scoring import compute_lead_score, compute_quality_score
from orvik.core.text import make_company_id, normalize_domain, normalize_name


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _pick(row: dict[str, Any], *keys: str) -> str:
    for k in keys:
        if k in row and row[k] is not None:
            v = str(row[k]).strip()
            if v:
                return v
    # Case-insensitive fallback
    lower_map = {str(k).strip().lower(): v for k, v in row.items()}
    for k in keys:
        v = lower_map.get(k.lower())
        if v is not None:
            s = str(v).strip()
            if s:
                return s
    return ""


def normalize_company_record(raw: dict[str, Any], default_source: str = "csv_import") -> dict[str, Any] | None:
    """Validate and normalize a raw company row (supports OSM, GLEIF, UK Companies House, canonical)."""
    name = _pick(raw, "name", "CompanyName", "legal_name", "Entity.LegalName", "company_name")
    if not name:
        return None
    website = _pick(raw, "website", "contact:website", "url", "uri", "URI")
    domain = _pick(raw, "domain") or normalize_domain(website)
    if domain:
        domain = normalize_domain(domain)
    if website and not website.startswith(("http://", "https://")):
        website = "https://" + website
    if not website and domain:
        website = "https://" + domain

    reg_no = _pick(raw, "reg_no", "CompanyNumber", "lei", "LEI", "registration_number")
    city = _pick(raw, "city", "addr:city", "RegAddress.PostTown", "legal_address_city", "Entity.LegalAddress.City")
    country = _pick(raw, "country", "addr:country", "RegAddress.Country", "legal_address_country", "Entity.LegalAddress.Country")
    address = _pick(raw, "address", "addr:street", "RegAddress.AddressLine1", "legal_address_first_line", "Entity.LegalAddress.FirstAddressLine")
    house = _pick(raw, "addr:housenumber")
    if house and address and house not in address:
        address = f"{house} {address}".strip()
    postcode = _pick(raw, "postcode", "addr:postcode", "RegAddress.PostCode", "postal_code", "Entity.LegalAddress.PostalCode")
    category = _pick(raw, "category", "office", "shop", "amenity", "industry", "SICCode.SicText_1", "entity_category", "Entity.EntityCategory")
    phone = _pick(raw, "phone", "contact:phone", "telephone")
    email = _pick(raw, "email", "contact:email")
    opening_hours = _pick(raw, "opening_hours")
    brand = _pick(raw, "brand", "operator")
    source_url = _pick(raw, "source_url") or website
    source_name = _pick(raw, "source_name") or default_source
    fetched_at = _pick(raw, "fetched_at") or utc_now_iso()
    lead_stage = _pick(raw, "lead_stage") or "New"
    if lead_stage not in ("New", "Enriched", "Qualified", "Contacted"):
        lead_stage = "New"

    cid = _pick(raw, "id") or make_company_id(
        name=name,
        domain=domain,
        reg_no=reg_no,
        city=city,
        country=country,
    )
    record: dict[str, Any] = {
        "id": cid,
        "name": name,
        "normalized_name": normalize_name(name),
        "domain": domain,
        "website": website,
        "category": category,
        "city": city,
        "country": country,
        "address": address,
        "postcode": postcode,
        "phone": phone,
        "email": email,
        "opening_hours": opening_hours,
        "reg_no": reg_no,
        "brand": brand,
        "source_url": source_url,
        "source_name": source_name,
        "fetched_at": fetched_at,
        "lead_stage": lead_stage,
        "merged_into": _pick(raw, "merged_into"),
        "deleted": int(raw.get("deleted") or 0),
    }
    record["quality_score"] = compute_quality_score(record)
    record["lead_score"] = compute_lead_score(record)
    return record


def decode_bytes_safe(data: bytes) -> str:
    """Decode CSV bytes safely across UTF-8 BOM, UTF-8, and Latin-1 fallbacks."""
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def parse_csv_bytes(data: bytes, source_name: str = "csv_import") -> tuple[list[dict[str, Any]], int]:
    """Parse CSV bytes into deduplicated normalized company records and skipped-row count."""
    text = decode_bytes_safe(data)
    reader = csv.DictReader(io.StringIO(text))
    by_id: dict[str, dict[str, Any]] = {}
    skipped = 0
    for row in reader:
        rec = normalize_company_record(row, default_source=source_name)
        if rec is None:
            skipped += 1
            continue
        by_id[rec["id"]] = rec
    return (list(by_id.values()), skipped)


def parse_csv_file(path: str | Path, source_name: str = "csv_import") -> tuple[list[dict[str, Any]], int]:
    raw = Path(path).read_bytes()
    return parse_csv_bytes(raw, source_name=source_name)
