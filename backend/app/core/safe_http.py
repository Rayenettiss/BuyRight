"""HTTP that is safe to point at an address a user typed (SSRF guard).

Shops added by link are read by the generic reader. Every request it makes goes
through GuardedTransport, which:

- accepts only http/https, ports 80/443 and no user name or password;
- refuses localhost, single-label and internal-looking host names;
- resolves the host itself and refuses it if ANY answer is not a public address
  (private, loopback, link-local, CGNAT, reserved, IPv4-mapped, 6to4, NAT64, Teredo);
- connects to the address it checked (pinned), so a second DNS lookup cannot
  point somewhere else (DNS rebinding); TLS still verifies the original host name;
- does this for every request, so each redirect hop is checked too;
- asks for an uncompressed body, caps its size, and stops at a deadline.

The exceptions here are plain Exceptions on purpose: they are not
httpx.RequestError (so the reader does not retry them) and not OSError (so the
reader does not treat them as a broken sitemap).
"""

from __future__ import annotations

import ipaddress
import os
import socket
import ssl
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout

import httpx

MAX_RESPONSE_BYTES = 10 * 1024 * 1024
DNS_TIMEOUT = 3.0
ALLOWED_PORTS = (None, 80, 443)

_BLOCKED_SUFFIXES = (
    ".localhost",
    ".local",
    ".internal",
    ".lan",
    ".home.arpa",
    ".intranet",
    ".corp",
    ".test",
    ".invalid",
    ".example",
)
_NAT64 = ipaddress.ip_network("64:ff9b::/96")

_DNS_POOL = ThreadPoolExecutor(max_workers=4, thread_name_prefix="dns")


class UnsafeAddressError(Exception):
    """The host is, or resolves to, a private, local or reserved address."""


class HostNotFoundError(Exception):
    """The host name did not resolve."""


class ReadDeadlineError(Exception):
    """The time allowed for reading this site is used up."""


class ResponseTooLargeError(Exception):
    """A response is bigger than the cap."""


class UnsafeUrlError(Exception):
    """The scheme, port or user info of a URL is not accepted."""


def is_public_ip(value: str | ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """True only for an address that is routable on the public internet."""
    try:
        ip = (
            value
            if isinstance(value, ipaddress.IPv4Address | ipaddress.IPv6Address)
            else ipaddress.ip_address(str(value).split("%", 1)[0].strip())
        )
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None:
            return is_public_ip(ip.ipv4_mapped)
        if ip.sixtofour is not None:
            return is_public_ip(ip.sixtofour)
        if ip.teredo is not None:
            return False
        if ip in _NAT64:
            return is_public_ip(ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF))
    return bool(
        ip.is_global
        and not ip.is_multicast
        and not ip.is_reserved
        and not ip.is_link_local
    )


def check_host_name(host: str) -> None:
    """Refuse host names that are local or internal by their shape (not IP literals)."""
    name = host.rstrip(".").lower()
    if not name or "." not in name or name == "localhost":
        raise UnsafeAddressError("single-label or local host name")
    if any(name.endswith(suffix) for suffix in _BLOCKED_SUFFIXES):
        raise UnsafeAddressError("local or internal host name")
    labels = name.split(".")
    # 2130706433, 0x7f.1, 127.1: numeric forms some resolvers read as an IP address.
    if all(
        label.isdecimal() or (label.startswith("0x") and len(label) > 2) for label in labels
    ):
        raise UnsafeAddressError("numeric host name")


def resolve_host(host: str) -> list[str]:
    """The addresses of host (IPv4 first). Raises HostNotFoundError."""
    future = _DNS_POOL.submit(socket.getaddrinfo, host, None, proto=socket.IPPROTO_TCP)
    try:
        infos = future.result(timeout=DNS_TIMEOUT)
    except (OSError, FutureTimeout, UnicodeError) as exc:
        raise HostNotFoundError(f"could not resolve {host}") from exc
    found: list[str] = []
    for info in infos:
        address = str(info[4][0]).split("%", 1)[0]
        if address not in found:
            found.append(address)
    if not found:
        raise HostNotFoundError(f"no address for {host}")
    found.sort(key=lambda a: ":" in a)  # IPv4 first (stable)
    return found


