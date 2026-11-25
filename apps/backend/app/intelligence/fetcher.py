"""SSRF-hardened public-web fetcher for intelligence research (Stage 6).

Every URL — including each redirect hop — is validated before any bytes are
requested:

- scheme must be http/https; userinfo and unexpected ports rejected
- hostname denylist (localhost, *.local/*.internal/*.lan/*.home/*.corp,
  cloud-metadata names)
- DNS is resolved *by us*; EVERY returned address must be globally routable
  (ipaddress.is_global rejects private, loopback, link-local, multicast,
  reserved, unspecified, and IPv4-mapped IPv6 equivalents)
- the connection is PINNED to a validated IP literal: for https the TLS SNI
  and certificate hostname are preserved via the ``sni_hostname`` request
  extension and a matching ``Host`` header, so DNS rebinding between
  validation and connect cannot redirect the request
- redirects are followed manually (max ``MAX_REDIRECTS``), each hop fully
  revalidated; non-GET semantics never apply
- response body is streamed and hard-capped; timeouts are bounded
- no cookies, auth headers, or ambient credentials are forwarded
- rejections are recorded as a safe reason code — never the raw URL with
  potential credentials or internal hostnames in logs

Residual limitation: a hostname that resolves differently per-query *within*
a single getaddrinfo result set is covered (all answers validated); an
attacker controlling DNS could still race *between* our resolution and a
hypothetical second resolution — but we never resolve again: the pinned IP
is the only destination. ``trust_env=False`` prevents proxy env vars from
silently rerouting the pinned connection.
"""

from __future__ import annotations

import asyncio
import ipaddress
import logging
import socket
from typing import Any, Optional
from urllib.parse import urljoin, urlsplit

import httpx

logger = logging.getLogger(__name__)

ALLOWED_SCHEMES = {"http", "https"}
ALLOWED_PORTS = {80, 443}
MAX_REDIRECTS = 3
CONNECT_TIMEOUT = 5.0
READ_TIMEOUT = 10.0
TOTAL_TIMEOUT = 15.0
MAX_BODY_BYTES = 200_000
MAX_TEXT_CHARS = 8_000
USER_AGENT = "UGA-ResearchBot/0.1 (+self-hosted; respects robots.txt)"

HOSTNAME_DENYLIST = {
    "localhost", "localhost.localdomain", "ip6-localhost", "ip6-loopback",
    "broadcasthost",
    "metadata.google.internal", "metadata.goog",
}
HOSTNAME_DENY_SUFFIXES = (
    ".localhost", ".local", ".internal", ".lan", ".home", ".corp",
    ".intranet", ".private", ".test", ".invalid", ".example",
)


