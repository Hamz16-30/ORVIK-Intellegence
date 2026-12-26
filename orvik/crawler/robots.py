"""robots.txt checks, URL normalization, and SSRF private-IP protection."""

from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urldefrag, urljoin, urlparse, urlunparse
from urllib.robotparser import RobotFileParser

import requests


def normalize_url(url: str, base_url: str | None = None) -> str:
    """Resolve relative links, strip fragments, lowercase scheme/host."""
    joined = urljoin(base_url, url) if base_url else url
    clean, _ = urldefrag(joined.strip())
    parsed = urlparse(clean)
    if parsed.scheme.lower() not in ("http", "https"):
        return ""
    scheme = parsed.scheme.lower()
    host = (parsed.hostname or "").lower()
    if not host:
        return ""
    port = parsed.port
    if (scheme == "http" and port == 80) or (scheme == "https" and port == 443) or port is None:
        netloc = host
    else:
        netloc = f"{host}:{port}"
    path = parsed.path or "/"
    return urlunparse((scheme, netloc, path, "", parsed.query, ""))


def is_private_or_local_host(url: str) -> bool:
    """Return True if URL resolves to loopback, private, link-local, or reserved IP."""
    parsed = urlparse(url)
    host = parsed.hostname
    if not host:
        return True
    if host.lower() in ("localhost", "localhost.localdomain"):
        return True
    try:
        ip = ipaddress.ip_address(host)
        return ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast
    except ValueError:
        pass
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        return False
    for info in infos:
        addr = info[4][0]
        try:
            ip = ipaddress.ip_address(addr)
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
                return True
        except ValueError:
            continue
    return False


class RobotsCache:
    """Minimal per-origin robots.txt cache."""

    def __init__(self, user_agent: str = "ORVIK-Bot/1.0", timeout: float = 5.0) -> None:
        self.user_agent = user_agent
        self.timeout = timeout
        self._parsers: dict[str, RobotFileParser | None] = {}

    def can_fetch(self, url: str) -> bool:
        parsed = urlparse(url)
        origin = f"{parsed.scheme}://{parsed.netloc}"
        if origin not in self._parsers:
            robots_url = f"{origin}/robots.txt"
            rp = RobotFileParser()
            try:
                resp = requests.get(
                    robots_url,
                    timeout=self.timeout,
                    headers={"User-Agent": self.user_agent},
                )
                if resp.status_code == 200:
                    rp.parse(resp.text.splitlines())
                    self._parsers[origin] = rp
                else:
                    self._parsers[origin] = None
            except Exception:
                self._parsers[origin] = None
        parser = self._parsers[origin]
        if parser is None:
            return True
        return parser.can_fetch(self.user_agent, url)
