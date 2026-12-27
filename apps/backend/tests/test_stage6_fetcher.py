"""Stage 6 gap-closure: SSRF-hardened fetcher tests.

Covers scheme/userinfo/port validation, hostname denylist, private/reserved
IP rejection (IPv4, IPv6, mapped, encoded), DNS-resolution policy, redirect
revalidation, size caps, and pinning behavior. Network-dependent paths are
exercised through fakes so tests are deterministic and offline.
"""

from __future__ import annotations

import asyncio
import socket
from typing import Any
from unittest.mock import patch

import pytest

from app.intelligence import fetcher
from app.intelligence.fetcher import (
    FetchRejected,
    _ip_is_public,
    _parse_and_validate,
    _pinned_url,
    fetch_public_url,
    validate_url,
)


def _run(coro):
    return asyncio.run(coro)


# ── pure URL validation ──────────────────────────────────────────────────


@pytest.mark.parametrize("url", [
    "ftp://example.com/x",
    "file:///etc/passwd",
    "javascript:alert(1)",
    "gopher://example.com/",
    "http://user:pass@example.com/",
    "http://example.com:8080/",
    "http://example.com:22/",
    "not-a-url",
    "://missing-scheme",
])
def test_parse_rejects_bad_urls(url):
    with pytest.raises(FetchRejected):
        _parse_and_validate(url)


@pytest.mark.parametrize("host", [
    "localhost", "foo.localhost", "printer.local", "db.internal",
    "nas.lan", "router.home", "wiki.corp", "intranet.private",
    "metadata.google.internal", "Metadata.Google.Internal",
])
def test_hostname_denylist(host):
    with pytest.raises(FetchRejected) as ei:
        _parse_and_validate(f"http://{host}/")
    assert ei.value.reason == "hostname_denied"


def test_valid_url_parses():
    scheme, host, port, path = _parse_and_validate(
        "https://Example.COM:443/a/b?x=1")
    assert scheme == "https" and host == "example.com"
    assert port == 443 and "a/b" in path


# ── IP policy ────────────────────────────────────────────────────────────


@pytest.mark.parametrize("ip", [
    "127.0.0.1", "127.53.0.1", "10.0.0.1", "172.16.0.1", "192.168.1.1",
    "169.254.169.254", "169.254.1.1", "0.0.0.0", "100.64.0.1",
    "192.0.0.1", "198.18.0.1", "224.0.0.1", "255.255.255.255",
    "::1", "fe80::1", "fc00::1", "fd00::1", "::", "ff02::1",
    "::ffff:127.0.0.1", "::ffff:10.0.0.1",
])
def test_non_public_ips_rejected(ip):
    assert not _ip_is_public(__import__("ipaddress").ip_address(ip))


@pytest.mark.parametrize("ip", ["8.8.8.8", "1.1.1.1", "93.184.216.34",
                                "2606:4700:4700::1111"])
def test_public_ips_allowed(ip):
    assert _ip_is_public(__import__("ipaddress").ip_address(ip))


def _fake_getaddrinfo(mapping):
    def fake(host, port, *a, **kw):
        key = host.lower()
        if key not in mapping:
            raise socket.gaierror("nxdomain")
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "",
                 (ip, port)) for ip in mapping[key]]
    return fake


_PUBLIC = {"example.com": ["93.184.216.34"],
           "v6.example.com": ["2606:4700:4700::1111"]}
_PRIVATE = {"internal.example.com": ["10.1.2.3"],
            "mixed.example.com": ["93.184.216.34", "192.168.0.9"],
            "rebind.example.com": ["127.0.0.1"]}


def test_validate_url_public_host():
    with patch.object(socket, "getaddrinfo",
                      _fake_getaddrinfo({**_PUBLIC, **_PRIVATE})):
        scheme, host, port, ip = _run(validate_url("https://example.com/x"))
    assert (scheme, host, port) == ("https", "example.com", 443)
    assert ip == "93.184.216.34"


