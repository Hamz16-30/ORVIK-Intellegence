# ORVIK Intelligence — DSA Semester Project

Clean, offline-ready B2B company intelligence platform built in Python with **hand-written core data structures and algorithms**.

## Key Rule
SQLite is used **strictly for persistence** (`CREATE TABLE`, full-table `SELECT *`, transactional `INSERT OR REPLACE`, primary-key `DELETE`). All sorting, searching, filtering, deduplication, scheduling, aggregation, and graph traversal run in our own Python implementations inside `orvik/core/`.

## Architecture
- `orvik/core/structures.py` — `DynamicArray`, `LinkedList`, `Stack`, `Queue`, `HashTable` (separate chaining), `HashSet`, `Trie`, `BinaryHeap`, `AVLTree`, `Graph` (adjacency list), `UnionFind` (path compression + union by rank)
- `orvik/core/sorting.py` — Bubble, Selection, Insertion, Shell, Merge, Quick (3-way median-of-three), Heap, Counting, Radix + stable multi-level sort
- `orvik/core/search.py` — Linear search, Binary search, `InvertedIndex`, boolean `FilterNode` AST (`AND`/`OR`/`NOT`), `AVLTree` numeric ranges, `QueryEngine`
- `orvik/core/text.py` — Unicode normalization, domain extraction, stable SHA-256 IDs, Levenshtein edit distance, CSV formula neutralization
- `orvik/core/scoring.py` — Documented Quality Score and Lead Score formulas (0–100)
- `orvik/crawler/` — Background BFS/DFS crawler with `robots.txt`, rate limiting, retries/backoff, SSRF private-IP guard, pause/resume/stop, and persisted frontier recovery
- `orvik/storage/` — Persistence-only SQLite wrapper + safe multi-encoding idempotent CSV importer
- `orvik/services/` — Platform orchestrator + optional OpenStreetMap Overpass API importer (`© OpenStreetMap contributors`, ODbL 1.0)
- `orvik/bench/sort_bench.py` — Median benchmark runner with quadratic safety caps
- `orvik/api/app.py` — FastAPI REST API + offline-ready UI (zero external CDNs)
- `orvik/web/` — Shared Stitch-token UI shell (Companies + Profile drawer, Web Crawler, Global Search, Performance Lab, Company Relationships, Overview, Data Quality, Lead Management, Task Scheduler, Activity Timeline)

## Quick Start
```powershell
python -m pytest -v
python main.py
```
Then open `http://127.0.0.1:8000`.

## Importing Real Data
1. **CSV Import (Recommended for offline demos & 15k+ records):** Click **Import CSV** in the top bar. Supports canonical columns, OpenStreetMap tag exports, GLEIF Golden Copy CSV (CC0), and UK Companies House Basic CSV (OGL v3.0).
2. **OpenStreetMap Overpass API:** `POST /api/import/osm` with a bounding box `{south, west, north, east, limit}`.

## Documentation
- [Phase 0 Audit & Data Sources](docs/PHASE0_AUDIT.md)
- [Phase 1 Architecture & API Contracts](docs/PHASE1_ARCHITECTURE.md)
"# ORVIK-Intellegence" 
