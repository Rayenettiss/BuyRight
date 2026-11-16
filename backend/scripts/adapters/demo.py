from decimal import Decimal

from scripts.adapters.base import CatalogOffer, CatalogProduct

PRODUCTS = [
    CatalogProduct("laptop-dell-3520", "Dell Inspiron 15 3520", "Dell", "Laptop polyvalent avec écran 15,6 pouces.", "Laptops", {"ram_gb": 8, "storage": "512 GB SSD"}),
    CatalogProduct("phone-samsung-a35", "Samsung Galaxy A35", "Samsung", "Smartphone Android 5G.", "Smartphones", {"storage": "128 GB", "network": "5G"}),
    CatalogProduct("tv-tcl-c655", "TCL QLED 55C655", "TCL", "Téléviseur QLED 55 pouces.", "TVs", {"size_inches": 55, "resolution": "4K"}),
    CatalogProduct("washer-beko-wtv", "Beko WTV 8744 XW", "Beko", "Lave-linge frontal.", "Washing Machines", {"capacity_kg": 8}),
]

OFFERS = [
    CatalogOffer("laptop-dell-3520", "mytek", "demo:dell-3520-8-512", Decimal("2199.000"), "https://www.mytek.tn/dell-inspiron-3520-demo.html", "in_stock"),
    CatalogOffer("laptop-dell-3520", "tunisianet", "demo:dell-3520-8-512", Decimal("2249.000"), "https://www.tunisianet.com.tn/demo/dell-inspiron-3520", "in_stock"),
    CatalogOffer("laptop-dell-3520", "mytek", "demo:dell-3520-16-1tb", Decimal("2599.000"), "https://www.mytek.tn/dell-inspiron-3520-16gb-demo.html", "in_stock"),
    CatalogOffer("phone-samsung-a35", "wiki", "demo:samsung-a35-128", Decimal("1399.000"), "https://www.wiki.tn/smartphone-samsung-galaxy-a35-demo", "unknown"),
    CatalogOffer("tv-tcl-c655", "mytek", "demo:tcl-55c655", Decimal("2499.000"), "https://www.mytek.tn/tcl-55c655-demo.html", "in_stock"),
]


class DemoAdapter:
    """Deterministic, local sample source used by the seed command."""

    def products(self) -> list[CatalogProduct]:
        return PRODUCTS

    def offers(self) -> list[CatalogOffer]:
        return OFFERS
