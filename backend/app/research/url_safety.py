"""SSRF protection helpers for website research.

Blocks non-HTTP(S) schemes, localhost, private/loopback/link-local/reserved
address ranges and cloud metadata endpoints. Every redirect hop is validated
against the same rules, including the DNS-resolved addresses.
"""

import ipaddress
import socket
from urllib.parse import urljoin, urlsplit

import httpx


class UnsafeUrlError(ValueError):
    """Raised when a URL is unsafe to fetch."""


# Wikimedia (and others) reject anonymous bot strings; a project URL is the
# contact identity we can honestly publish.
USER_AGENT = "GrowthOSBot/1.0 (+https://growthos-woad.vercel.app)"
_REDIRECT_STATUSES = (301, 302, 303, 307, 308)

_BLOCKED_HOSTS = {
    "localhost",
    "localhost.localdomain",
    "ip6-localhost",
    "ip6-loopback",
    "0.0.0.0",
    "::1",
    "127.0.0.1",
}


def _is_blocked_ip(ip: ipaddress._BaseAddress) -> bool:
    return (
        ip.is_loopback
        or ip.is_private
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def _validate_ip_str(ip_str: str) -> bool:
    try:
        ip = ipaddress.ip_address(ip_str)
    except ValueError:
        return False
    return not _is_blocked_ip(ip)


def is_safe_url(url: str) -> None:
    """Raise ``UnsafeUrlError`` when ``url`` is unsafe to fetch."""
    try:
        parsed = urlsplit(url.strip())
    except ValueError as exc:
        raise UnsafeUrlError(f"Invalid URL: {url}") from exc
    if parsed.scheme not in ("http", "https"):
        raise UnsafeUrlError("Only http and https URLs are supported.")
    hostname = parsed.hostname
    if not hostname:
        raise UnsafeUrlError("URL has no hostname.")
    if hostname.lower() in _BLOCKED_HOSTS:
        raise UnsafeUrlError(f"Host {hostname} is blocked.")
    try:
        # Accessing ``port`` raises ValueError for out-of-range or malformed ports.
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
    except ValueError as exc:
        raise UnsafeUrlError(f"Invalid port in URL: {url}") from exc
    try:
        infos = socket.getaddrinfo(hostname, port)
    except socket.gaierror as exc:
        raise UnsafeUrlError(f"Could not resolve host {hostname}.") from exc
    for info in infos:
        ip_str = info[4][0]
        if not _validate_ip_str(ip_str):
            raise UnsafeUrlError(f"Host {hostname} resolves to blocked address {ip_str}.")


def _stream_capped(
    client: httpx.Client,
    url: str,
    max_bytes: int,
) -> tuple[int, httpx.Headers, bytes]:
    """GET without following redirects, reading at most ``max_bytes`` of body.

    Streaming matters: ``response.content`` would buffer a hostile multi-GB
    body before the caller could truncate it.
    """
    with client.stream("GET", url, headers={"User-Agent": USER_AGENT}) as response:
        status = response.status_code
        headers = response.headers
        if status in _REDIRECT_STATUSES or status != 200 or max_bytes <= 0:
            return status, headers, b""
        chunks: list[bytes] = []
        total = 0
        for chunk in response.iter_bytes():
            if not chunk:
                continue
            remaining = max_bytes - total
            if remaining <= 0:
                break
            chunks.append(chunk[:remaining])
            total += min(len(chunk), remaining)
            if total >= max_bytes:
                break
        return status, headers, b"".join(chunks)


def resolve_url(url: str, timeout: float = 15.0, max_redirects: int = 5) -> tuple[str, int]:
    """Follow redirects with per-hop SSRF validation, reading no body.

    Returns ``(final_url, status)``. Every hop is validated exactly like a
    normal fetch, so a redirector (e.g. Google News) can be resolved to its
    publisher without weakening SSRF protection. Raises ``UnsafeUrlError`` for
    blocked destinations or redirect loops.
    """
    current_url = url
    for _ in range(max_redirects + 1):
        is_safe_url(current_url)
        with httpx.Client(timeout=timeout, follow_redirects=False) as client:
            with client.stream("GET", current_url, headers={"User-Agent": USER_AGENT}) as response:
                status = response.status_code
                location = response.headers.get("location")
        if status in _REDIRECT_STATUSES:
            if not location:
                return current_url, status
            current_url = urljoin(current_url, location)
            continue
        return current_url, status
    raise UnsafeUrlError(f"Too many redirects starting at {url}")


def fetch_bytes(
    url: str,
    timeout: float = 30.0,
    max_bytes: int = 8_000_000,
    max_redirects: int = 5,
    content_type_prefixes: tuple[str, ...] = ("application/pdf",),
) -> tuple[bytes, str, str]:
    """Fetch binary content with the same SSRF checks as ``fetch_text``.

    Returns ``(body, final_url, content_type)``. Only the allowed content
    types are accepted, every redirect hop is validated, and the body is read
    with a hard byte cap.
    """
    current_url = url
    for _ in range(max_redirects + 1):
        is_safe_url(current_url)
        with httpx.Client(timeout=timeout, follow_redirects=False) as client:
            status, headers, body = _stream_capped(client, current_url, max_bytes)
        if status in _REDIRECT_STATUSES:
            location = headers.get("location")
            if not location:
                raise UnsafeUrlError(f"Redirect without a location for {current_url}")
            current_url = urljoin(current_url, location)
            continue
        if status != 200:
            raise UnsafeUrlError(f"HTTP {status} for {current_url}")
        content_type = (headers.get("content-type") or "").lower()
        if not any(content_type.startswith(prefix) for prefix in content_type_prefixes):
            raise UnsafeUrlError(f"Unsupported content type: {content_type}")
        return body, current_url, content_type
    raise UnsafeUrlError(f"Too many redirects starting at {url}")


def fetch_text(url: str, timeout: float = 30.0, max_bytes: int = 2_000_000, max_redirects: int = 5) -> tuple[str, str]:
    """Fetch a URL, validating every redirect hop. Returns ``(text, final_url)``.

    HTML, plain text and XML (sitemaps/feeds) are accepted; the body is read
    with a hard byte cap.
    """
    accepted = (
        "text/html",
        "text/plain",
        "application/xhtml",
        "text/xml",
        "application/xml",
        "application/json",  # Wikimedia opensearch and similar documented APIs
    )
    current_url = url
    for _ in range(max_redirects + 1):
        is_safe_url(current_url)
        with httpx.Client(timeout=timeout, follow_redirects=False) as client:
            status, headers, body = _stream_capped(client, current_url, max_bytes)
        if status in _REDIRECT_STATUSES:
            location = headers.get("location")
            if not location:
                return "", current_url
            current_url = urljoin(current_url, location)
            continue
        if status != 200:
            raise UnsafeUrlError(f"HTTP {status} for {current_url}")
        content_type = (headers.get("content-type") or "").lower()
        if not any(content_type.startswith(prefix) for prefix in accepted):
            raise UnsafeUrlError(f"Unsupported content type: {content_type}")
        return body.decode("utf-8", errors="replace"), current_url
    raise UnsafeUrlError(f"Too many redirects starting at {url}")
