import asyncio

import httpx
import pytest

from app.errors import AppError
from app.fetcher import check_url_shape, fetch_page, resolve_public


def run(coro):
    return asyncio.run(coro)


async def public_resolver(host):
    return ["93.184.216.34"]


@pytest.mark.parametrize("url", [
    "file:///etc/passwd", "ftp://example.com/x", "http://localhost/", "http://metadata.google.internal/",
    "http://user:pw@example.com/", "http://example.com:8080/", "http://a.local/", "javascript:alert(1)",
    "http://exa mple.com/", "", "http://" + "a" * 3000 + ".com/",
])
def test_bad_url_shapes_blocked(url):
    with pytest.raises(AppError) as e:
        check_url_shape(url, 2048)
    assert e.value.code == "FETCH_BLOCKED"


@pytest.mark.parametrize("ips", [["127.0.0.1"], ["10.0.0.5"], ["169.254.169.254"], ["192.168.1.1"],
                                 ["::1"], ["fd00::1"], ["::ffff:127.0.0.1"], ["93.184.216.34", "10.0.0.1"],
                                 ["100.64.0.1"], ["0.0.0.0"]])
def test_private_addresses_blocked(ips):
    async def resolver(host):
        return ips
    with pytest.raises(AppError) as e:
        run(resolve_public("evil.test", resolver))
    assert e.value.code == "FETCH_BLOCKED"


def test_literal_private_ip_blocked():
    with pytest.raises(AppError):
        run(resolve_public("169.254.169.254", public_resolver))


def _transport(handler):
    return httpx.MockTransport(handler)


def test_fetch_ok_pins_ip_and_keeps_host_header():
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        seen["host"] = request.headers["host"]
        return httpx.Response(200, headers={"content-type": "text/html; charset=utf-8"},
                              content="<html><body><p>Hello</p></body></html>".encode())

    out = run(fetch_page("https://example.com/a?b=1", max_len=2048, max_bytes=10_000, max_redirects=2,
                         timeout_s=5, resolver=public_resolver, transport=_transport(handler)))
    assert "Hello" in out.text
    assert seen["url"].startswith("https://93.184.216.34/a?b=1")
    assert seen["host"] == "example.com"


def test_redirect_to_private_is_blocked():
    async def resolver(host):
        return ["10.1.2.3"] if host == "internal.test" else ["93.184.216.34"]

    def handler(request):
        return httpx.Response(302, headers={"location": "http://internal.test/secret"})

    with pytest.raises(AppError) as e:
        run(fetch_page("https://example.com/", max_len=2048, max_bytes=10_000, max_redirects=3,
                       timeout_s=5, resolver=resolver, transport=_transport(handler)))
    assert e.value.code == "FETCH_BLOCKED"


def test_too_many_redirects():
    def handler(request):
        return httpx.Response(302, headers={"location": "/again"})

    with pytest.raises(AppError) as e:
        run(fetch_page("https://example.com/", max_len=2048, max_bytes=10_000, max_redirects=2,
                       timeout_s=5, resolver=public_resolver, transport=_transport(handler)))
    assert e.value.code == "FETCH_FAILED"


def test_oversize_body_stopped():
    def handler(request):
        return httpx.Response(200, headers={"content-type": "text/html"}, content=b"x" * 50_000)

    with pytest.raises(AppError) as e:
        run(fetch_page("https://example.com/", max_len=2048, max_bytes=10_000, max_redirects=0,
                       timeout_s=5, resolver=public_resolver, transport=_transport(handler)))
    assert "too large" in e.value.message


def test_non_html_rejected_with_plain_message():
    def handler(request):
        return httpx.Response(200, headers={"content-type": "application/pdf"}, content=b"%PDF")

    with pytest.raises(AppError) as e:
        run(fetch_page("https://example.com/x.pdf", max_len=2048, max_bytes=10_000, max_redirects=0,
                       timeout_s=5, resolver=public_resolver, transport=_transport(handler)))
    assert "PDF" in e.value.message


def test_403_explains_login_or_block():
    def handler(request):
        return httpx.Response(403)

    with pytest.raises(AppError) as e:
        run(fetch_page("https://example.com/", max_len=2048, max_bytes=10_000, max_redirects=0,
                       timeout_s=5, resolver=public_resolver, transport=_transport(handler)))
    assert "login" in e.value.message


def test_meta_charset_decoding():
    body = '<html><head><meta charset="windows-1252"></head><body><p>caf\xe9</p></body></html>'.encode("cp1252")

    def handler(request):
        return httpx.Response(200, headers={"content-type": "text/html"}, content=body)

    out = run(fetch_page("https://example.com/", max_len=2048, max_bytes=10_000, max_redirects=0,
                         timeout_s=5, resolver=public_resolver, transport=_transport(handler)))
    assert "café" in out.text
