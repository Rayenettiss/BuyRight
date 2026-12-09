"""SSRF guard (M6-03): public addresses only, pinned, bounded. No real DNS or network."""

import gzip
import io

import httpx
import pytest

from app.core import safe_http
from app.core.safe_http import (
    GuardedTransport,
    HostNotFoundError,
    ReadDeadlineError,
    ResponseTooLargeError,
    UnsafeAddressError,
    UnsafeUrlError,
    check_host_name,
    is_public_ip,
)
from scripts.adapters import web_catalog
from scripts.adapters.web_catalog import (
    CollectionError,
    CrawlDelayTooLong,
    RedirectRefused,
    RobotsUnavailable,
    WebCatalogAdapter,
)


@pytest.fixture(autouse=True)
def _no_sleep(monkeypatch):
    monkeypatch.setattr("scripts.adapters.web_catalog.time.sleep", lambda s: None)


@pytest.mark.parametrize(
    "value",
    ["8.8.8.8", "93.184.216.34", "2606:4700::1111"],
)
def test_public_addresses(value):
    assert is_public_ip(value)


@pytest.mark.parametrize(
    "value",
    [
        "10.1.2.3",
        "127.0.0.1",
        "169.254.169.254",
        "100.64.0.1",
        "0.0.0.0",
        "224.0.0.1",
        "192.0.2.1",
        "192.168.1.1",
        "172.16.0.1",
        "::1",
        "fe80::1",
        "fd00::1",
        "::ffff:10.0.0.1",
        "::ffff:127.0.0.1",
        "2002:0a00:0001::",  # 6to4 of 10.0.0.1
        "64:ff9b::7f00:1",  # NAT64 of 127.0.0.1
        "2001:0::1",  # Teredo
        "fe80::1%eth0",
        "not an ip",
    ],
)
def test_non_public_addresses(value):
    assert not is_public_ip(value)


@pytest.mark.parametrize(
    "host", ["localhost", "intranet", "printer.local", "foo.internal", "a.lan", "2130706433", "0x7f.0.0.1", "127.1"]
)
def test_host_names_refused(host):
    with pytest.raises(UnsafeAddressError):
        check_host_name(host)


def _client(handler, resolver, **kwargs):
    transport = GuardedTransport(httpx.MockTransport(handler), resolver=resolver, **kwargs)
    return httpx.Client(transport=transport), transport


def test_pins_the_checked_address_and_keeps_the_host_name():
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, content=b"ok")

    client, _ = _client(handler, lambda host: ["93.184.216.34"])
    response = client.get("https://shop.example.tn/a?b=1")
    request = seen[0]
    assert request.url.host == "93.184.216.34"
    assert request.url.path == "/a" and request.url.query == b"b=1"
    assert request.headers["host"] == "shop.example.tn"
    assert request.extensions["sni_hostname"] == "shop.example.tn"
    assert request.headers["accept-encoding"] == "identity"
    assert response.text == "ok"
    assert response.url.host == "shop.example.tn"


def test_http_has_no_sni_and_ipv6_is_pinned_in_brackets():
    seen = []
    client, _ = _client(
        lambda r: seen.append(r) or httpx.Response(200, content=b"x"),
        lambda host: ["2606:4700::1111"],
    )
    client.get("http://shop.example.tn/")
    assert "sni_hostname" not in seen[0].extensions
    client.get("https://shop.example.tn/")
    assert seen[1].url.host == "2606:4700::1111"
    assert str(seen[1].url).startswith("https://[2606:4700::1111]/")


@pytest.mark.parametrize(
    "answer",
    [["10.0.0.1"], ["93.184.216.34", "127.0.0.1"], ["::ffff:192.168.0.1"], ["169.254.169.254"]],
)
def test_refuses_any_non_public_answer(answer):
    calls = []
    client, _ = _client(lambda r: calls.append(r) or httpx.Response(200), lambda host: answer)
    with pytest.raises(UnsafeAddressError):
        client.get("https://evil.example.tn/")
    assert calls == []


@pytest.mark.parametrize(
    "url",
    ["https://shop.tn:8080/", "ftp://shop.tn/", "https://u:p@shop.tn/", "https://user@shop.tn/"],
)
def test_refuses_scheme_port_and_user_info(url):
    calls = []
    client, _ = _client(lambda r: calls.append(r) or httpx.Response(200), lambda host: ["93.184.216.34"])
    with pytest.raises((UnsafeUrlError, httpx.UnsupportedProtocol)):
        client.get(url)
    assert calls == []


@pytest.mark.parametrize("url", ["http://localhost/", "http://intranet/", "http://127.0.0.1/", "http://[::1]/"])
def test_refuses_local_names_without_resolving(url):
    resolved = []
    client, _ = _client(
        lambda r: httpx.Response(200),
        lambda host: resolved.append(host) or ["93.184.216.34"],
    )
    with pytest.raises(UnsafeAddressError):
        client.get(url)
    assert resolved == []


def test_resolver_failure_is_host_not_found():
    def resolver(host):
        raise HostNotFoundError("nope")

    client, _ = _client(lambda r: httpx.Response(200), resolver)
    with pytest.raises(HostNotFoundError):
        client.get("https://nosuch.example.tn/")