def test_validate_url_private_resolution_rejected():
    with patch.object(socket, "getaddrinfo",
                      _fake_getaddrinfo({**_PUBLIC, **_PRIVATE})):
        with pytest.raises(FetchRejected) as ei:
            _run(validate_url("http://internal.example.com/"))
    assert ei.value.reason == "non_public_address"


def test_validate_url_mixed_resolution_rejected():
    """Any non-global answer rejects the host — no partial trust."""
    with patch.object(socket, "getaddrinfo",
                      _fake_getaddrinfo({**_PUBLIC, **_PRIVATE})):
        with pytest.raises(FetchRejected):
            _run(validate_url("http://mixed.example.com/"))


def test_validate_url_loopback_resolution_rejected():
    with patch.object(socket, "getaddrinfo",
                      _fake_getaddrinfo({**_PUBLIC, **_PRIVATE})):
        with pytest.raises(FetchRejected):
            _run(validate_url("http://rebind.example.com/"))


def test_validate_url_dns_failure_rejected():
    with patch.object(socket, "getaddrinfo",
                      _fake_getaddrinfo({**_PUBLIC, **_PRIVATE})):
        with pytest.raises(FetchRejected) as ei:
            _run(validate_url("http://no-such-host-xyz123.com/"))
    assert ei.value.reason == "dns_resolution_failed"


def test_validate_url_ipv6_pinned_literal():
    with patch.object(socket, "getaddrinfo",
                      _fake_getaddrinfo({**_PUBLIC, **_PRIVATE})):
        _, _, _, ip = _run(validate_url("https://v6.example.com/"))
    assert ip == "[2606:4700:4700::1111]"


# ── pinning ───────────────────────────────────────────────────────────────


def test_pinned_url_uses_ip_literal():
    assert _pinned_url("https", "93.184.216.34", 443, "/a") == \
        "https://93.184.216.34/a"
    assert _pinned_url("http", "[2606:4700::1]", 80, "/") == \
        "http://[2606:4700::1]/"


# ── end-to-end fetch with fakes ──────────────────────────────────────────


class _FakeStream:
    def __init__(self, chunks):
        self._chunks = chunks

    async def aiter_bytes(self, n):
        for c in self._chunks:
            yield c

    async def aclose(self):
        pass


class _FakeResponse:
    def __init__(self, status, body=b"", headers=None):
        self.status_code = status
        self.headers = headers or {}
        self._stream = _FakeStream(
            [body[i:i + 65536] for i in range(0, len(body), 65536)] or [b""])

    async def aiter_bytes(self, n):
        async for c in self._stream.aiter_bytes(n):
            yield c

    async def aclose(self):
        pass


class _FakeClient:
    """Stands in for httpx.AsyncClient; captures requests, replays responses."""

    instances = []
    auto_robots_404 = True  # robots-specific tests set False to queue them

    def __init__(self, *a, responses=None, **kw):
        self._responses = list(responses or [])
        self.requests = []
        _FakeClient.instances.append(self)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    def build_request(self, method, url, headers=None, extensions=None):
        self.requests.append({"url": url, "headers": headers or {},
                              "extensions": extensions or {}})
        return {"url": url, "headers": headers or {},
                "extensions": extensions or {}}

    async def send(self, request, stream=False):
        url = request.get("url", "") if isinstance(request, dict) \
            else getattr(request, "url", "")
        # robots.txt is fetched before every page — answer it with a
        # canned 404 (allowed per RFC 9309) without consuming the
        # test's response queue. Robots-specific tests override this.
        if (_FakeClient.auto_robots_404
                and url.split("?")[0].endswith("/robots.txt")):
            return _FakeResponse(404)
        if not self._responses:
            raise AssertionError("unexpected extra request")
        return self._responses.pop(0)


