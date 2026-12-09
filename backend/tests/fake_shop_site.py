"""A fake shop website for tests of shops added by link (no DNS, no network)."""

from collections.abc import Callable

import httpx

PUBLIC_IP = "93.184.216.34"
ROBOTS_OK = "User-agent: *\nAllow: /\nSitemap: https://{host}/sitemap.xml\n"


def product_page(n: int, *, priced: bool = True, host: str = "newshop.tn") -> str:
    price = f'"offers":{{"@type":"Offer","price":"{1000 + n}","priceCurrency":"TND"}},' if priced else ""
    return (
        '<html><head><script type="application/ld+json">'
        f'{{"@context":"https://schema.org","@type":"Product","name":"Laptop Model {n}",'
        f'"sku":"SKU-{n}","brand":{{"@type":"Brand","name":"Acme"}},{price}'
        f'"image":"https://{host}/img/{n}.jpg"}}</script></head><body>laptop {n}</body></html>'
    )


class FakeSite:
    """Routes by path. ``calls`` records every request path (and the Host it was sent to)."""

    def __init__(self, host: str = "newshop.tn", *, products: int = 6, priced: int | None = None,
                 robots: str | int | None = None, sitemap: str | None = None,
                 on_request: Callable[[httpx.Request], None] | None = None):
        self.host = host
        self.calls: list[str] = []
        self.on_request = on_request
        priced = products if priced is None else priced
        self.robots = ROBOTS_OK.format(host=host) if robots is None else robots
        urls = "".join(f"<url><loc>https://{host}/products/laptop-{n}</loc></url>" for n in range(products))
        # robots.txt -> /sitemap.xml (an index) -> /product-sitemap.xml (the product URLs)
        self.product_sitemap = f"<urlset>{urls}</urlset>"
        self.sitemap = sitemap if sitemap is not None else (
            f"<sitemapindex><sitemap><loc>https://{host}/product-sitemap.xml</loc></sitemap></sitemapindex>"
        )
        self.pages = {f"/products/laptop-{n}": product_page(n, priced=n < priced, host=host) for n in range(products)}
        self.extra: dict[str, httpx.Response] = {}

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        self.calls.append(path)
        if self.on_request:
            self.on_request(request)
        if path in self.extra:
            return self.extra[path]
        if path == "/robots.txt":
            if isinstance(self.robots, int):
                return httpx.Response(self.robots)
            return httpx.Response(200, text=self.robots)
        if path == "/sitemap.xml":
            return httpx.Response(200, content=self.sitemap)
        if path == "/product-sitemap.xml":
            return httpx.Response(200, content=self.product_sitemap)
        if path in self.pages:
            return httpx.Response(200, text=self.pages[path])
        return httpx.Response(404)

    @property
    def product_calls(self) -> list[str]:
        return [p for p in self.calls if p.startswith("/products/")]