def default_inner_transport() -> httpx.BaseTransport:
    """The real network transport (no env proxies: the address must be ours to check)."""
    # Same trust-store choice as the generic reader (see web_catalog.py).
    verify = ssl.create_default_context() if os.name == "nt" else True
    return httpx.HTTPTransport(verify=verify, retries=0)


class _CappedStream(httpx.SyncByteStream):
    """Passes bytes through and fails once more than max_bytes went by."""

    def __init__(self, stream, max_bytes: int):
        self._stream = stream
        self._max = max_bytes

    def __iter__(self) -> Iterator[bytes]:
        total = 0
        for chunk in self._stream:
            total += len(chunk)
            if total > self._max:
                raise ResponseTooLargeError("response is too large")
            yield chunk

    def close(self) -> None:
        close = getattr(self._stream, "close", None)
        if close:
            close()


class GuardedTransport(httpx.BaseTransport):
    """An httpx transport that only talks to public addresses (see module docstring)."""

    def __init__(
        self,
        inner: httpx.BaseTransport | None = None,
        *,
        resolver: Callable[[str], list[str]] | None = None,
        deadline: float | None = None,
        clock: Callable[[], float] = time.monotonic,
        max_bytes: int = MAX_RESPONSE_BYTES,
        pin: bool = True,
    ):
        self.inner = inner
        self.resolver = resolver
        self.deadline = deadline
        self.clock = clock
        self.max_bytes = max_bytes
        self.pin = pin

    def _inner(self) -> httpx.BaseTransport:
        if self.inner is None:
            # Looked up at call time, so tests can replace it.
            self.inner = default_inner_transport()
        return self.inner

    def _addresses(self, host: str) -> list[str]:
        try:
            ipaddress.ip_address(host)
        except ValueError:
            pass
        else:
            if not is_public_ip(host):
                raise UnsafeAddressError("private or local address")
            return [host]
        check_host_name(host)
        resolve = self.resolver or resolve_host  # module attribute: patchable
        addresses = list(resolve(host))
        if not addresses:
            raise HostNotFoundError(f"no address for {host}")
        if not all(is_public_ip(a) for a in addresses):
            raise UnsafeAddressError("private or local address")
        return addresses

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        remaining = None
        if self.deadline is not None:
            remaining = self.deadline - self.clock()
            if remaining <= 0:
                raise ReadDeadlineError("time is up")

        url = request.url
        if url.scheme not in ("http", "https"):
            raise UnsafeUrlError("only http and https")
        if url.userinfo:
            raise UnsafeUrlError("user name or password in the link")
        if url.port not in ALLOWED_PORTS:
            raise UnsafeUrlError("port not allowed")

        host = url.host
        addresses = self._addresses(host)

        headers = request.headers.copy()
        headers["accept-encoding"] = "identity"
        extensions = dict(request.extensions)
        if remaining is not None and isinstance(extensions.get("timeout"), dict):
            extensions["timeout"] = {
                key: remaining if value is None else min(value, remaining)
                for key, value in extensions["timeout"].items()
            }

        targets = addresses[:3] if self.pin else [None]
        last_error: Exception | None = None
        for address in targets:
            forwarded_ext = dict(extensions)
            target_url = url
            if address is not None:
                target_url = url.copy_with(host=address)
                if url.scheme == "https":
                    forwarded_ext["sni_hostname"] = host
            forwarded = httpx.Request(
                request.method,
                target_url,
                headers=headers,
                stream=request.stream,
                extensions=forwarded_ext,
            )
            try:
                response = self._inner().handle_request(forwarded)
            except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
                last_error = exc  # try the next checked address
                continue
            return self._capped(response)
        assert last_error is not None
        raise last_error

    def _capped(self, response: httpx.Response) -> httpx.Response:
        length = response.headers.get("content-length")
        if length and length.isdecimal() and int(length) > self.max_bytes:
            response.close()
            raise ResponseTooLargeError("response is too large")
        return httpx.Response(
            response.status_code,
            headers=response.headers,
            stream=_CappedStream(response.stream, self.max_bytes),
            extensions=response.extensions,
        )

    def close(self) -> None:
        if self.inner is not None:
            self.inner.close()