def _patch_client(monkeypatch, responses):
    _FakeClient.instances.clear()
    monkeypatch.setattr(fetcher.httpx, "AsyncClient",
                        lambda *a, **kw: _FakeClient(responses=responses))
    monkeypatch.setattr(fetcher.httpx, "Timeout",
                        lambda *a, **kw: object())


def _dns(monkeypatch, mapping):
    monkeypatch.setattr(socket, "getaddrinfo",
                        _fake_getaddrinfo({**_PUBLIC, **_PRIVATE, **mapping}))


def test_fetch_success_strips_html(monkeypatch):
    _dns(monkeypatch, {})
    _patch_client(monkeypatch, [
        _FakeResponse(200, b"<html><body><h1>Hello</h1><script>evil()</script>"
                           b"<p>World</p></body></html>")
    ])
    res = _run(fetch_public_url("https://example.com/page"))
    assert res["status"] == 200
    assert "Hello" in res["text"] and "World" in res["text"]
    assert "evil()" not in res["text"]
    # request went to pinned IP, not the hostname
    req = _FakeClient.instances[0].requests[0]
    assert req["url"].startswith("https://93.184.216.34")
    assert req["headers"]["Host"] == "example.com"
    assert req["extensions"]["sni_hostname"] == "example.com"


def test_fetch_rejects_private_before_any_request(monkeypatch):
    _dns(monkeypatch, {})
    _patch_client(monkeypatch, [])
    res = _run(fetch_public_url("http://internal.example.com/"))
    assert res["error"] == "rejected:non_public_address"
    assert _FakeClient.instances == [] or \
        all(not c.requests for c in _FakeClient.instances)


def test_fetch_rejects_bad_scheme(monkeypatch):
    _patch_client(monkeypatch, [])
    res = _run(fetch_public_url("file:///etc/passwd"))
    assert res["error"] == "rejected:scheme_not_allowed"


def test_redirect_to_private_rejected(monkeypatch):
    _dns(monkeypatch, {})
    _patch_client(monkeypatch, [
        _FakeResponse(302, headers={"location": "http://internal.example.com/x"}),
    ])
    res = _run(fetch_public_url("https://example.com/start"))
    assert res["error"] == "rejected:non_public_address"
    assert len(_FakeClient.instances[0].requests) == 1  # no second hop


def test_redirect_to_public_followed_and_revalidated(monkeypatch):
    _dns(monkeypatch, {})
    _patch_client(monkeypatch, [
        _FakeResponse(301, headers={"location": "https://example.com/final"}),
        _FakeResponse(200, b"<p>done</p>"),
    ])
    res = _run(fetch_public_url("http://example.com/start"))
    assert res["status"] == 200 and "done" in res["text"]
    page_reqs = [r for r in _FakeClient.instances[0].requests
                 if not r["url"].endswith("/robots.txt")]
    assert len(page_reqs) == 2


def test_redirect_loop_bounded(monkeypatch):
    _dns(monkeypatch, {})
    _patch_client(monkeypatch, [
        _FakeResponse(302, headers={"location": "https://example.com/loop"}),
    ] * 10)
    res = _run(fetch_public_url("https://example.com/loop"))
    assert res["error"] == "too_many_redirects"
    page_reqs = [r for r in _FakeClient.instances[0].requests
                 if not r["url"].endswith("/robots.txt")]
    assert len(page_reqs) == fetcher.MAX_REDIRECTS + 1


def test_oversized_response_truncated_not_refused(monkeypatch):
    # Bodies over MAX_BODY_BYTES are truncated (first ~2MB kept), not
    # refused — only bodies beyond MAX_HARD_BYTES are rejected.
    _dns(monkeypatch, {})
    big = b"x" * (fetcher.MAX_BODY_BYTES + 10)
    _patch_client(monkeypatch, [_FakeResponse(200, big)])
    res = _run(fetch_public_url("https://example.com/big"))
    assert "error" not in res
    assert res.get("truncated") is True