class FetchRejected(Exception):
    """URL or destination failed validation. `reason` is a safe code."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def _is_denied_hostname(host: str) -> bool:
    h = host.rstrip(".").lower()
    if h in HOSTNAME_DENYLIST:
        return True
    return any(h.endswith(s) for s in HOSTNAME_DENY_SUFFIXES)


def _ip_is_public(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    # is_global covers private/loopback/link-local/reserved/unspecified in
    # Python 3.11+, but multicast ranges report is_global=True — exclude
    # them explicitly.
    return ip.is_global and not ip.is_multicast


async def _resolve_public_ips(host: str, port: int) -> list[str]:
    """Resolve host; return validated global IP literals or raise."""
    try:
        infos = await asyncio.to_thread(
            socket.getaddrinfo, host, port, type=socket.SOCK_STREAM
        )
    except socket.gaierror as exc:
        raise FetchRejected("dns_resolution_failed") from exc
    ips: list[str] = []
    for info in infos:
        addr = info[4][0]
        try:
            ip = ipaddress.ip_address(addr.split("%")[0])  # strip zone id
        except ValueError:
            raise FetchRejected("unparseable_address")
        if not _ip_is_public(ip):
            raise FetchRejected("non_public_address")
        literal = f"[{ip.compressed}]" if ip.version == 6 else ip.compressed
        if literal not in ips:
            ips.append(literal)
    if not ips:
        raise FetchRejected("dns_resolution_failed")
    return ips


def _parse_and_validate(url: str) -> tuple[str, str, int, str, str]:
    """Return (scheme, hostname, port, pinned_ip_literal, path_query).

    Pure validation — no network I/O.
    """
    try:
        parts = urlsplit(url.strip())
    except ValueError as exc:
        raise FetchRejected("malformed_url") from exc
    scheme = (parts.scheme or "").lower()
    if scheme not in ALLOWED_SCHEMES:
        raise FetchRejected("scheme_not_allowed")
    if parts.username is not None or parts.password is not None:
        raise FetchRejected("userinfo_not_allowed")
    host = parts.hostname
    if not host:
        raise FetchRejected("missing_host")
    host = host.rstrip(".").lower()
    # Reject non-DNS literal tricks early; IP literals still go through
    # resolution+validation below (e.g. decimal/hex encodings resolve via
    # getaddrinfo into canonical addresses that are then checked).
    if _is_denied_hostname(host):
        raise FetchRejected("hostname_denied")
    try:
        port = parts.port or (443 if scheme == "https" else 80)
    except ValueError as exc:
        raise FetchRejected("malformed_port") from exc
    if port not in ALLOWED_PORTS:
        raise FetchRejected("port_not_allowed")
    path = parts.path or "/"
    if parts.query:
        path = f"{path}?{parts.query}"
    return scheme, host, port, path


async def validate_url(url: str) -> tuple[str, str, int, str]:
    """Validate a URL end-to-end (parse + DNS + IP policy).

    Returns (scheme, host, port, pinned_ip). Raises FetchRejected.
    """
    scheme, host, port, path = _parse_and_validate(url)
    ips = await _resolve_public_ips(host, port)
    return scheme, host, port, ips[0]


def _pinned_url(scheme: str, ip_literal: str, port: int, path: str) -> str:
    default = 443 if scheme == "https" else 80
    netloc = ip_literal if port == default else f"{ip_literal}:{port}"
    return f"{scheme}://{netloc}{path}"


async def _fetch_once(
    client: httpx.AsyncClient,
    scheme: str,
    host: str,
    port: int,
    ip_literal: str,
    path: str,
) -> httpx.Response:
    url = _pinned_url(scheme, ip_literal, port, path)
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,text/plain;q=0.9,*/*;q=0.5",
        "Host": host if port in (80, 443) else f"{host}:{port}",
        "Accept-Encoding": "identity",
    }
    extensions: dict[str, Any] = {}
    if scheme == "https":
        # TLS SNI + certificate hostname verification stay bound to the
        # original hostname while TCP connects to the pinned IP.
        extensions["sni_hostname"] = host
    request = client.build_request("GET", url, headers=headers,
                                   extensions=extensions)
    return await client.send(request, stream=True)


_REDIRECT_STATUSES = {301, 302, 303, 307, 308}


async def fetch_public_url(url: str, include_raw: bool = False,
                           timeout: float | None = None) -> dict[str, Any]:
    """Fetch a public URL with full SSRF validation. Never raises for
    expected rejection/fetch failures — returns a result dict.

    ``include_raw`` additionally returns ``raw_html`` (still size-capped)
    for connectors that must parse markup; the default path returns only
    stripped text. ``timeout`` (seconds) tightens — never loosens — the
    configured total-time bound, e.g. a run's remaining deadline.
    """
    current = url.strip()
    total_timeout = TOTAL_TIMEOUT
    if timeout is not None:
        total_timeout = min(TOTAL_TIMEOUT, max(0.001, timeout))
    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(
                total_timeout, connect=CONNECT_TIMEOUT, read=READ_TIMEOUT
            ),
            follow_redirects=False,
            trust_env=False,
        ) as client:
            for _hop in range(MAX_REDIRECTS + 1):
                try:
                    scheme, host, port, ip = await validate_url(current)
                except FetchRejected as exc:
                    return {"url": _safe_url_for_record(current),
                            "status": None, "text": "",
                            "error": f"rejected:{exc.reason}"}
                try:
                    resp = await _fetch_once(
                        client, scheme, host, port, ip,
                        urlsplit(current).path
                        + (("?" + urlsplit(current).query)
                           if urlsplit(current).query else ""),
                    )
                except httpx.HTTPError as exc:
                    return {"url": _safe_url_for_record(current),
                            "status": None, "text": "",
                            "error": f"fetch_failed:{type(exc).__name__}"}
                if resp.status_code in _REDIRECT_STATUSES:
                    location = resp.headers.get("location")
                    await resp.aclose()
                    if not location:
                        return {"url": _safe_url_for_record(current),
                                "status": resp.status_code, "text": "",
                                "error": "redirect_without_location"}
                    current = urljoin(current, location)
                    continue
                # Stream-read with hard cap.
                chunks: list[bytes] = []
                total = 0
                async for chunk in resp.aiter_bytes(65536):
                    total += len(chunk)
                    if total > MAX_BODY_BYTES:
                        await resp.aclose()
                        return {"url": _safe_url_for_record(current),
                                "status": resp.status_code, "text": "",
                                "error": "response_too_large"}
                    chunks.append(chunk)
                await resp.aclose()
                body = b"".join(chunks)
                import re
                text = body.decode("utf-8", errors="replace")
                text = re.sub(
                    r"<script[\s\S]*?</script>|<style[\s\S]*?</style>",
                    " ", text, flags=re.I,
                )
                text = re.sub(r"<[^>]+>", " ", text)
                text = re.sub(r"\s+", " ", text).strip()[:MAX_TEXT_CHARS]
                result = {"url": _safe_url_for_record(current),
                          "status": resp.status_code, "text": text}
                if include_raw:
                    result["raw_html"] = body.decode(
                        "utf-8", errors="replace")[:MAX_BODY_BYTES]
                return result
            return {"url": _safe_url_for_record(current), "status": None,
                    "text": "", "error": "too_many_redirects"}
    except Exception as exc:  # defensive: never leak internals
        logger.warning("research fetch unexpected error: %s", type(exc).__name__)
        return {"url": _safe_url_for_record(url), "status": None,
                "text": "", "error": f"fetch_failed:{type(exc).__name__}"}


def _safe_url_for_record(url: str) -> str:
    """Record URL without userinfo/query secrets for safe logging."""
    try:
        parts = urlsplit(url)
        host = parts.hostname or ""
        return f"{parts.scheme}://{host}{parts.path}"[:300]
    except Exception:
        return "<unparseable-url>"
