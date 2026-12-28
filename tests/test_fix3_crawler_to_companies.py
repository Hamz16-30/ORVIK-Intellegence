"""Failing test for Fix 3: crawled pages become deduplicated company records with source_url and no invented fields."""

from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from orvik.crawler.engine import CrawlConfig
from orvik.services.platform import OrvikPlatform


class _SiteHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:  # noqa: A002
        return

    def do_GET(self) -> None:  # noqa: N802
        if self.path == "/robots.txt":
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"User-agent: *\nAllow: /\n")
            return
        if self.path == "/":
            body = b"<html><head><title>Kestrel Systems</title></head><body><a href='/about'>About</a></body></html>"
        elif self.path == "/about":
            body = b"<html><head><title>About - Kestrel Systems</title></head><body>Info</body></html>"
        else:
            self.send_response(404)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(body)


def test_crawled_pages_create_deduplicated_company_without_invented_fields(tmp_path: Path):
    server = HTTPServer(("127.0.0.1", 0), _SiteHandler)
    port = server.server_address[1]
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    base = f"http://127.0.0.1:{port}"
    plat = OrvikPlatform(db_path=tmp_path / "crawl_cmp.db")
    try:
        cfg = CrawlConfig(
            seed_url=base + "/",
            mode="bfs",
            max_depth=1,
            max_pages=5,
            rate_limit_ms=0,
            respect_robots=False,
            allow_private_ips=True,
        )
        job = plat.dispatch_crawl(cfg)
        plat.runners[job["id"]].join(timeout=5.0)

        listing = plat.list_companies()
        assert listing["total"] == 1
        rec = listing["items"][0]
        assert rec["name"] == "Kestrel Systems"
        assert rec["source_url"].startswith(base)
        assert rec["source_name"] == "web_crawler"
        # Missing fields must NOT be invented
        assert rec["city"] == ""
        assert rec["country"] == ""
        assert rec["phone"] == ""
        assert rec["email"] == ""
        assert rec["category"] == ""
    finally:
        plat.close()
        server.shutdown()