def test_huge_response_rejected(monkeypatch):
    _dns(monkeypatch, {})
    big = b"x" * (fetcher.MAX_HARD_BYTES + 10)
    _patch_client(monkeypatch, [_FakeResponse(200, big)])
    res = _run(fetch_public_url("https://example.com/huge"))
    assert res["error"] == "response_too_large"


def test_metadata_endpoint_ip_rejected(monkeypatch):
    _dns(monkeypatch, {"metadata.example.com": ["169.254.169.254"]})
    _patch_client(monkeypatch, [])
    res = _run(fetch_public_url("http://metadata.example.com/"))
    assert res["error"] == "rejected:non_public_address"


def test_no_credentials_in_error_record(monkeypatch):
    res = _run(fetch_public_url("http://user:secretpw@example.com/"))
    assert "secretpw" not in res["error"] and "user" not in res["url"]
    assert res["error"].startswith("rejected:")


def test_fetch_never_raises_on_client_error(monkeypatch):
    _dns(monkeypatch, {})

    class _Boom(_FakeClient):
        async def send(self, request, stream=False):
            raise fetcher.httpx.ConnectError("nope")

    _FakeClient.instances.clear()
    monkeypatch.setattr(fetcher.httpx, "AsyncClient",
                        lambda *a, **kw: _Boom(responses=[]))
    monkeypatch.setattr(fetcher.httpx, "Timeout", lambda *a, **kw: object())
    res = _run(fetch_public_url("https://example.com/"))
    assert res["error"].startswith("fetch_failed:")


# ── robots.txt (RFC 9309, post-validation hardened fetch) ────────────────


def test_robots_rules_parsing_and_decision():
    rules = fetcher._parse_robots_rules(
        "User-agent: *\nDisallow: /private\nAllow: /private/public\n"
        "User-agent: UGA-ResearchBot\nDisallow: /bot-only\n"
        "Sitemap: https://x/sitemap.xml\n")
    # '*' group applies to us; UGA-ResearchBot group too.
    assert fetcher._robots_decision(rules, "/private/x") is False
    # Allow is more specific (longer) than Disallow /private
    assert fetcher._robots_decision(rules, "/private/public") is True
    assert fetcher._robots_decision(rules, "/bot-only/x") is False
    assert fetcher._robots_decision(rules, "/anything") is True
    # empty Disallow = allow
    rules2 = fetcher._parse_robots_rules("User-agent: *\nDisallow:\n")
    assert rules2 == []


def test_robots_wildcard_and_end_anchor():
    rules = fetcher._parse_robots_rules(
        "User-agent: *\nDisallow: /*.pdf$\nDisallow: /tmp/*\n")
    assert fetcher._robots_decision(rules, "/docs/a.pdf") is False
    assert fetcher._robots_decision(rules, "/tmp/x/y") is False
    assert fetcher._robots_decision(rules, "/docs/a.pdfx") is True
    assert fetcher._robots_decision(rules, "/normal") is True


def test_robots_never_fetched_for_private_hosts(monkeypatch):
    """robots.txt must never be requested for private/loopback/metadata —
    validation rejects before any network I/O."""
    _dns(monkeypatch, {})
    calls = []

    async def _spy(*a, **kw):
        calls.append(a)
        return "ok", []

    monkeypatch.setattr(fetcher, "_fetch_robots", _spy)
    _patch_client(monkeypatch, [])
    for bad in ("http://169.254.169.254/latest/meta-data",
                "http://127.0.0.1:8000/", "http://10.0.0.5/x",
                "http://localhost/x", "http://metadata.google.internal/"):
        res = _run(fetch_public_url(bad))
        assert res["error"].startswith("rejected:") or \
            res["error"].startswith("fetch_failed") or "error" in res
    assert calls == []
    # And no HTTP request was ever attempted.
    assert all(not inst.requests for inst in _FakeClient.instances)


