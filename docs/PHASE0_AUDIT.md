# Phase 0: Scope, Data Sources & UI Audit

Date: 2026-12-26

## Assumptions (no official statement/rubric provided)
- Individual DSA semester project in Python 3.13.
- Web UI permitted (FastAPI + plain HTML/JS reusing the Stitch design tokens).
- No Project 1 code reuse (built 100% from scratch).
- SQLite is used **strictly for persistence** (`INSERT`, `SELECT *`, `UPDATE`, `DELETE` by primary key). All sorting, searching, filtering, deduplication, scheduling, aggregation, and graph traversal run in hand-written Python data structures.
- Target scale: ≥ 15,000 company records (tested at target and 2x in Phase 11).
- Crawler supports `queued`, `running`, `paused`, `stopped`, `completed`, `failed` with frontier persistence.

## Chosen Data Sources

| Source | Role | Key Fields | License / Terms |
| --- | --- | --- | --- |
| **OpenStreetMap (Overpass API)** | Primary real-world business discovery source (with CSV import fallback) | `name`, `brand`, `operator`, `office`/`shop`/`amenity`, `website`, `phone`, `email`, `addr:street`, `addr:housenumber`, `addr:city`, `addr:postcode`, `addr:country`, `opening_hours`, `lat`, `lon` | **ODbL 1.0** — attribution required: `© OpenStreetMap contributors`. Respect Overpass public server rate limits; cache locally. |
| **Local Crawler Targets** | Live HTTP crawling & sitemap/internal link extraction | `url`, `title`, `meta_description`, `links`, `status_code`, `fetched_at` | Respect `robots.txt`, rate limits, timeouts, and block private/local IPs (SSRF protection) outside local test fixtures. |
| **CSV Import (Fallback)** | Guaranteed offline ingestion & >=15k stress testing | Same canonical Company columns | Supports OSM exports, GLEIF Level 1/2 CSV (CC0), or UK Companies House Basic CSV (OGL v3.0). |

> Alternative bulk datasets verified during Phase 0:
> - **GLEIF Golden Copy (CC0)**: free global legal entity CSV + Level 2 parent-child ownership relationships (`IS_DIRECTLY_CONSOLIDATED_BY`, `IS_ULTIMATELY_CONSOLIDATED_BY`).
> - **UK Companies House Basic Company Data (OGL v3.0)**: free monthly CSV with `CompanyNumber`, `CompanyStatus`, `IncorporationDate`, `SICCode`, registered office address.

## Requirements List
- **REQ-01**: Hand-written core structures (no SQL `WHERE`/`ORDER BY`, no built-in sort/bisect/dict-based graph shortcuts inside `core/`).
- **REQ-02**: `core/` must not import FastAPI or SQLite.
- **REQ-03**: Persistent SQLite storage with transactional writes and CSV import fallback (idempotent, no duplicates on re-import).
- **REQ-04**: Background web crawler using custom `Queue` (BFS), `Stack` (DFS), and `HashSet` (visited URLs) with pause/resume/stop and crash recovery.
- **REQ-05**: 9 sorting algorithms (bubble, selection, insertion, merge, quick, heap, counting, radix, Shell) + stable multi-level sort + median benchmarks tracking time, comparisons, moves.
- **REQ-06**: Linear/binary search, hash lookup, Trie prefix autocomplete, inverted index, boolean filter tree (`AND`/`OR`/`NOT`), AVL numeric range queries, pagination.
- **REQ-07**: Deduplication (domain/reg_no exact → edit distance on candidate buckets → Union-Find), merge with undo, documented Quality Score & Lead Score formulas, heap-ranked leads.
- **REQ-08**: Evidence-labeled relationship graph (BFS neighbours, shortest path, connected components), min-heap task scheduler, sitemap/internal link analyzer, persistent job history & activity timeline.
- **REQ-09**: Core UI screens connected to live API with Stitch design fidelity, zero hardcoded sample data, fictional user removed, loading/empty/error/confirm states, HTML escaping on scraped text, offline-safe assets.
- **REQ-10**: CSV/JSON export with spreadsheet formula neutralization + hash-table dashboard aggregates.

## Screen Tiering
- **Core (connected first):** Companies, Company Profile *(new page)*, Web Crawler, Global Search, Performance Lab, Company Relationships
- **Extended:** Overview, Campaigns, Data Quality, Lead Management, Saved Collections, Task Scheduler, Job History, Website Analyzer, Activity Timeline, Export Center
- **Cut / Hidden from sidebar:** Analytics, Market Research, Competitor Research, Discovery Sources, Settings, Documentation

## Core Stitch Screen Field Audit

| Screen | Element | Classification | Source / Formula |
| --- | --- | --- | --- |
| Companies | Company Name, Domain | **Real** | OSM / CSV / Crawler |
| Companies | Industry / Category | **Real** | OSM `office`/`shop`/`amenity` or SIC |
| Companies | HQ Location (`city`, `country`) | **Real** | OSM `addr:city`, `addr:country` |
| Companies | Employees | **Remove** | No free verified source in OSM/Companies House |
| Companies | Quality Score | **Derived** | Documented completeness + validity formula (0–100) |
| Companies | User `HK Henrik Lindqvist` | **Remove** | Fictional placeholder |
| Companies | Inspect / Add to Lead / Save Collection / Export | **Real** | Wired to live API |
| Web Crawler | Job ID, Target Seed, Status, Progress, Req/min, Errors | **Real** | Live crawler job telemetry |
| Web Crawler | Pause Queue / Dispatch Crawl Job / Stop / Resume | **Real** | Wired to background crawler |
| Global Search | Query, Autocomplete, Entity tabs with live counts | **Real** | Trie + Inverted Index + FilterTree |
| Global Search | Jurisdiction, Quality Threshold | **Real** | FilterTree + AVL range index |
| Performance Lab | "Cluster Region", P50/P95 Latency, Parse Accuracy | **Remove** | Invented distributed cluster metrics |
| Performance Lab | Algorithm, Size, Distribution, Time, Comparisons, Moves, Cap flag | **Real** | Phase 5 sorting benchmark runner |
| Company Relationships | Ownership claims without evidence | **Remove** | Never present shared address as ownership |
| Company Relationships | Graph nodes & labeled edges (`same_address`, `same_domain`, `links_to`, `same_brand`, `parent_lei`) | **Real** | Evidence-backed adjacency-list graph |

## Feature → Data Structure Map
- Company table in memory → **DynamicArray**
- Activity timeline → **LinkedList**
- Crawler BFS / DFS frontier → **Queue / Stack**
- ID lookup, visited URLs, aggregates → **HashTable / HashSet**
- Prefix autocomplete → **Trie**
- Task scheduler & lead priority queue → **BinaryHeap** (min-heap / max-heap)
- Numeric range filtering (quality/lead score) → **AVLTree**
- Relationships & internal site links → **Graph** (adjacency list)
- Duplicate entity grouping → **UnionFind** (disjoint set with path compression & union by rank)
