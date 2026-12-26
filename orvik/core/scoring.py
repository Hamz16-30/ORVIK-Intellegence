"""Deterministic Quality Score and Lead Score formulas (0-100)."""

from __future__ import annotations

import re

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_DOMAIN_RE = re.compile(r"^[a-z0-9.-]+\.[a-z]{2,}$")


def compute_quality_score(record: dict) -> int:
    """Compute documented data completeness & validity score (0..100).

    Weights:
      - name present (non-empty):         20
      - valid domain/website:             20
      - category present:                 10
      - city + country present:           15 (8 city + 7 country)
      - address or postcode present:      10
      - phone present (>= 6 digits):      10
      - valid email present:              10
      - source_url & fetched_at present:   5
    """
    score = 0
    if (record.get("name") or "").strip():
        score += 20
    dom = (record.get("domain") or "").strip().lower()
    if dom and _DOMAIN_RE.match(dom):
        score += 20
    if (record.get("category") or "").strip():
        score += 10
    if (record.get("city") or "").strip():
        score += 8
    if (record.get("country") or "").strip():
        score += 7
    if (record.get("address") or "").strip() or (record.get("postcode") or "").strip():
        score += 10
    phone = str(record.get("phone") or "")
    digits = sum(1 for c in phone if c.isdigit())
    if digits >= 6:
        score += 10
    email = (record.get("email") or "").strip()
    if email and _EMAIL_RE.match(email):
        score += 10
    if (record.get("source_url") or "").strip() and (record.get("fetched_at") or "").strip():
        score += 5
    return min(100, score)


def compute_lead_score(record: dict) -> int:
    """Compute documented lead readiness score (0..100) strictly from real fields.

    Formula:
      - 50% of quality_score (up to 50 pts)
      - Has valid website/domain: +20
      - Has email contact:        +15
      - Has phone contact:        +10
      - Has opening_hours/reg_no:  +5
    """
    q = int(record.get("quality_score") or compute_quality_score(record))
    score = q // 2
    if (record.get("domain") or "").strip():
        score += 20
    if (record.get("email") or "").strip():
        score += 15
    if (record.get("phone") or "").strip():
        score += 10
    if (record.get("opening_hours") or "").strip() or (record.get("reg_no") or "").strip():
        score += 5
    return min(100, score)
