"""Main ORVIK Intelligence service orchestrator.

Combines SQLite persistence with hand-written DSA structures:
  - DynamicArray, HashTable, Trie, InvertedIndex, AVLTree (QueryEngine)
  - UnionFind (duplicate grouping + merge with undo)
  - BinaryHeap (lead priority queue + min-heap task scheduler)
  - Graph (evidence-labeled relationships + BFS subgraph/shortest path/components)
  - LinkedList (activity timeline)
  - HashTable (dashboard aggregates)
"""

from __future__ import annotations

import csv
import io
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlparse

from orvik.core.scoring import compute_lead_score, compute_quality_score
from orvik.core.search import FilterNode, QueryEngine
from orvik.core.sorting import ALGORITHMS, multi_level_sort
from orvik.core.structures import (
    BinaryHeap,
    DynamicArray,
    Graph,
    HashSet,
    HashTable,
    LinkedList,
    UnionFind,
)
from orvik.core.text import (
    levenshtein_distance,
    neutralize_csv_cell,
    normalize_address,
    normalize_domain,
    normalize_name,
    normalize_text,
)
from orvik.crawler.engine import CrawlConfig, CrawlJobState, CrawlRunner, new_crawl_job
from orvik.storage.database import SQLiteRepository, json_dumps, json_loads
from orvik.storage.ingest import normalize_company_record, parse_csv_bytes, utc_now_iso


_SORT_FIELD_MAP: dict[str, Any] = {
    "name": lambda r: (r.get("name") or "").casefold(),
    "domain": lambda r: (r.get("domain") or "").casefold(),
    "category": lambda r: (r.get("category") or "").casefold(),
    "city": lambda r: (r.get("city") or "").casefold(),
    "country": lambda r: (r.get("country") or "").casefold(),
    "quality_score": lambda r: int(r.get("quality_score") or 0),
    "lead_score": lambda r: int(r.get("lead_score") or 0),
    "lead_stage": lambda r: (r.get("lead_stage") or ""),
    "fetched_at": lambda r: (r.get("fetched_at") or ""),
}