def test_robots_disallow_blocks_page(monkeypatch):
    _dns(monkeypatch, {})
    rules = fetcher._parse_robots_rules(
        "User-agent: *\nDisallow: /secret\n")

    async def _robots(*a, **kw):
        return "ok", rules

    monkeypatch.setattr(fetcher, "_fetch_robots", _robots)
    _patch_client(monkeypatch, [_FakeResponse(200, b"<p>hi</p>")])
    res = _run(fetch_public_url("https://example.com/secret/page"))
    assert res["error"] == "robots_disallowed"
    # allowed path still fetches
    res2 = _run(fetch_public_url("https://example.com/public"))
    assert res2["status"] == 200


def test_robots_4xx_and_5xx_allow(monkeypatch):
    _dns(monkeypatch, {})
    for status in ("4xx", "5xx", "error", "other"):
        async def _robots(*a, _s=status, **kw):
            return _s, None
        monkeypatch.setattr(fetcher, "_fetch_robots", _robots)
        _patch_client(monkeypatch, [_FakeResponse(200, b"<p>ok</p>")])
        res = _run(fetch_public_url("https://example.com/x"))
        assert res["status"] == 200, status


def test_robots_http_semantics_and_ttl(monkeypatch):
    """End-to-end through the fake client: 200 robots enforces Disallow,
    404/503 allow, and the TTL cache serves repeat origins."""
    _dns(monkeypatch, {"cachetest1.com": ["93.184.216.34"],
                       "cachetest2.com": ["93.184.216.34"],
                       "cachetest3.com": ["93.184.216.34"]})
    monkeypatch.setattr(_FakeClient, "auto_robots_404", False)
    fetcher._robots_cache.clear()

    # 200 robots.txt disallowing /no -> page fetch refused
    _patch_client(monkeypatch, [
        _FakeResponse(200, b"User-agent: *\nDisallow: /no\n"),
        _FakeResponse(200, b"<p>never</p>"),
    ])
    res = _run(fetch_public_url("https://cachetest1.com/no"))
    assert res["error"] == "robots_disallowed"
    reqs = _FakeClient.instances[-1].requests
    urls = [r["url"] for r in reqs]
    assert any(u.endswith("/robots.txt") for u in urls)
    # disallowed -> the page itself is never requested
    assert not any(u.endswith("/no") for u in urls)

    # same origin again -> robots served from cache (no 2nd robots req),
    # allowed path fetches fine
    _patch_client(monkeypatch, [
        _FakeResponse(200, b"<p>hi</p>"),
    ])
    res2 = _run(fetch_public_url("https://cachetest1.com/yes"))
    assert res2["status"] == 200
    reqs2 = _FakeClient.instances[-1].requests
    assert not any(r["url"].endswith("/robots.txt") for r in reqs2)

    # 404 robots -> allowed (RFC 9309)
    fetcher._robots_cache.clear()
    _patch_client(monkeypatch, [
        _FakeResponse(404),
        _FakeResponse(200, b"<p>ok</p>"),
    ])
    res3 = _run(fetch_public_url("https://cachetest2.com/x"))
    assert res3["status"] == 200

    # 503 robots -> allowed but recorded
    fetcher._robots_cache.clear()
    _patch_client(monkeypatch, [
        _FakeResponse(503),
        _FakeResponse(200, b"<p>ok</p>"),
    ])
    res4 = _run(fetch_public_url("https://cachetest3.com/x"))
    assert res4["status"] == 200
    fetcher._robots_cache.clear()


def test_robots_multi_agent_group_and_allow_tie():
    rules = fetcher._parse_robots_rules(
        "User-agent: *\nUser-agent: UGA-ResearchBot\n"
        "Disallow: /shared\n"
        "User-agent: googlebot\nDisallow: /g-only\n")
    # consecutive UA lines = one group -> /shared disallowed for us
    assert fetcher._robots_decision(rules, "/shared/x") is False
    # googlebot group does not apply to us
    assert fetcher._robots_decision(rules, "/g-only/x") is True
