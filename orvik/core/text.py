"""Text normalization, domain extraction, stable IDs, and edit distance."""

from __future__ import annotations

import hashlib
import re
import unicodedata
from urllib.parse import urlparse


_PUNCT_RE = re.compile(r"[^\w\s]", flags=re.UNICODE)
_SPACE_RE = re.compile(r"\s+", flags=re.UNICODE)
_TOKEN_RE = re.compile(r"[\w]+", flags=re.UNICODE)
_LEGAL_SUFFIXES = {
    "ltd", "limited", "inc", "incorporated", "llc", "corp", "corporation",
    "gmbh", "ag", "sa", "plc", "co", "company", "bv", "oy", "ab",
}


def normalize_text(value: str | None) -> str:
    if not value:
        return ""
    s = unicodedata.normalize("NFKC", str(value)).strip().casefold()
    s = _SPACE_RE.sub(" ", s)
    return s


def normalize_name(name: str | None) -> str:
    s = normalize_text(name)
    s = _PUNCT_RE.sub(" ", s)
    tokens = [t for t in _SPACE_RE.split(s) if t]
    while len(tokens) > 1 and tokens[-1] in _LEGAL_SUFFIXES:
        tokens.pop()
    return " ".join(tokens)


def normalize_domain(url_or_domain: str | None) -> str:
    if not url_or_domain:
        return ""
    raw = str(url_or_domain).strip().lower()
    if not raw:
        return ""
    if "://" not in raw:
        raw = "http://" + raw
    try:
        parsed = urlparse(raw)
        host = (parsed.hostname or "").strip().lower().rstrip(".")
    except ValueError:
        return ""
    if host.startswith("www."):
        host = host[4:]
    return host


def normalize_address(address: str | None, city: str | None, postcode: str | None, country: str | None) -> str:
    parts = [normalize_text(p) for p in (address, city, postcode, country) if p and str(p).strip()]
    joined = " ".join(parts)
    joined = _PUNCT_RE.sub(" ", joined)
    return _SPACE_RE.sub(" ", joined).strip()


def tokenize(text: str | None) -> list[str]:
    norm = normalize_text(text)
    if not norm:
        return []
    return _TOKEN_RE.findall(norm)


def make_company_id(
    name: str,
    domain: str = "",
    reg_no: str = "",
    city: str = "",
    country: str = "",
) -> str:
    if reg_no and reg_no.strip():
        key = f"reg:{normalize_text(country)}:{normalize_text(reg_no)}"
    elif domain and domain.strip():
        key = f"dom:{normalize_domain(domain)}"
    else:
        key = f"nam:{normalize_name(name)}|{normalize_text(city)}|{normalize_text(country)}"
    return "cmp_" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:12]


def levenshtein_distance(a: str, b: str, max_dist: int | None = None) -> int:
    """Iterative Levenshtein edit distance with O(min(|a|,|b|)) space."""
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    if max_dist is not None and abs(len(a) - len(b)) > max_dist:
        return max_dist + 1
    if len(a) > len(b):
        a, b = b, a
    prev = list(range(len(a) + 1))
    for j, ch_b in enumerate(b, start=1):
        curr = [j] + [0] * len(a)
        row_min = curr[0]
        for i, ch_a in enumerate(a, start=1):
            cost = 0 if ch_a == ch_b else 1
            ins = curr[i - 1] + 1
            dele = prev[i] + 1
            sub = prev[i - 1] + cost
            best = ins if ins < dele else dele
            if sub < best:
                best = sub
            curr[i] = best
            if best < row_min:
                row_min = best
        if max_dist is not None and row_min > max_dist:
            return max_dist + 1
        prev = curr
    return prev[-1]


def neutralize_csv_cell(value: object) -> str:
    """Prevent spreadsheet formula injection in exported CSV cells."""
    s = "" if value is None else str(value)
    if s and s[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + s
    return s
