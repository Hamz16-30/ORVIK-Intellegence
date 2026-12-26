"""Tests for Phase 4 web crawler against a local fake HTTP server."""

from __future__ import annotations

import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

from orvik.crawler.engine import CrawlConfig, CrawlJobState, CrawlRunner, new_crawl_job


class _FakeHandler(BaseHTTPRequestHandler):
    rate_limit_hits = 0

    def log_message(self, format: str, *args) -> None:  # noqa: A002
        return

    def do_GET(self) -> None:  # noqa: N802
        if self.path == "/robots.txt":
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.end_headers()
            self.wfile.write(b"User-agent: *\nDisallow: /secret\n")
            return
        if self.path == "/":
            body = (
                "<html><head><title>Home</title></head><body>"
                "<a href='/about'>About</a>"
                "<a href='/redir'>Redirect</a>"
                "<a href='/missing'>404</a>"
                "<a href='/flaky'>429</a>"
                "<a href='/secret'>Blocked</a>"
                "<a href='/'>Loop</a>"
                "</body></html>"
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path == "/about":
            # Malformed HTML intentionally
            body = b"<html><title>About Page<body><a href='/'>Back</a><div>Unclosed"
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path == "/redir":
            self.send_response(302)
            self.send_header("Location", "/about")
            self.end_headers()
            return
        if self.path == "/flaky":
            _FakeHandler.rate_limit_hits += 1
            if _FakeHandler.rate_limit_hits == 1:
                self.send_response(429)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(b"<html><title>Recovered</title></html>")
            return
        if self.path == "/secret":
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(b"<html><title>Secret</title></html>")
            return
        self.send_response(404)
        self.end_headers()


def _start_server() -> tuple[HTTPServer, str]:
    server = HTTPServer(("127.0.0.1", 0), _FakeHandler)
    port = server.server_address[1]
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    return server, f"http://127.0.0.1:{port}"


def test_crawler_ssrf_blocks_localhost_by_default():
    job = new_crawl_job(CrawlConfig(seed_url="http://127.0.0.1:9999/", allow_private_ips=False))
    runner = CrawlRunner(job)
    result = runner.run_sync()
    assert result.status == "failed"
    assert any("SSRF" in entry["msg"] for entry in result.logs)


def test_crawler_bfs_loops_redirects_404_429_robots_and_resume():
    _FakeHandler.rate_limit_hits = 0
    server, base = _start_server()
    try:
        snapshots: list[dict] = []
        job = new_crawl_job(
            CrawlConfig(
                seed_url=base + "/",
                mode="bfs",
                max_depth=2,
                max_pages=20,
                max_domains=1,
                rate_limit_ms=0,
                respect_robots=True,
                allow_private_ips=True,
            )
        )
        runner = CrawlRunner(job, on_persist=lambda j: snapshots.append(j.to_db_row()))
        done = runner.run_sync()
        assert done.status == "completed"
        urls = {p["url"] for p in done.pages}
        assert base + "/" in urls
        assert base + "/about" in urls
        assert base + "/flaky" in urls  # Recovered after 429 retry
        assert base + "/secret" not in urls  # Disallowed by robots.txt
        assert done.pages_failed >= 1  # /missing returned 404
        assert len(snapshots) > 0

        # Resume from persisted DB row must not refetch already visited pages
        restored = CrawlJobState.from_db_row(snapshots[-1])
        restored.allow_private_ips = True
        prev_fetched = restored.pages_fetched
        runner2 = CrawlRunner(restored)
        done2 = runner2.run_sync()
        assert done2.status == "completed"
        assert done2.pages_fetched == prev_fetched
    finally:
        server.shutdown()


def test_crawler_dfs_and_stop():
    server, base = _start_server()
    try:
        job = new_crawl_job(
            CrawlConfig(
                seed_url=base + "/",
                mode="dfs",
                max_depth=2,
                max_pages=10,
                rate_limit_ms=100,
                respect_robots=False,
                allow_private_ips=True,
            )
        )
        runner = CrawlRunner(job)
        runner.start()
        time.sleep(0.05)
        runner.stop()
        runner.join(timeout=5.0)
        assert job.status == "stopped"
    finally:
        server.shutdown()
