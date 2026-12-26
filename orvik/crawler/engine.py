"""Background web crawler using hand-written Queue (BFS), Stack (DFS), and HashSet.

States: queued, running, paused, stopped, completed, failed.
Supports pause, resume, stop, retry/backoff, robots.txt, SSRF guard, and frontier persistence.
"""

from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

from orvik.core.structures import HashSet, Queue, Stack
from orvik.crawler.robots import RobotsCache, is_private_or_local_host, normalize_url
from orvik.storage.database import json_dumps, json_loads
from orvik.storage.ingest import utc_now_iso


@dataclass
class CrawlConfig:
    seed_url: str
    mode: str = "bfs"  # bfs | dfs
    max_depth: int = 2
    max_pages: int = 25
    max_domains: int = 1
    rate_limit_ms: int = 200
    timeout_sec: float = 5.0
    max_retries: int = 2
    respect_robots: bool = True
    allow_private_ips: bool = False  # True ONLY for local unit-test fake websites


@dataclass
class CrawlJobState:
    id: str
    seed_url: str
    mode: str = "bfs"
    max_depth: int = 2
    max_pages: int = 25
    max_domains: int = 1
    rate_limit_ms: int = 200
    status: str = "queued"
    pages_fetched: int = 0
    pages_failed: int = 0
    error_count: int = 0
    frontier: list[dict[str, Any]] = field(default_factory=list)
    visited: list[str] = field(default_factory=list)
    pages: list[dict[str, Any]] = field(default_factory=list)
    logs: list[dict[str, str]] = field(default_factory=list)
    created_at: str = ""
    updated_at: str = ""
    allow_private_ips: bool = False
    respect_robots: bool = True
    timeout_sec: float = 5.0
    max_retries: int = 2

    def to_db_row(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "seed_url": self.seed_url,
            "mode": self.mode,
            "max_depth": self.max_depth,
            "max_pages": self.max_pages,
            "max_domains": self.max_domains,
            "rate_limit_ms": self.rate_limit_ms,
            "status": self.status,
            "pages_fetched": self.pages_fetched,
            "pages_failed": self.pages_failed,
            "error_count": self.error_count,
            "frontier_json": json_dumps(self.frontier),
            "visited_json": json_dumps(self.visited),
            "pages_json": json_dumps(self.pages),
            "log_json": json_dumps(self.logs[-200:]),
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "seed_url": self.seed_url,
            "mode": self.mode,
            "max_depth": self.max_depth,
            "max_pages": self.max_pages,
            "max_domains": self.max_domains,
            "rate_limit_ms": self.rate_limit_ms,
            "status": self.status,
            "pages_fetched": self.pages_fetched,
            "pages_failed": self.pages_failed,
            "error_count": self.error_count,
            "frontier_size": len(self.frontier),
            "visited_count": len(self.visited),
            "pages_count": len(self.pages),
            "logs": self.logs[-50:],
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_db_row(cls, row: dict[str, Any]) -> CrawlJobState:
        return cls(
            id=row["id"],
            seed_url=row["seed_url"],
            mode=row.get("mode", "bfs"),
            max_depth=int(row.get("max_depth", 2)),
            max_pages=int(row.get("max_pages", 25)),
            max_domains=int(row.get("max_domains", 1)),
            rate_limit_ms=int(row.get("rate_limit_ms", 200)),
            status=row.get("status", "queued"),
            pages_fetched=int(row.get("pages_fetched", 0)),
            pages_failed=int(row.get("pages_failed", 0)),
            error_count=int(row.get("error_count", 0)),
            frontier=json_loads(row.get("frontier_json"), []),
            visited=json_loads(row.get("visited_json"), []),
            pages=json_loads(row.get("pages_json"), []),
            logs=json_loads(row.get("log_json"), []),
            created_at=row.get("created_at", ""),
            updated_at=row.get("updated_at", ""),
        )


class CrawlRunner:
    """Executes one crawl job using custom Queue/Stack/HashSet with live persistence."""

    def __init__(
        self,
        job: CrawlJobState,
        on_persist: Callable[[CrawlJobState], None] | None = None,
        on_page: Callable[[CrawlJobState, dict[str, Any]], None] | None = None,
    ) -> None:
        self.job = job
        self.on_persist = on_persist
        self.on_page = on_page
        self._pause_event = threading.Event()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._robots = RobotsCache(timeout=job.timeout_sec)

    def _log(self, msg: str) -> None:
        self.job.logs.append({"ts": utc_now_iso(), "msg": msg})
        if len(self.job.logs) > 300:
            self.job.logs = self.job.logs[-200:]

    def _save(self) -> None:
        self.job.updated_at = utc_now_iso()
        if self.on_persist:
            self.on_persist(self.job)

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._pause_event.clear()
        self._thread = threading.Thread(target=self.run_sync, daemon=True)
        self._thread.start()

    def pause(self) -> None:
        self._pause_event.set()
        if self.job.status == "running":
            self.job.status = "paused"
            self._log("Job paused by user.")
            self._save()

    def resume(self) -> None:
        self._pause_event.clear()
        if self.job.status == "paused":
            self.job.status = "running"
            self._log("Job resumed.")
            self._save()
            if not (self._thread and self._thread.is_alive()):
                self.start()

    def stop(self) -> None:
        self._stop_event.set()
        self._pause_event.clear()
        self.job.status = "stopped"
        self._log("Job stopped by user.")
        self._save()

    def join(self, timeout: float = 10.0) -> None:
        if self._thread:
            self._thread.join(timeout=timeout)

    def run_sync(self) -> CrawlJobState:
        job = self.job
        seed = normalize_url(job.seed_url)
        if not seed:
            job.status = "failed"
            job.error_count += 1
            self._log(f"Invalid seed URL: {job.seed_url}")
            self._save()
            return job
        if not job.allow_private_ips and is_private_or_local_host(seed):
            job.status = "failed"
            job.error_count += 1
            self._log(f"Blocked private/local seed URL (SSRF guard): {seed}")
            self._save()
            return job

        # Restore visited HashSet & frontier Queue/Stack
        visited = HashSet[str]()
        for u in job.visited:
            visited.add(u)

        allowed_domains = HashSet[str]()
        for p in job.pages:
            host = (urlparse(p.get("url", "")).hostname or "").lower()
            if host:
                allowed_domains.add(host)
        seed_host = (urlparse(seed).hostname or "").lower()
        if seed_host:
            allowed_domains.add(seed_host)

        use_dfs = job.mode.lower() == "dfs"
        queue: Queue[tuple[str, int]] = Queue()
        stack: Stack[tuple[str, int]] = Stack()

        if job.frontier:
            for item in job.frontier:
                pair = (item["url"], int(item["depth"]))
                if use_dfs:
                    stack.push(pair)
                else:
                    queue.enqueue(pair)
        elif not visited.contains(seed):
            if use_dfs:
                stack.push((seed, 0))
            else:
                queue.enqueue((seed, 0))

        job.status = "running"
        self._log(f"Started {job.mode.upper()} crawl from {seed}")
        self._save()

        def _frontier_empty() -> bool:
            return stack.is_empty() if use_dfs else queue.is_empty()

        def _pop_frontier() -> tuple[str, int]:
            return stack.pop() if use_dfs else queue.dequeue()

        def _push_frontier(url: str, depth: int) -> None:
            if use_dfs:
                stack.push((url, depth))
            else:
                queue.enqueue((url, depth))

        def _sync_frontier_snapshot() -> None:
            items = stack.to_list() if use_dfs else queue.to_list()
            job.frontier = [{"url": u, "depth": d} for u, d in items]
            job.visited = visited.to_list()

        try:
            while not _frontier_empty() and job.pages_fetched < job.max_pages:
                if self._stop_event.is_set():
                    _sync_frontier_snapshot()
                    job.status = "stopped"
                    self._save()
                    return job
                while self._pause_event.is_set():
                    _sync_frontier_snapshot()
                    job.status = "paused"
                    self._save()
                    time.sleep(0.05)
                    if self._stop_event.is_set():
                        job.status = "stopped"
                        self._save()
                        return job
                if job.status != "running":
                    job.status = "running"

                url, depth = _pop_frontier()
                if visited.contains(url):
                    continue
                if not job.allow_private_ips and is_private_or_local_host(url):
                    visited.add(url)
                    self._log(f"Blocked private host: {url}")
                    continue
                if job.respect_robots and not self._robots.can_fetch(url):
                    visited.add(url)
                    self._log(f"Skipped by robots.txt: {url}")
                    continue

                visited.add(url)
                page_data = self._fetch_with_retry(url, depth)
                if page_data is None:
                    job.pages_failed += 1
                    job.error_count += 1
                else:
                    job.pages_fetched += 1
                    job.pages.append(page_data)
                    if self.on_page:
                        self.on_page(job, page_data)
                    if depth < job.max_depth:
                        for link in page_data.get("links", []):
                            if visited.contains(link):
                                continue
                            lhost = (urlparse(link).hostname or "").lower()
                            if not lhost:
                                continue
                            if not allowed_domains.contains(lhost):
                                if len(allowed_domains) >= job.max_domains:
                                    continue
                                allowed_domains.add(lhost)
                            _push_frontier(link, depth + 1)

                _sync_frontier_snapshot()
                self._save()
                if job.rate_limit_ms > 0 and not _frontier_empty() and job.pages_fetched < job.max_pages:
                    time.sleep(job.rate_limit_ms / 1000.0)

            _sync_frontier_snapshot()
            job.status = "completed"
            self._log(f"Completed: {job.pages_fetched} fetched, {job.pages_failed} failed.")
            self._save()
            return job
        except Exception as exc:
            _sync_frontier_snapshot()
            job.status = "failed"
            job.error_count += 1
            self._log(f"Crawler error: {exc}")
            self._save()
            return job

    def _fetch_with_retry(self, url: str, depth: int) -> dict[str, Any] | None:
        job = self.job
        headers = {"User-Agent": "ORVIK-Bot/1.0"}
        for attempt in range(job.max_retries + 1):
            try:
                resp = requests.get(
                    url,
                    timeout=job.timeout_sec,
                    headers=headers,
                    allow_redirects=True,
                )
                if resp.status_code == 429 and attempt < job.max_retries:
                    backoff = 0.05 * (2 ** attempt)
                    self._log(f"429 on {url}, backing off {backoff:.2f}s")
                    time.sleep(backoff)
                    continue
                if resp.status_code >= 400:
                    self._log(f"HTTP {resp.status_code} on {url}")
                    return None
                final_url = normalize_url(resp.url) or url
                ctype = resp.headers.get("Content-Type", "")
                if "html" not in ctype.lower() and "<html" not in resp.text[:200].lower():
                    return {
                        "url": final_url,
                        "depth": depth,
                        "status_code": resp.status_code,
                        "title": "",
                        "links": [],
                        "fetched_at": utc_now_iso(),
                    }
                soup = BeautifulSoup(resp.text, "html.parser")
                title = (soup.title.string or "").strip() if soup.title and soup.title.string else ""
                links: list[str] = []
                seen_links = HashSet[str]()
                for a in soup.find_all("a", href=True):
                    norm = normalize_url(str(a["href"]), base_url=final_url)
                    if norm and not seen_links.contains(norm):
                        seen_links.add(norm)
                        links.append(norm)
                return {
                    "url": final_url,
                    "depth": depth,
                    "status_code": resp.status_code,
                    "title": title[:200],
                    "links": links,
                    "fetched_at": utc_now_iso(),
                }
            except requests.RequestException as exc:
                if attempt < job.max_retries:
                    time.sleep(0.05 * (2 ** attempt))
                    continue
                self._log(f"Failed {url}: {exc}")
                return None
        return None


def new_crawl_job(cfg: CrawlConfig) -> CrawlJobState:
    now = utc_now_iso()
    return CrawlJobState(
        id="job_" + uuid.uuid4().hex[:10],
        seed_url=cfg.seed_url,
        mode=cfg.mode,
        max_depth=cfg.max_depth,
        max_pages=cfg.max_pages,
        max_domains=cfg.max_domains,
        rate_limit_ms=cfg.rate_limit_ms,
        status="queued",
        created_at=now,
        updated_at=now,
        allow_private_ips=cfg.allow_private_ips,
        respect_robots=cfg.respect_robots,
        timeout_sec=cfg.timeout_sec,
        max_retries=cfg.max_retries,
    )
