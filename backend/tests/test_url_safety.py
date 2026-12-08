"""SSRF protection and URL-fetch validation tests (app/research/url_safety.py)."""

import socket
from unittest.mock import MagicMock

import pytest

from app.research import url_safety
from app.research.url_safety import UnsafeUrlError, fetch_text, is_safe_url, resolve_url


def test_rejects_non_http_schemes():
    for bad in ("file:///etc/passwd", "ftp://example.com/x", "gopher://example.com/", "javascript:alert(1)", "data:text/html,x"):
        with pytest.raises(UnsafeUrlError):
            is_safe_url(bad)


def test_rejects_private_and_special_hosts():
    for url in (
        "http://127.0.0.1/admin",
        "http://localhost/admin",
        "http://10.0.0.5/",
        "http://192.168.1.10/",
        "http://172.16.0.9/",
        "http://169.254.169.254/latest/meta-data/",
        "http://0.0.0.0/",
        "http://[::1]/",
        "http://[::ffff:127.0.0.1]/",
    ):
        with pytest.raises(UnsafeUrlError):
            is_safe_url(url)


def test_rejects_unresolvable_hosts(monkeypatch):
    def boom(*args, **kwargs):
        raise socket.gaierror("no dns")

    monkeypatch.setattr(socket, "getaddrinfo", boom)
    with pytest.raises(UnsafeUrlError):
        is_safe_url("https://example.com/")


def test_allows_public_ip_literal():
    is_safe_url("http://8.8.8.8/some/page")


def _fake_response(status_code=200, content=b"", headers=None):
    resp = MagicMock()
    resp.status_code = status_code
    resp.content = content
    resp.headers = headers or {}
    resp.iter_bytes = lambda: iter([content])
    return resp


def _patch_http_client(monkeypatch, response):
    class FakeStream:
        def __enter__(self):
            return response

        def __exit__(self, *args):
            return False

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def stream(self, method, url, headers=None):
            return FakeStream()

    monkeypatch.setattr(url_safety.httpx, "Client", FakeClient)


def _patch_http_sequence(monkeypatch, responses):
    class FakeStream:
        def __init__(self, response):
            self.response = response

        def __enter__(self):
            return self.response

        def __exit__(self, *args):
            return False

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def stream(self, method, url, headers=None):
            return FakeStream(responses.pop(0))

    monkeypatch.setattr(url_safety.httpx, "Client", FakeClient)


def test_resolve_url_follows_validated_redirects(monkeypatch):
    _patch_http_sequence(
        monkeypatch,
        [
            _fake_response(status_code=302, headers={"location": "http://8.8.8.8/final"}),
            _fake_response(status_code=200, headers={}),
        ],
    )
    assert resolve_url("http://8.8.8.8/start") == ("http://8.8.8.8/final", 200)


def test_resolve_url_blocks_private_redirect_targets(monkeypatch):
    _patch_http_sequence(
        monkeypatch,
        [_fake_response(status_code=302, headers={"location": "http://169.254.169.254/latest/meta-data/"})],
    )
    with pytest.raises(UnsafeUrlError):
        resolve_url("http://8.8.8.8/start")


def test_resolve_url_stops_redirect_loops(monkeypatch):
    responses = [
        _fake_response(status_code=302, headers={"location": "http://8.8.8.8/loop"}) for _ in range(4)
    ]
    _patch_http_sequence(monkeypatch, responses)
    with pytest.raises(UnsafeUrlError, match="Too many redirects"):
        resolve_url("http://8.8.8.8/loop", max_redirects=2)


def test_fetch_text_returns_body_and_final_url(monkeypatch):
    response = _fake_response(content=b"<html><title>Hi</title></html>", headers={"content-type": "text/html"})
    _patch_http_client(monkeypatch, response)
    text, final_url = fetch_text("http://8.8.8.8/")
    assert text == "<html><title>Hi</title></html>"
    assert final_url == "http://8.8.8.8/"


def test_fetch_text_caps_the_body(monkeypatch):
    response = _fake_response(content=b"x" * 100, headers={"content-type": "text/html"})
    _patch_http_client(monkeypatch, response)
    text, _ = fetch_text("http://8.8.8.8/", max_bytes=10)
    assert text == "x" * 10


def test_fetch_text_accepts_xml_sitemaps(monkeypatch):
    response = _fake_response(content=b"<urlset/>", headers={"content-type": "application/xml"})
    _patch_http_client(monkeypatch, response)
    text, _ = fetch_text("http://8.8.8.8/sitemap.xml")
    assert text == "<urlset/>"


def test_fetch_text_rejects_unsupported_content_type(monkeypatch):
    response = _fake_response(content=b"x", headers={"content-type": "application/octet-stream"})
    _patch_http_client(monkeypatch, response)
    with pytest.raises(UnsafeUrlError):
        fetch_text("http://8.8.8.8/")


def test_fetch_text_blocks_redirect_to_private_address(monkeypatch):
    response = _fake_response(status_code=302, headers={"location": "http://169.254.169.254/latest/meta-data/"})
    _patch_http_client(monkeypatch, response)
    with pytest.raises(UnsafeUrlError):
        fetch_text("http://8.8.8.8/")