def test_response_over_the_cap_is_refused_on_stream_and_on_content_length():
    client, _ = _client(
        lambda r: httpx.Response(200, content=b"x" * 2048),
        lambda host: ["93.184.216.34"],
        max_bytes=1024,
    )
    with pytest.raises(ResponseTooLargeError):
        client.get("https://shop.example.tn/")

    def streamed(request):
        return httpx.Response(200, stream=httpx.ByteStream(b"y" * 2048), headers={})

    client, _ = _client(streamed, lambda host: ["93.184.216.34"], max_bytes=1024)
    with pytest.raises(ResponseTooLargeError):
        client.get("https://shop.example.tn/")


def test_deadline_stops_before_any_call_and_clamps_timeouts():
    now = [100.0]
    seen = []
    client, _ = _client(
        lambda r: seen.append(r) or httpx.Response(200, content=b"x"),
        lambda host: ["93.184.216.34"],
        deadline=110.0,
        clock=lambda: now[0],
    )
    client.get("https://shop.example.tn/", timeout=30)
    assert seen[0].extensions["timeout"]["read"] == pytest.approx(10.0)
    now[0] = 111.0
    with pytest.raises(ReadDeadlineError):
        client.get("https://shop.example.tn/")
    assert len(seen) == 1


def test_rebinding_is_caught_on_the_next_request():
    answers = iter([["93.184.216.34"], ["127.0.0.1"]])
    calls = []
    client, _ = _client(lambda r: calls.append(r) or httpx.Response(200, content=b"x"), lambda host: next(answers))
    client.get("https://shop.example.tn/")
    with pytest.raises(UnsafeAddressError):
        client.get("https://shop.example.tn/other")
    assert len(calls) == 1


def test_resolver_is_looked_up_at_call_time(monkeypatch):
    monkeypatch.setattr(safe_http, "resolve_host", lambda host: ["10.0.0.9"])
    transport = GuardedTransport(httpx.MockTransport(lambda r: httpx.Response(200)))
    with pytest.raises(UnsafeAddressError):
        httpx.Client(transport=transport).get("https://shop.example.tn/")


# ── hooks in the generic reader ─────────────────────────────────────


def _site(handler):
    return WebCatalogAdapter(
        shop_slug="x", base_url="https://x.test", transport=httpx.MockTransport(handler), delay_seconds=0
    )


def test_max_sitemaps_limits_how_many_are_read():
    read = []

    def handler(request):
        path = request.url.path
        read.append(path)
        if path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nAllow: /\n")
        if path == "/sitemap.xml":
            locs = "".join(f"<sitemap><loc>https://x.test/s{i}-product.xml</loc></sitemap>" for i in range(6))
            return httpx.Response(200, content=f"<sitemapindex>{locs}</sitemapindex>")
        return httpx.Response(200, content="<urlset></urlset>")

    adapter = _site(handler)
    adapter.max_sitemaps = 3
    with adapter:
        adapter.products()
    assert len([p for p in read if p.endswith(".xml")]) == 3


def test_max_crawl_delay_raises_crawl_delay_too_long():
    adapter = _site(lambda r: httpx.Response(200, text="User-agent: *\nCrawl-delay: 10\n"))
    adapter.max_crawl_delay = 3.0
    with adapter, pytest.raises(CrawlDelayTooLong):
        adapter.products()


def test_crawl_delay_is_accepted_without_a_limit():
    adapter = _site(lambda r: httpx.Response(200, text="User-agent: *\nCrawl-delay: 10\n") if r.url.path == "/robots.txt" else httpx.Response(404))
    with adapter:
        adapter._load_robots()
    assert adapter.robots_state()[1] == 10.0


def test_gzip_sitemap_over_the_cap_is_refused(monkeypatch):
    monkeypatch.setattr(web_catalog, "MAX_SITEMAP_BYTES", 1000)
    packed = io.BytesIO()
    with gzip.GzipFile(fileobj=packed, mode="wb") as f:
        f.write(b"<urlset>" + b" " * 5000 + b"</urlset>")
    adapter = _site(
        lambda r: httpx.Response(200, text="User-agent: *\nAllow: /\n")
        if r.url.path == "/robots.txt"
        else httpx.Response(200, content=packed.getvalue())
    )
    with adapter, pytest.raises(CollectionError, match="too large"):
        adapter._sitemap_root("https://x.test/sitemap.xml")


def test_typed_errors_keep_their_messages():
    adapter = _site(lambda r: httpx.Response(404))
    with adapter, pytest.raises(RobotsUnavailable, match="Cannot verify robots.txt") as caught:
        adapter.products()
    assert caught.value.refused is False

    adapter = _site(lambda r: httpx.Response(403))
    with adapter, pytest.raises(RobotsUnavailable) as caught:
        adapter.products()
    assert caught.value.refused is True

    def redirect(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nAllow: /\n")
        return httpx.Response(302, headers={"location": "https://other.test/"})

    adapter = _site(redirect)
    with adapter, pytest.raises(RedirectRefused, match="not followed"):
        adapter._get("https://x.test/p")
