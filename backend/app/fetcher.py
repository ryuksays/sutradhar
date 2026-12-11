"""Fetch a public web page safely.

Threat: the server runs on Cloud Run, where a crafted URL could reach the metadata server
(169.254.169.254) or private addresses and steal the service account token (SSRF).
Defences, all enforced on every hop including redirects:
  - only http/https, ports 80/443, no user:pass@ in the URL
  - the hostname is resolved once; every resolved address must be public
  - the connection goes to that exact checked IP (TLS still verifies the real hostname),
    so a DNS answer that changes between check and connect cannot sneak through
  - bounded redirects, bounded body size, bounded time, HTML/text only
"""
from __future__ import annotations

import asyncio
import ipaddress
import re
import socket
from dataclasses import dataclass
from typing import Awaitable, Callable
from urllib.parse import urljoin, urlsplit, urlunsplit

import httpx

from .errors import AppError, fetch_blocked, fetch_failed

USER_AGENT = "SutradharReader/0.1 (+https://github.com/ryuksays/sutradhar)"
_ALLOWED_TYPES = ("text/html", "application/xhtml+xml", "text/plain")
_BLOCKED_HOST_SUFFIXES = (".internal", ".local", ".localhost", ".home.arpa")

Resolver = Callable[[str], Awaitable[list[str]]]


@dataclass(frozen=True)
class Fetched:
    final_url: str
    content_type: str
    text: str


async def system_resolver(host: str) -> list[str]:
    loop = asyncio.get_running_loop()
    infos = await loop.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    return sorted({info[4][0] for info in infos})


def _ip_is_public(raw: str) -> bool:
    ip = ipaddress.ip_address(raw.split("%", 1)[0])
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return ip.is_global and not (ip.is_multicast or ip.is_reserved or ip.is_link_local
                                 or ip.is_loopback or ip.is_private or ip.is_unspecified)


def check_url_shape(url: str, max_len: int) -> tuple[str, str, int]:
    """Validate the URL text itself. Returns (scheme, host, port)."""
    if not url or len(url) > max_len:
        raise fetch_blocked(f"Please give a web address shorter than {max_len} characters.")
    if any(ch in url for ch in "\r\n\t ") or not url.isprintable():
        raise fetch_blocked("That web address has spaces or hidden characters in it.")
    parts = urlsplit(url)
    scheme = parts.scheme.lower()
    if scheme not in ("http", "https"):
        raise fetch_blocked("Only web addresses starting with http:// or https:// can be read.")
    if parts.username or parts.password:
        raise fetch_blocked("Web addresses with a login name or password in them are not read, to keep you safe.")
    host = (parts.hostname or "").lower().rstrip(".")
    if not host:
        raise fetch_blocked("That web address has no site name in it.")
    if host == "localhost" or host.endswith(_BLOCKED_HOST_SUFFIXES) or host == "metadata":
        raise fetch_blocked()
    try:
        port = parts.port or (443 if scheme == "https" else 80)
    except ValueError as exc:
        raise fetch_blocked("That web address has an invalid port number.") from exc
    if port not in (80, 443):
        raise fetch_blocked("Only normal web ports (80 and 443) can be read.")
    return scheme, host, port


async def resolve_public(host: str, resolver: Resolver) -> str:
    """Resolve a hostname and return one address, only if every address is public."""
    try:
        ipaddress.ip_address(host)
        addrs = [host]
    except ValueError:
        try:
            addrs = await asyncio.wait_for(resolver(host), timeout=5)
        except (OSError, asyncio.TimeoutError) as exc:
            raise fetch_failed("I couldn't find that website. Please check the address.") from exc
    if not addrs:
        raise fetch_failed("I couldn't find that website. Please check the address.")
    if not all(_ip_is_public(a) for a in addrs):
        raise fetch_blocked()
    # Prefer IPv4: Cloud Run egress is IPv4 by default.
    v4 = [a for a in addrs if ":" not in a]
    return (v4 or addrs)[0]


def _decode(body: bytes, content_type: str) -> str:
    m = re.search(r"charset=([\w\-]+)", content_type, re.I)
    charset = m.group(1) if m else None
    if not charset:
        head = body[:4096].decode("ascii", errors="ignore")
        m2 = re.search(r"<meta[^>]+charset=[\"']?([\w\-]+)", head, re.I)
        charset = m2.group(1) if m2 else "utf-8"
    try:
        return body.decode(charset, errors="replace")
    except LookupError:
        return body.decode("utf-8", errors="replace")


async def fetch_page(url: str, *, max_len: int, max_bytes: int, max_redirects: int,
                     timeout_s: int, resolver: Resolver = system_resolver,
                     transport: httpx.AsyncBaseTransport | None = None) -> Fetched:
    current = url
    timeout = httpx.Timeout(timeout_s, connect=min(5, timeout_s))
    async with httpx.AsyncClient(follow_redirects=False, timeout=timeout, transport=transport,
                                 headers={"User-Agent": USER_AGENT,
                                          "Accept": "text/html,application/xhtml+xml,text/plain;q=0.8",
                                          "Accept-Language": "en,hi;q=0.9,mr;q=0.8"}) as client:
        for _hop in range(max_redirects + 1):
            scheme, host, port = check_url_shape(current, max_len)
            ip = await resolve_public(host, resolver)
            parts = urlsplit(current)
            ip_host = f"[{ip}]" if ":" in ip else ip
            netloc = ip_host if port in (80, 443) and parts.port is None else f"{ip_host}:{port}"
            pinned = urlunsplit((scheme, netloc, parts.path or "/", parts.query, ""))
            headers = {"Host": parts.netloc.rsplit("@", 1)[-1]}
            ext = {"sni_hostname": host} if scheme == "https" else {}
            try:
                async with client.stream("GET", pinned, headers=headers, extensions=ext) as resp:
                    if resp.status_code in (301, 302, 303, 307, 308):
                        loc = resp.headers.get("location", "")
                        if not loc:
                            raise fetch_failed()
                        current = urljoin(current, loc)
                        continue
                    if resp.status_code in (401, 403):
                        raise fetch_failed("That site needs a login or blocks automatic readers. You can paste the text instead, or use the Chrome extension on the page.")
                    if resp.status_code == 404:
                        raise fetch_failed("That page was not found (error 404). Please check the address.")
                    if resp.status_code >= 400:
                        raise fetch_failed(f"The site answered with an error ({resp.status_code}). You can paste the text instead.")
                    ctype = resp.headers.get("content-type", "").lower()
                    if not any(ctype.startswith(t) for t in _ALLOWED_TYPES):
                        raise fetch_failed("That address isn't a web page I can read (it may be a PDF, image or download).")
                    declared = resp.headers.get("content-length")
                    if declared and declared.isdigit() and int(declared) > max_bytes:
                        raise fetch_failed("That page is too large to read in this demo.")
                    chunks: list[bytes] = []
                    total = 0
                    async for chunk in resp.aiter_bytes():
                        total += len(chunk)
                        if total > max_bytes:
                            raise fetch_failed("That page is too large to read in this demo.")
                        chunks.append(chunk)
                    return Fetched(final_url=current, content_type=ctype, text=_decode(b"".join(chunks), ctype))
            except AppError:
                raise
            except httpx.TimeoutException as exc:
                raise fetch_failed("The site took too long to answer. Please try again or paste the text.") from exc
            except httpx.HTTPError as exc:
                raise fetch_failed() from exc
        raise fetch_failed("That page redirected too many times.")