class OrvikPlatform:
    """In-memory DSA platform synchronized to SQLite persistence."""

    def __init__(self, db_path: str | Path = "data/orvik.db") -> None:
        self._lock = threading.RLock()
        self.repo = SQLiteRepository(db_path)
        self.query_engine = QueryEngine()
        self.graph = Graph(directed=False)
        self.timeline: LinkedList[dict[str, Any]] = LinkedList()
        self.jobs: HashTable[str, CrawlJobState] = HashTable()
        self.runners: dict[str, CrawlRunner] = {}
        self.collections: HashTable[str, dict[str, Any]] = HashTable()
        self.campaigns: HashTable[str, dict[str, Any]] = HashTable()
        self.schedules: HashTable[str, dict[str, Any]] = HashTable()
        self.schedule_heap: BinaryHeap[tuple[float, int, str]] = BinaryHeap(is_max=False)
        self.merge_undos: HashTable[str, dict[str, Any]] = HashTable()
        self.bench_cache: list[dict[str, Any]] = []
        self._scheduler_stop = threading.Event()
        self._scheduler_thread: Optional[threading.Thread] = None
        self._running_schedules: HashSet[str] = HashSet()
        self._load_from_storage()

    def close(self) -> None:
        self.stop_scheduler_worker()
        for runner in list(self.runners.values()):
            runner.stop()
        self.repo.close()

    def _load_from_storage(self) -> None:
        companies = self.repo.load_all("companies")
        self.query_engine.rebuild(companies)

        for row in self.repo.load_all("events"):
            self.timeline.append(row)

        for row in self.repo.load_all("crawl_jobs"):
            job = CrawlJobState.from_db_row(row)
            if job.status == "running":
                # Interrupted by crash/restart — mark paused so user can resume cleanly
                job.status = "paused"
                self.repo.upsert("crawl_jobs", job.to_db_row())
            self.jobs.set(job.id, job)

        for row in self.repo.load_all("collections"):
            row["company_ids"] = json_loads(row.get("company_ids_json"), [])
            row["query"] = json_loads(row.get("query_json"), {})
            self.collections.set(row["id"], row)

        for row in self.repo.load_all("campaigns"):
            self.campaigns.set(row["id"], row)

        for row in self.repo.load_all("schedules"):
            self.schedules.set(row["id"], row)
            if row.get("enabled"):
                self.schedule_heap.push((float(row.get("next_run_ts") or 0), int(row.get("priority") or 5), row["id"]))

        for row in self.repo.load_all("merge_undos"):
            self.merge_undos.set(row["id"], row)

        # Load explicit relationships + auto-build evidence edges
        for rel in self.repo.load_all("relationships"):
            self.graph.add_edge(rel["source_id"], rel["target_id"], rel["edge_type"], rel.get("evidence", ""))
        self.rebuild_evidence_graph(persist=False)

    # ------------------------------------------------------------------
    # Timeline (Doubly Linked List)
    # ------------------------------------------------------------------
    def record_event(self, event_type: str, message: str, entity_type: str = "", entity_id: str = "") -> dict[str, Any]:
        ev = {
            "id": "evt_" + uuid.uuid4().hex[:10],
            "event_type": event_type,
            "entity_type": entity_type,
            "entity_id": entity_id,
            "message": message,
            "created_at": utc_now_iso(),
        }
        with self._lock:
            self.timeline.append(ev)
            self.repo.upsert("events", ev)
        return ev

    def list_timeline(self, limit: int = 100) -> list[dict[str, Any]]:
        with self._lock:
            return self.timeline.to_list(reverse=True)[: max(1, limit)]

    # ------------------------------------------------------------------
    # Companies & CSV ingestion
    # ------------------------------------------------------------------
    def add_company(self, raw: dict[str, Any], default_source: str = "manual") -> dict[str, Any]:
        rec = normalize_company_record(raw, default_source=default_source)
        if rec is None:
            raise ValueError("Company name is required.")
        with self._lock:
            self.repo.upsert("companies", rec)
            self.query_engine.upsert(rec)
            self._index_company_edges(rec)
        self.record_event("company_added", f"Added company: {rec['name']}", "company", rec["id"])
        return rec

    def update_company(self, company_id: str, updates: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            existing = self.query_engine.by_id.get(company_id)
            if existing is None or existing.get("deleted"):
                raise KeyError(company_id)
            merged = dict(existing)
            allowed = {
                "name", "website", "domain", "category", "city", "country",
                "address", "postcode", "phone", "email", "opening_hours",
                "reg_no", "brand", "lead_stage",
            }
            for k, v in updates.items():
                if k in allowed and v is not None:
                    merged[k] = str(v).strip()
            if merged.get("domain"):
                merged["domain"] = normalize_domain(merged["domain"])
            merged["normalized_name"] = normalize_name(merged.get("name", ""))
            if merged.get("lead_stage") not in ("New", "Enriched", "Qualified", "Contacted"):
                merged["lead_stage"] = existing.get("lead_stage", "New")
            merged["quality_score"] = compute_quality_score(merged)
            merged["lead_score"] = compute_lead_score(merged)
            self.repo.upsert("companies", merged)
            self.query_engine.upsert(merged)
        self.record_event("company_updated", f"Updated company: {merged['name']}", "company", company_id)
        return merged

    def get_company(self, company_id: str) -> Optional[dict[str, Any]]:
        with self._lock:
            rec = self.query_engine.by_id.get(company_id)
            if rec is None or rec.get("deleted"):
                return None
            return dict(rec)

    def import_csv_bytes(self, data: bytes, source_name: str = "csv_import") -> dict[str, Any]:
        records, skipped = parse_csv_bytes(data, source_name=source_name)
        with self._lock:
            self.repo.upsert_many("companies", records)
            for rec in records:
                self.query_engine.upsert(rec)
            self.rebuild_evidence_graph(persist=False)
        self.record_event(
            "csv_import",
            f"Imported {len(records)} companies from {source_name} ({skipped} skipped).",
            "import",
            source_name,
        )
        return {"imported": len(records), "skipped": skipped}

    def list_companies(
        self,
        q: str = "",
        country: str = "",
        category: str = "",
        lead_stage: str = "",
        min_quality: Optional[int] = None,
        max_quality: Optional[int] = None,
        sort_by: str = "quality_score",
        sort_dir: str = "desc",
        algorithm: str = "merge",
        page: int = 1,
        page_size: int = 25,
    ) -> dict[str, Any]:
        children: list[FilterNode] = []
        if country:
            children.append(FilterNode(op="TERM", field="country", operator="eq", value=country))
        if category:
            children.append(FilterNode(op="TERM", field="category", operator="contains", value=category))
        if lead_stage:
            children.append(FilterNode(op="TERM", field="lead_stage", operator="eq", value=lead_stage))
        ft = FilterNode(op="AND", children=children) if children else None

        with self._lock:
            items = self.query_engine.query(
                q=q,
                filter_tree=ft,
                min_quality=min_quality,
                max_quality=max_quality,
            )
            key_fn = _SORT_FIELD_MAP.get(sort_by, _SORT_FIELD_MAP["quality_score"])
            reverse = sort_dir.lower() != "asc"
            requested = (algorithm or "merge").strip().lower()
            slow_algos = {"bubble", "selection", "insertion"}
            slow_cap = 2000
            int_algos = {"counting", "radix"}
            int_fields = {"quality_score", "lead_score"}
            capped = False
            note = ""

            if requested not in ALGORITHMS:
                effective = "merge"
                capped = True
                note = f"Unknown algorithm '{requested}'; fell back to merge sort."
            elif requested in int_algos and sort_by not in int_fields:
                effective = "merge"
                capped = True
                note = f"{requested} sort requires an integer field; fell back to merge sort for '{sort_by}'."
            elif requested in slow_algos and len(items) > slow_cap:
                effective = "merge"
                capped = True
                note = f"{requested} sort is capped above {slow_cap:,} items (O(n^2)); fell back to merge sort."
            else:
                effective = requested

            if effective in ("merge", "insertion"):
                sorted_items, stats = multi_level_sort(
                    items,
                    specs=[(key_fn, reverse), (_SORT_FIELD_MAP["name"], False)],
                    algorithm=effective,
                )
            else:
                sorted_items, stats = ALGORITHMS[effective](items, key=key_fn, reverse=reverse)
            stats.capped = capped
            stats.note = note

            paged = QueryEngine.paginate(sorted_items, page=page, page_size=page_size)
            paged["sort_stats"] = {
                "algorithm": stats.algorithm,
                "comparisons": stats.comparisons,
                "moves": stats.moves,
                "size": stats.size,
                "capped": stats.capped,
                "note": stats.note,
            }
            return paged

    def autocomplete(self, prefix: str, limit: int = 8) -> list[dict[str, Any]]:
        with self._lock:
            return self.query_engine.autocomplete(prefix, limit=limit)

    def global_search(
        self,
        q: str = "",
        entity: str = "all",
        country: str = "",
        min_quality: Optional[int] = None,
        page: int = 1,
        page_size: int = 25,
    ) -> dict[str, Any]:
        ft = FilterNode(op="TERM", field="country", operator="eq", value=country) if country else None
        with self._lock:
            all_companies = self.query_engine.query(q=q, filter_tree=ft, min_quality=min_quality)
            leads = [c for c in all_companies if c.get("lead_stage") in ("Enriched", "Qualified", "Contacted")]
            domains_set = HashSet[str]()
            domain_items: list[dict[str, Any]] = []
            for c in all_companies:
                d = (c.get("domain") or "").strip()
                if d and not domains_set.contains(d):
                    domains_set.add(d)
                    domain_items.append({"domain": d, "company_id": c["id"], "name": c["name"], "country": c.get("country", "")})

            counts = {
                "all": len(all_companies),
                "companies": len(all_companies),
                "leads": len(leads),
                "domains": len(domain_items),
            }
            if entity == "leads":
                pool = leads
            elif entity == "domains":
                pool = domain_items
            else:
                pool = all_companies
            paged = QueryEngine.paginate(pool, page=page, page_size=page_size)
            paged["counts"] = counts
            return paged

    # ------------------------------------------------------------------
    # Phase 7: Deduplication (Union-Find + Edit Distance), Merge & Undo
    # ------------------------------------------------------------------
    def find_duplicates(self, max_edit_distance: int = 2) -> list[dict[str, Any]]:
        with self._lock:
            active = self.query_engine.query()
            uf = UnionFind()
            reasons: HashTable[str, str] = HashTable()

            by_domain: HashTable[str, DynamicArray[str]] = HashTable()
            by_reg: HashTable[str, DynamicArray[str]] = HashTable()
            by_bucket: HashTable[str, DynamicArray[dict[str, Any]]] = HashTable()

            for rec in active:
                cid = rec["id"]
                uf.make_set(cid)
                dom = (rec.get("domain") or "").strip()
                if dom:
                    grp = by_domain.get(dom)
                    if grp is None:
                        grp = DynamicArray(initial_capacity=2)
                        by_domain.set(dom, grp)
                    grp.append(cid)
                reg = normalize_text(rec.get("reg_no"))
                if reg:
                    rkey = f"{normalize_text(rec.get('country'))}:{reg}"
                    grp = by_reg.get(rkey)
                    if grp is None:
                        grp = DynamicArray(initial_capacity=2)
                        by_reg.set(rkey, grp)
                    grp.append(cid)
                nn = rec.get("normalized_name") or ""
                if len(nn) >= 3:
                    bkey = f"{normalize_text(rec.get('country'))}:{nn[:3]}"
                    bgrp = by_bucket.get(bkey)
                    if bgrp is None:
                        bgrp = DynamicArray(initial_capacity=2)
                        by_bucket.set(bkey, bgrp)
                    bgrp.append(rec)

            # 1. Exact domain matches
            for dom, ids in by_domain.items():
                if len(ids) > 1:
                    first = ids[0]
                    for i in range(1, len(ids)):
                        uf.union(first, ids[i])
                        reasons.set(ids[i], f"same_domain:{dom}")

            # 2. Exact registration number matches
            for rkey, ids in by_reg.items():
                if len(ids) > 1:
                    first = ids[0]
                    for i in range(1, len(ids)):
                        uf.union(first, ids[i])
                        reasons.set(ids[i], f"same_reg_no:{rkey}")

            # 3. Edit-distance matches within small prefix+country buckets
            for _, recs in by_bucket.items():
                n = len(recs)
                if n > 80:
                    continue  # Avoid quadratic blowup on huge generic prefixes
                for i in range(n):
                    a = recs[i]
                    na = a.get("normalized_name") or ""
                    for j in range(i + 1, n):
                        b = recs[j]
                        if uf.connected(a["id"], b["id"]):
                            continue
                        nb = b.get("normalized_name") or ""
                        dist = levenshtein_distance(na, nb, max_dist=max_edit_distance)
                        if dist <= max_edit_distance:
                            uf.union(a["id"], b["id"])
                            reasons.set(b["id"], f"name_similarity:edit_dist={dist}")

            out: list[dict[str, Any]] = []
            for group_ids in uf.groups():
                if len(group_ids) < 2:
                    continue
                members = []
                reason = "candidate_match"
                for cid in group_ids:
                    rec = self.query_engine.by_id.get(cid)
                    if rec:
                        members.append(dict(rec))
                        r = reasons.get(cid)
                        if r:
                            reason = r
                # Sort highest quality first as suggested keeper
                members, _ = multi_level_sort(members, [(lambda r: int(r.get("quality_score") or 0), True)])
                out.append({"reason": reason, "suggested_keeper": members[0]["id"], "members": members})
            return out

    def merge_companies(self, keeper_id: str, merged_id: str) -> dict[str, Any]:
        if keeper_id == merged_id:
            raise ValueError("Cannot merge a company into itself.")
        with self._lock:
            keeper = self.query_engine.by_id.get(keeper_id)
            merged = self.query_engine.by_id.get(merged_id)
            if not keeper or not merged or keeper.get("deleted") or merged.get("deleted"):
                raise KeyError("Company not found.")
            undo_rec = {
                "id": "undo_" + uuid.uuid4().hex[:10],
                "keeper_id": keeper_id,
                "merged_id": merged_id,
                "previous_json": json_dumps({"keeper": dict(keeper), "merged": dict(merged)}),
                "created_at": utc_now_iso(),
            }
            new_keeper = dict(keeper)
            for field in ("domain", "website", "category", "city", "country", "address", "postcode", "phone", "email", "opening_hours", "reg_no", "brand"):
                if not new_keeper.get(field) and merged.get(field):
                    new_keeper[field] = merged[field]
            new_keeper["quality_score"] = compute_quality_score(new_keeper)
            new_keeper["lead_score"] = compute_lead_score(new_keeper)

            new_merged = dict(merged)
            new_merged["merged_into"] = keeper_id

            self.repo.upsert("merge_undos", undo_rec)
            self.repo.upsert("companies", new_keeper)
            self.repo.upsert("companies", new_merged)
            self.merge_undos.set(undo_rec["id"], undo_rec)
            self.query_engine.upsert(new_keeper)
            self.query_engine.upsert(new_merged)
        self.record_event("company_merged", f"Merged {merged['name']} into {keeper['name']}", "company", keeper_id)
        return {"undo_id": undo_rec["id"], "keeper": new_keeper, "merged_id": merged_id}

    def undo_merge(self, undo_id: str) -> dict[str, Any]:
        with self._lock:
            undo_rec = self.merge_undos.get(undo_id)
            if not undo_rec:
                raise KeyError(undo_id)
            prev = json_loads(undo_rec["previous_json"], {})
            keeper = prev["keeper"]
            merged = prev["merged"]
            self.repo.upsert("companies", keeper)
            self.repo.upsert("companies", merged)
            self.repo.delete_by_id("merge_undos", undo_id)
            self.merge_undos.delete(undo_id)
            self.query_engine.upsert(keeper)
            self.query_engine.upsert(merged)
        self.record_event("merge_undone", f"Undid merge {undo_id}", "company", keeper["id"])
        return {"restored": [keeper["id"], merged["id"]]}

    # ------------------------------------------------------------------
    # Leads (Max Binary Heap ranking)
    # ------------------------------------------------------------------
    def list_leads_ranked(self, stage: str = "", limit: int = 100) -> list[dict[str, Any]]:
        with self._lock:
            ft = FilterNode(op="TERM", field="lead_stage", operator="eq", value=stage) if stage else None
            pool = self.query_engine.query(filter_tree=ft)
            heap: BinaryHeap[dict[str, Any]] = BinaryHeap(
                key=lambda r: int(r.get("lead_score") or 0),
                is_max=True,
            )
            for rec in pool:
                heap.push(rec)
            out: list[dict[str, Any]] = []
            while not heap.is_empty() and len(out) < limit:
                out.append(heap.pop())
            return out

    # ------------------------------------------------------------------
    # Phase 8: Evidence-Labeled Relationship Graph
    # ------------------------------------------------------------------
    def _index_company_edges(self, rec: dict[str, Any]) -> None:
        self.graph.add_node(rec["id"])

    def rebuild_evidence_graph(self, persist: bool = False) -> dict[str, int]:
        """Connect companies ONLY from shared factual evidence (never claim ownership)."""
        with self._lock:
            self.graph.clear()
            active = self.query_engine.query()
            by_domain: HashTable[str, DynamicArray[str]] = HashTable()
            by_addr: HashTable[str, DynamicArray[str]] = HashTable()
            by_brand: HashTable[str, DynamicArray[str]] = HashTable()

            for rec in active:
                cid = rec["id"]
                self.graph.add_node(cid)
                dom = normalize_domain(rec.get("domain"))
                if dom:
                    g = by_domain.get(dom)
                    if g is None:
                        g = DynamicArray(initial_capacity=2)
                        by_domain.set(dom, g)
                    g.append(cid)
                addr = normalize_address(rec.get("address"), rec.get("city"), rec.get("postcode"), rec.get("country"))
                if addr and len(addr) >= 8:
                    g = by_addr.get(addr)
                    if g is None:
                        g = DynamicArray(initial_capacity=2)
                        by_addr.set(addr, g)
                    g.append(cid)
                brand = normalize_text(rec.get("brand"))
                if brand and len(brand) >= 2:
                    g = by_brand.get(brand)
                    if g is None:
                        g = DynamicArray(initial_capacity=2)
                        by_brand.set(brand, g)
                    g.append(cid)

            def _connect_group(table: HashTable[str, DynamicArray[str]], edge_type: str) -> None:
                for evidence, ids in table.items():
                    if len(ids) < 2 or len(ids) > 25:
                        continue
                    hub = ids[0]
                    for i in range(1, len(ids)):
                        self.graph.add_edge(hub, ids[i], edge_type, evidence)

            _connect_group(by_domain, "same_domain")
            _connect_group(by_addr, "same_address")
            _connect_group(by_brand, "same_brand")
            if persist:
                self.record_event(
                    "graph_rebuilt",
                    f"Rebuilt graph: {self.graph.node_count()} nodes, {self.graph.edge_count()} edges.",
                )
            return {"nodes": self.graph.node_count(), "edges": self.graph.edge_count()}

    def add_relationship(self, source_id: str, target_id: str, edge_type: str, evidence: str = "") -> dict[str, Any]:
        rel = {
            "id": "rel_" + uuid.uuid4().hex[:10],
            "source_id": source_id,
            "target_id": target_id,
            "edge_type": edge_type,
            "evidence": evidence,
            "created_at": utc_now_iso(),
        }
        with self._lock:
            self.repo.upsert("relationships", rel)
            self.graph.add_edge(source_id, target_id, edge_type, evidence)
        return rel

    def get_relationship_view(
        self,
        center_id: str = "",
        target_id: str = "",
        max_depth: int = 2,
        max_nodes: int = 40,
    ) -> dict[str, Any]:
        with self._lock:
            if not center_id:
                active = self.query_engine.query()
                if not active:
                    return {"nodes": [], "edges": [], "path": [], "component_count": 0, "total_nodes": 0, "total_edges": 0}
                # Pick a node that actually has edges if available
                best = active[0]["id"]
                best_deg = -1
                for rec in active[:200]:
                    deg = len(self.graph.neighbors(rec["id"]))
                    if deg > best_deg:
                        best_deg = deg
                        best = rec["id"]
                center_id = best

            node_ids, edges = self.graph.bfs_subgraph(center_id, max_depth=max_depth, max_nodes=max_nodes)
            nodes = []
            for nid in node_ids:
                rec = self.query_engine.by_id.get(nid)
                if rec:
                    nodes.append({
                        "id": nid,
                        "name": rec.get("name", nid),
                        "domain": rec.get("domain", ""),
                        "city": rec.get("city", ""),
                        "country": rec.get("country", ""),
                        "is_center": nid == center_id,
                    })
            path = self.graph.shortest_path(center_id, target_id) if target_id else []
            comps = self.graph.connected_components()
            return {
                "center_id": center_id,
                "nodes": nodes,
                "edges": edges,
                "path": path,
                "component_count": len(comps),
                "total_nodes": self.graph.node_count(),
                "total_edges": self.graph.edge_count(),
            }

    # ------------------------------------------------------------------
    # Crawler Management & Website Analyzer
    # ------------------------------------------------------------------
    def _persist_job(self, job: CrawlJobState) -> None:
        with self._lock:
            self.jobs.set(job.id, job)
            self.repo.upsert("crawl_jobs", job.to_db_row())

    def _ingest_crawled_page(self, job: CrawlJobState, page: dict[str, Any]) -> None:
        url = (page.get("url") or "").strip()
        if not url:
            return
        domain = normalize_domain(url)
        if not domain:
            return
        title = (page.get("title") or "").strip()
        raw_name = title if title else domain
        raw = {
            "name": raw_name,
            "website": url,
            "domain": domain,
            "source_url": url,
            "source_name": "web_crawler",
            "fetched_at": page.get("fetched_at") or utc_now_iso(),
        }
        rec = normalize_company_record(raw, default_source="web_crawler")
        if rec is None:
            return
        with self._lock:
            existing = self.query_engine.by_id.get(rec["id"])
            if existing is not None and not existing.get("deleted"):
                # Do not overwrite existing company fields or create duplicates
                if not existing.get("source_url"):
                    updated = dict(existing)
                    updated["source_url"] = url
                    updated["fetched_at"] = rec["fetched_at"]
                    self.repo.upsert("companies", updated)
                    self.query_engine.upsert(updated)
                return
            self.repo.upsert("companies", rec)
            self.query_engine.upsert(rec)
            self._index_company_edges(rec)

    def dispatch_crawl(self, cfg: CrawlConfig) -> dict[str, Any]:
        job = new_crawl_job(cfg)
        self._persist_job(job)
        runner = CrawlRunner(job, on_persist=self._persist_job, on_page=self._ingest_crawled_page)
        self.runners[job.id] = runner
        runner.start()
        self.record_event("crawl_dispatched", f"Dispatched {job.mode.upper()} crawl: {job.seed_url}", "crawl_job", job.id)
        return job.to_public_dict()

    def control_crawl(self, job_id: str, action: str) -> dict[str, Any]:
        with self._lock:
            job = self.jobs.get(job_id)
            if not job:
                raise KeyError(job_id)
            runner = self.runners.get(job_id)
            if runner is None:
                runner = CrawlRunner(job, on_persist=self._persist_job, on_page=self._ingest_crawled_page)
                self.runners[job_id] = runner
        if action == "pause":
            runner.pause()
        elif action == "resume":
            runner.resume()
        elif action == "stop":
            runner.stop()
        else:
            raise ValueError(f"Unsupported action: {action}")
        self.record_event(f"crawl_{action}", f"Crawl job {job_id}: {action}", "crawl_job", job_id)
        return job.to_public_dict()

    def list_crawl_jobs(self) -> list[dict[str, Any]]:
        with self._lock:
            items = [j.to_public_dict() for j in self.jobs.values()]
        items, _ = multi_level_sort(items, [(lambda r: r.get("created_at", ""), True)])
        return items

    def get_crawl_job(self, job_id: str) -> Optional[dict[str, Any]]:
        with self._lock:
            job = self.jobs.get(job_id)
            return job.to_public_dict() if job else None

    def analyze_site_links(self, job_id: str = "") -> dict[str, Any]:
        with self._lock:
            if job_id:
                job = self.jobs.get(job_id)
                jobs = [job] if job else []
            else:
                jobs = list(self.jobs.values())
        link_graph = Graph(directed=True)
        pages_out = []
        for job in jobs:
            for p in job.pages:
                u = p.get("url", "")
                if not u:
                    continue
                link_graph.add_node(u)
                pages_out.append({"url": u, "title": p.get("title", ""), "depth": p.get("depth", 0), "out_links": len(p.get("links", []))})
                host = urlparse(u).hostname
                for dst in p.get("links", []):
                    if urlparse(dst).hostname == host:
                        link_graph.add_edge(u, dst, "internal_link", job.id)
        return {
            "node_count": link_graph.node_count(),
            "edge_count": link_graph.edge_count(),
            "pages": pages_out[:100],
        }

    # ------------------------------------------------------------------
    # Collections, Campaigns, and Min-Heap Task Scheduler
    # ------------------------------------------------------------------
    def save_collection(self, name: str, description: str = "", company_ids: list[str] | None = None, query: dict | None = None) -> dict[str, Any]:
        col = {
            "id": "col_" + uuid.uuid4().hex[:10],
            "name": name.strip(),
            "description": description.strip(),
            "company_ids_json": json_dumps(company_ids or []),
            "query_json": json_dumps(query or {}),
            "created_at": utc_now_iso(),
        }
        with self._lock:
            self.repo.upsert("collections", col)
            view = dict(col)
            view["company_ids"] = company_ids or []
            view["query"] = query or {}
            self.collections.set(col["id"], view)
        self.record_event("collection_saved", f"Saved collection: {col['name']}", "collection", col["id"])
        return view

    def list_collections(self) -> list[dict[str, Any]]:
        with self._lock:
            return list(self.collections.values())

    def create_campaign(
        self,
        name: str,
        description: str = "",
        target_category: str = "",
        target_country: str = "",
        seed_url: str = "",
    ) -> dict[str, Any]:
        if not name.strip():
            raise ValueError("Campaign name is required.")
        camp = {
            "id": "cmpg_" + uuid.uuid4().hex[:10],
            "name": name.strip(),
            "description": description.strip(),
            "target_category": target_category.strip(),
            "target_country": target_country.strip(),
            "seed_url": seed_url.strip(),
            "job_ids_json": "[]",
            "status": "active",
            "created_at": utc_now_iso(),
        }
        with self._lock:
            self.repo.upsert("campaigns", camp)
            self.campaigns.set(camp["id"], camp)
        self.record_event("campaign_created", f"Created campaign: {camp['name']}", "campaign", camp["id"])
        return dict(camp)

    def list_campaigns(self) -> list[dict[str, Any]]:
        with self._lock:
            items = []
            for c in self.campaigns.values():
                d = dict(c)
                job_ids = json_loads(d.get("job_ids_json"), [])
                d["job_ids"] = job_ids
                fetched = 0
                failed = 0
                for jid in job_ids:
                    j = self.jobs.get(jid)
                    if j:
                        fetched += j.pages_fetched
                        failed += j.pages_failed
                d["pages_fetched"] = fetched
                d["pages_failed"] = failed
                items.append(d)
        items, _ = multi_level_sort(items, [(lambda r: r.get("created_at", ""), True)])
        return items

    def run_campaign(
        self,
        campaign_id: str,
        seed_url: str = "",
        mode: str = "bfs",
        max_depth: int = 1,
        max_pages: int = 10,
    ) -> dict[str, Any]:
        with self._lock:
            camp = self.campaigns.get(campaign_id)
            if not camp:
                raise KeyError(campaign_id)
            url = (seed_url or camp.get("seed_url") or "").strip()
            if not url:
                raise ValueError("A seed URL is required to run a campaign crawl.")
        cfg = CrawlConfig(
            seed_url=url,
            mode=mode if mode in ("bfs", "dfs") else "bfs",
            max_depth=max(0, min(5, int(max_depth))),
            max_pages=max(1, min(200, int(max_pages))),
            respect_robots=True,
            allow_private_ips=False,
        )
        job = self.dispatch_crawl(cfg)
        with self._lock:
            camp = self.campaigns.get(campaign_id)
            assert camp is not None
            job_ids = json_loads(camp.get("job_ids_json"), [])
            job_ids.append(job["id"])
            camp["seed_url"] = url
            camp["job_ids_json"] = json_dumps(job_ids)
            camp["status"] = "running"
            self.repo.upsert("campaigns", camp)
            self.campaigns.set(campaign_id, camp)
        self.record_event("campaign_run", f"Campaign '{camp['name']}' dispatched job {job['id']}", "campaign", campaign_id)
        return {"campaign": dict(camp), "job": job}

    def get_campaign_results(self, campaign_id: str) -> dict[str, Any]:
        with self._lock:
            camp = self.campaigns.get(campaign_id)
            if not camp:
                raise KeyError(campaign_id)
            job_ids = json_loads(camp.get("job_ids_json"), [])
            jobs_out = []
            pages_fetched = 0
            pages_failed = 0
            for jid in job_ids:
                j = self.jobs.get(jid)
                if j:
                    pub = j.to_public_dict()
                    jobs_out.append(pub)
                    pages_fetched += j.pages_fetched
                    pages_failed += j.pages_failed
            return {
                "campaign": dict(camp),
                "jobs": jobs_out,
                "summary": {
                    "job_count": len(jobs_out),
                    "pages_fetched": pages_fetched,
                    "pages_failed": pages_failed,
                },
            }

    def list_merge_undos(self) -> list[dict[str, Any]]:
        with self._lock:
            items = [
                {
                    "id": u["id"],
                    "keeper_id": u["keeper_id"],
                    "merged_id": u["merged_id"],
                    "created_at": u.get("created_at", ""),
                }
                for u in self.merge_undos.values()
            ]
        items, _ = multi_level_sort(items, [(lambda r: r.get("created_at", ""), True)])
        return items

    def add_schedule(
        self,
        name: str,
        seed_url: str,
        interval_seconds: int = 3600,
        priority: int = 5,
        mode: str = "bfs",
        missed_policy: str = "run_once",
    ) -> dict[str, Any]:
        now_ts = time.time()
        sched = {
            "id": "sch_" + uuid.uuid4().hex[:10],
            "name": name.strip(),
            "seed_url": seed_url.strip(),
            "mode": mode,
            "max_depth": 1,
            "max_pages": 10,
            "interval_seconds": max(10, int(interval_seconds)),
            "priority": int(priority),
            "next_run_ts": now_ts + max(10, int(interval_seconds)),
            "last_run_ts": 0.0,
            "missed_policy": missed_policy if missed_policy in ("skip", "run_once") else "run_once",
            "enabled": 1,
        }
        with self._lock:
            self.repo.upsert("schedules", sched)
            self.schedules.set(sched["id"], sched)
            self.schedule_heap.push((sched["next_run_ts"], sched["priority"], sched["id"]))
        self.record_event("schedule_created", f"Scheduled task: {sched['name']}", "schedule", sched["id"])
        return sched

    def list_schedules(self) -> list[dict[str, Any]]:
        with self._lock:
            ordered = self.schedule_heap.to_sorted_list()
            seen = HashSet[str]()
            out: list[dict[str, Any]] = []
            for _, _, sid in ordered:
                if seen.contains(sid):
                    continue
                s = self.schedules.get(sid)
                if s:
                    seen.add(sid)
                    out.append(dict(s))
            return out

    def run_due_schedules(self, now_ts: Optional[float] = None) -> list[dict[str, Any]]:
        """Pop and run due schedules from the min-heap."""
        now = time.time() if now_ts is None else now_ts
        to_dispatch: list[tuple[dict[str, Any], CrawlConfig]] = []
        with self._lock:
            while not self.schedule_heap.is_empty():
                next_ts, priority, sid = self.schedule_heap.peek()
                if next_ts > now:
                    break
                self.schedule_heap.pop()
                sched = self.schedules.get(sid)
                if not sched or not sched.get("enabled"):
                    continue
                # Ignore stale heap entries superseded by a newer update
                if abs(float(sched.get("next_run_ts") or 0) - next_ts) > 1e-6:
                    continue
                interval = max(10, int(sched.get("interval_seconds") or 3600))
                if sched.get("missed_policy") == "skip" and (now - next_ts) > interval:
                    missed_steps = int((now - next_ts) // interval) + 1
                    sched["next_run_ts"] = next_ts + missed_steps * interval
                    self.repo.upsert("schedules", sched)
                    self.schedule_heap.push((sched["next_run_ts"], int(sched.get("priority") or 5), sid))
                    self.record_event(
                        "schedule_skipped",
                        f"Skipped missed schedule run: {sched['name']}",
                        "schedule",
                        sid,
                    )
                    continue
                # Avoid overlapping runs for the same schedule
                sched["last_run_ts"] = now
                sched["next_run_ts"] = now + interval
                self.repo.upsert("schedules", sched)
                self.schedule_heap.push((sched["next_run_ts"], int(sched.get("priority") or 5), sid))
                cfg = CrawlConfig(
                    seed_url=sched["seed_url"],
                    mode=sched.get("mode", "bfs"),
                    max_depth=int(sched.get("max_depth", 1)),
                    max_pages=int(sched.get("max_pages", 10)),
                    respect_robots=True,
                    allow_private_ips=False,
                )
                to_dispatch.append((dict(sched), cfg))

        dispatched_jobs: list[dict[str, Any]] = []
        for sched_snap, cfg in to_dispatch:
            job = self.dispatch_crawl(cfg)
            self.record_event(
                "schedule_ran",
                f"Executed schedule '{sched_snap['name']}' as job {job['id']}",
                "schedule",
                sched_snap["id"],
            )
            dispatched_jobs.append(job)
        return dispatched_jobs

    def start_scheduler_worker(self, poll_seconds: float = 2.0) -> None:
        if self._scheduler_thread and self._scheduler_thread.is_alive():
            return
        self._scheduler_stop.clear()

        def _loop() -> None:
            while not self._scheduler_stop.is_set():
                try:
                    self.run_due_schedules()
                except Exception:
                    pass
                self._scheduler_stop.wait(timeout=poll_seconds)

        self._scheduler_thread = threading.Thread(target=_loop, daemon=True, name="orvik-scheduler")
        self._scheduler_thread.start()

    def stop_scheduler_worker(self) -> None:
        self._scheduler_stop.set()
        if self._scheduler_thread and self._scheduler_thread.is_alive():
            self._scheduler_thread.join(timeout=2.0)
        self._scheduler_thread = None

    # ------------------------------------------------------------------
    # Phase 10: HashTable Aggregates & Formula-Neutralized Export
    # ------------------------------------------------------------------
    def dashboard_stats(self) -> dict[str, Any]:
        with self._lock:
            active = self.query_engine.query()
            by_country: HashTable[str, int] = HashTable()
            by_category: HashTable[str, int] = HashTable()
            by_stage: HashTable[str, int] = HashTable()
            by_source: HashTable[str, int] = HashTable()
            quality_sum = 0
            with_domain = 0
            with_email = 0
            with_phone = 0
            qualified_leads = 0

            for rec in active:
                quality_sum += int(rec.get("quality_score") or 0)
                if rec.get("domain"):
                    with_domain += 1
                if rec.get("email"):
                    with_email += 1
                if rec.get("phone"):
                    with_phone += 1
                if rec.get("lead_stage") == "Qualified":
                    qualified_leads += 1
                c = rec.get("country") or "Unknown"
                by_country.set(c, (by_country.get(c, 0) or 0) + 1)
                cat = rec.get("category") or "Uncategorized"
                by_category.set(cat, (by_category.get(cat, 0) or 0) + 1)
                st = rec.get("lead_stage") or "New"
                by_stage.set(st, (by_stage.get(st, 0) or 0) + 1)
                src = rec.get("source_name") or "unknown"
                by_source.set(src, (by_source.get(src, 0) or 0) + 1)

            successful_crawls = 0
            for j in self.jobs.values():
                if j.status == "completed":
                    successful_crawls += 1

            active_campaigns = 0
            for camp in self.campaigns.values():
                if camp.get("status") in ("active", "running"):
                    active_campaigns += 1

            country_rows, _ = multi_level_sort(
                [{"key": k, "count": v} for k, v in by_country.items()],
                [(lambda r: r["count"], True)],
            )
            cat_rows, _ = multi_level_sort(
                [{"key": k, "count": v} for k, v in by_category.items()],
                [(lambda r: r["count"], True)],
            )
            source_rows, _ = multi_level_sort(
                [{"key": k, "count": v} for k, v in by_source.items()],
                [(lambda r: r["count"], True)],
            )

            total = len(active)
            return {
                "total_companies": total,
                "active_campaigns": active_campaigns,
                "qualified_leads": qualified_leads,
                "successful_crawls": successful_crawls,
                "avg_quality": round(quality_sum / total, 1) if total else 0.0,
                "with_domain": with_domain,
                "with_email": with_email,
                "with_phone": with_phone,
                "crawl_jobs": len(self.jobs),
                "collections": len(self.collections),
                "graph_nodes": self.graph.node_count(),
                "graph_edges": self.graph.edge_count(),
                "by_country": country_rows,
                "by_category": cat_rows,
                "by_stage": [{"key": k, "count": v} for k, v in by_stage.items()],
                "by_source": source_rows,
                "recent_campaigns": self.list_campaigns()[:5],
                "recent_events": self.list_timeline(limit=6),
            }

    def export_companies_csv(self, records: list[dict[str, Any]]) -> str:
        cols = [
            "id", "name", "domain", "website", "category", "city", "country",
            "address", "postcode", "phone", "email", "reg_no", "brand",
            "quality_score", "lead_score", "lead_stage", "source_name", "source_url", "fetched_at",
        ]
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(cols)
        for rec in records:
            writer.writerow([neutralize_csv_cell(rec.get(c, "")) for c in cols])
        return buf.getvalue()
