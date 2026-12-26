# Phase 1: Architecture & Contracts

## Folder Tree
```text
orvik/
  core/                    # Pure Python DSA — NO FastAPI, NO SQLite imports
    structures.py          # DynamicArray, LinkedList, Stack, Queue, HashTable, HashSet,
                           # Trie, BinaryHeap, AVLTree, Graph, UnionFind
    sorting.py             # 9 sorts + stable multi-level sort + InstrumentedList
    search.py              # Linear/binary search, InvertedIndex, FilterTree, QueryEngine
    text.py                # Normalization, domain extraction, edit distance (Levenshtein)
    scoring.py             # Deterministic Quality Score & Lead Score formulas
  crawler/
    robots.py              # robots.txt checker + SSRF private-IP guard
    engine.py              # Background crawler using Queue/Stack/HashSet + pause/resume/stop
  storage/
    database.py            # SQLite schema & persistence-only repo (no WHERE/ORDER BY queries)
    ingest.py              # Validation, normalization, idempotent CSV import
  services/
    platform.py            # In-memory index orchestrator, dedup+undo, leads, graph,
                           # scheduler, timeline, export (formula-neutralized CSV/JSON)
    osm.py                 # Optional Overpass API fetcher producing normalized company dicts
  api/
    app.py                 # FastAPI app, routes, error envelopes, static UI serving
  web/
    static/                # Local CSS, JS, fonts/icons fallback
    templates/             # Shared shell + Stitch-faithful Core & Extended screens
  bench/
    sort_bench.py          # Median sorting benchmark runner across sizes & distributions
  tests/
    test_structures.py
    test_storage.py
    test_crawler.py
    test_sorting.py
    test_search.py
    test_services.py
    test_api.py
  docs/
    PHASE0_AUDIT.md
    PHASE1_ARCHITECTURE.md
  main.py                  # Uvicorn entrypoint
```

## Core Entities & Normalization
- **Company**: `id` (stable SHA-256 hex prefix from normalized domain or `name|city|country` or `reg_no`), `name`, `normalized_name`, `domain`, `website`, `category`, `city`, `country`, `address`, `postcode`, `phone`, `email`, `opening_hours`, `reg_no`, `brand`, `source_url`, `source_name`, `fetched_at`, `quality_score`, `lead_score`, `lead_stage` (`New` | `Enriched` | `Qualified` | `Contacted`), `merged_into`, `deleted`.
- **Campaign**: `id`, `name`, `description`, `target_category`, `target_country`, `status`, `created_at`.
- **CrawlJob**: `id`, `seed_url`, `mode` (`bfs`|`dfs`), `max_depth`, `max_pages`, `max_domains`, `rate_limit_ms`, `status` (`queued`|`running`|`paused`|`stopped`|`completed`|`failed`), `pages_fetched`, `pages_failed`, `error_count`, `frontier_json`, `visited_json`, `log_json`, `created_at`, `updated_at`.
- **Relationship**: `id`, `source_id`, `target_id`, `edge_type` (`same_domain`|`same_address`|`same_brand`|`links_to`|`parent_lei`), `evidence`, `created_at`.
- **Collection**: `id`, `name`, `description`, `company_ids_json`, `query_json`, `created_at`.
- **Event**: `id`, `event_type`, `entity_type`, `entity_id`, `message`, `created_at`.
- **Schedule**: `id`, `name`, `seed_url`, `mode`, `interval_seconds`, `priority`, `next_run_ts`, `last_run_ts`, `missed_policy` (`skip`|`run_once`), `enabled`.
- **MergeUndo**: `id`, `keeper_id`, `merged_id`, `previous_json`, `created_at`.

## SQLite Persistence Rule
All SQL queries are limited to:
- `CREATE TABLE IF NOT EXISTS ...`
- `SELECT * FROM <table>` (full table load into in-memory DSA structures at startup)
- `INSERT OR REPLACE INTO <table> (...) VALUES (...)`
- `DELETE FROM <table> WHERE id = ?` (primary-key delete only)

No SQL `WHERE` filtering, `ORDER BY` sorting, `LIKE` searching, `GROUP BY` aggregation, or `JOIN`s are used anywhere in the repository.

## API Contract & Error Envelope
Standard error JSON:
```json
{
  "error": {
    "code": "NOT_FOUND",
    "message": "Company not found.",
    "details": {}
  }
}
```

### Core Endpoints
| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/health` | Service health & in-memory counts |
| `GET` | `/api/companies` | Search/filter/sort/paginate companies via `QueryEngine` + custom sorts |
| `GET` | `/api/companies/{company_id}` | Full company profile + relationships + timeline |
| `POST` | `/api/companies` | Add & index a company |
| `PATCH` | `/api/companies/{company_id}` | Update company fields / lead stage |
| `POST` | `/api/import/csv` | Upload or ingest CSV file (idempotent) |
| `GET` | `/api/search` | Global search across entities (`all`, `companies`, `leads`, `domains`) |
| `GET` | `/api/autocomplete?q=...` | Trie prefix suggestions |
| `GET` | `/api/crawler/jobs` | List crawl jobs |
| `POST` | `/api/crawler/jobs` | Dispatch a new BFS/DFS crawl job |
| `POST` | `/api/crawler/jobs/{job_id}/{action}` | `pause`, `resume`, `stop` |
| `GET` | `/api/crawler/jobs/{job_id}` | Detailed crawl job state & log |
| `GET` | `/api/bench/sorting` | Run/return algorithm benchmark results |
| `GET` | `/api/relationships` | Graph neighbours, shortest path, connected components |
| `GET` | `/api/quality/duplicates` | Union-Find duplicate candidate groups |
| `POST` | `/api/quality/merge` | Merge duplicate into keeper (stores undo snapshot) |
| `POST` | `/api/quality/undo/{undo_id}` | Undo a previous merge |
| `GET` | `/api/leads` | Binary-heap priority-ranked leads |
| `GET/POST` | `/api/collections` | List / save collections |
| `GET/POST` | `/api/scheduler` | List / create min-heap scheduled crawl tasks |
| `GET` | `/api/timeline` | LinkedList activity timeline |
| `GET` | `/api/stats` | HashTable dashboard aggregates |
| `GET` | `/api/export?format=csv|json` | Filtered export with CSV formula neutralization |
| `GET` | `/api/analyzer/links?job_id=...` | Sitemap / internal link graph stats |

## Data Flow
```text
CSV / Overpass / Crawler
   -> validation & normalization (core/text.py)
   -> quality & lead scoring (core/scoring.py)
   -> SQLite persistence (storage/database.py)
   -> in-memory structures (DynamicArray, HashTable, Trie, InvertedIndex, AVLTree, Graph, UnionFind, BinaryHeap, LinkedList)
   -> FastAPI JSON endpoints (api/app.py)
   -> Stitch-faithful HTML + plain JS (web/templates, web/static)
```
