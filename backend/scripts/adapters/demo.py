from decimal import Decimal

from scripts.adapters.base import CatalogOffer, CatalogProduct

PRODUCTS = [
    CatalogProduct("laptop-dell-3520", "Dell Inspiron 15 3520", "Dell", "All-round laptop with a 15.6-inch screen.", "Laptops", {"ram_gb": 8, "storage": "512 GB SSD"}),
    CatalogProduct("phone-samsung-a35", "Samsung Galaxy A35", "Samsung", "5G Android smartphone.", "Smartphones", {"storage": "128 GB", "network": "5G"}),
    CatalogProduct("tv-tcl-c655", "TCL QLED 55C655", "TCL", "55-inch QLED TV.", "TVs", {"size_inches": 55, "resolution": "4K"}),
    CatalogProduct("washer-beko-wtv", "Beko WTV 8744 XW", "Beko", "Front-loading washing machine.", "Washing Machines", {"capacity_kg": 8}),
]

OFFERS = [
    CatalogOffer("laptop-dell-3520", "spacenet", "demo:dell-3520-8-512", Decimal("2199.000"), "https://spacenet.tn/demo/dell-inspiron-3520", "in_stock"),
    CatalogOffer("laptop-dell-3520", "tunisianet", "demo:dell-3520-8-512", Decimal("2249.000"), "https://www.tunisianet.com.tn/demo/dell-inspiron-3520", "in_stock"),
    CatalogOffer("laptop-dell-3520", "electro-tounes", "demo:dell-3520-16-1tb", Decimal("2599.000"), "https://et.com.tn/demo/dell-inspiron-3520", "in_stock"),
    CatalogOffer("phone-samsung-a35", "electro-tounes", "demo:samsung-a35-128", Decimal("1399.000"), "https://et.com.tn/demo/smartphone-samsung-galaxy-a35", "unknown"),
    CatalogOffer("tv-tcl-c655", "spacenet", "demo:tcl-55c655", Decimal("2499.000"), "https://spacenet.tn/demo/tcl-55c655", "in_stock"),
]


# Extra products for demos (prices 39 to 1499 DT so every verdict shows). Only the
# seed command adds them; tests use the four products above.
DEMO_EXTRA_PRODUCTS = [
    CatalogProduct("laptop-lenovo-ideapad-1", "Lenovo IdeaPad 1 14", "Lenovo", "Light 14-inch laptop for study.", "Laptops", {"ram_gb": 8, "storage": "256 GB SSD"}),
    CatalogProduct("laptop-hp-250-g9", "HP 250 G9", "HP", "15.6-inch laptop for everyday work.", "Laptops", {"ram_gb": 8, "storage": "512 GB SSD"}),
    CatalogProduct("phone-redmi-13c", "Xiaomi Redmi 13C", "Xiaomi", "Budget Android smartphone.", "Smartphones", {"storage": "128 GB"}),
    CatalogProduct("phone-galaxy-a15", "Samsung Galaxy A15", "Samsung", "Android smartphone with a 6.5-inch screen.", "Smartphones", {"storage": "128 GB"}),
    CatalogProduct("tablet-redmi-pad-se", "Xiaomi Redmi Pad SE", "Xiaomi", "11-inch Android tablet.", "Tablets", {"storage": "128 GB"}),
    CatalogProduct("monitor-samsung-24", "Samsung 24-inch FHD monitor", "Samsung", "24-inch IPS monitor, 75 Hz.", "Monitors", {"size_inches": 24}),
    CatalogProduct("audio-jbl-tune-520bt", "JBL Tune 520BT", "JBL", "Wireless on-ear headphones.", "Audio", {"battery_hours": 57}),
    CatalogProduct("audio-jbl-go-3", "JBL Go 3", "JBL", "Small waterproof Bluetooth speaker.", "Audio", {"battery_hours": 5}),
    CatalogProduct("acc-logitech-m185", "Logitech M185 wireless mouse", "Logitech", "Compact wireless mouse.", "Accessories", {}),
    CatalogProduct("acc-hp-backpack", "HP Prelude 15.6 backpack", "HP", "Laptop backpack.", "Accessories", {}),
    CatalogProduct("gaming-ps5-controller", "DualSense controller", "Sony", "PS5 wireless controller.", "Gaming Accessories", {}),
    CatalogProduct("coffee-delonghi-dedica", "De'Longhi Dedica EC685", "De'Longhi", "Espresso machine.", "Coffee Machines", {}),
]

DEMO_EXTRA_OFFERS = [
    CatalogOffer("laptop-lenovo-ideapad-1", "tunisianet", "demo:ideapad-1-14", Decimal("999.000"), "https://www.tunisianet.com.tn/demo/lenovo-ideapad-1", "in_stock"),
    CatalogOffer("laptop-hp-250-g9", "spacenet", "demo:hp-250-g9", Decimal("1499.000"), "https://spacenet.tn/demo/hp-250-g9", "in_stock"),
    CatalogOffer("phone-redmi-13c", "tunisianet", "demo:redmi-13c", Decimal("399.000"), "https://www.tunisianet.com.tn/demo/redmi-13c", "in_stock"),
    CatalogOffer("phone-redmi-13c", "electro-tounes", "demo:redmi-13c", Decimal("429.000"), "https://et.com.tn/demo/redmi-13c", "in_stock"),
    CatalogOffer("phone-galaxy-a15", "spacenet", "demo:galaxy-a15", Decimal("599.000"), "https://spacenet.tn/demo/galaxy-a15", "in_stock"),
    CatalogOffer("tablet-redmi-pad-se", "tunisianet", "demo:redmi-pad-se", Decimal("699.000"), "https://www.tunisianet.com.tn/demo/redmi-pad-se", "in_stock"),
    CatalogOffer("monitor-samsung-24", "spacenet", "demo:samsung-24-fhd", Decimal("379.000"), "https://spacenet.tn/demo/samsung-24-fhd", "in_stock"),
    CatalogOffer("audio-jbl-tune-520bt", "electro-tounes", "demo:jbl-tune-520bt", Decimal("189.000"), "https://et.com.tn/demo/jbl-tune-520bt", "in_stock"),
    CatalogOffer("audio-jbl-tune-520bt", "spacenet", "demo:jbl-tune-520bt", Decimal("199.000"), "https://spacenet.tn/demo/jbl-tune-520bt", "in_stock"),
    CatalogOffer("audio-jbl-go-3", "tunisianet", "demo:jbl-go-3", Decimal("119.000"), "https://www.tunisianet.com.tn/demo/jbl-go-3", "in_stock"),
    CatalogOffer("acc-logitech-m185", "spacenet", "demo:logitech-m185", Decimal("39.000"), "https://spacenet.tn/demo/logitech-m185", "in_stock"),
    CatalogOffer("acc-hp-backpack", "tunisianet", "demo:hp-prelude", Decimal("69.000"), "https://www.tunisianet.com.tn/demo/hp-prelude", "in_stock"),
    CatalogOffer("gaming-ps5-controller", "electro-tounes", "demo:dualsense", Decimal("279.000"), "https://et.com.tn/demo/dualsense", "in_stock"),
    CatalogOffer("coffee-delonghi-dedica", "electro-tounes", "demo:dedica-ec685", Decimal("899.000"), "https://et.com.tn/demo/delonghi-dedica", "in_stock"),
]


class DemoAdapter:
    """Deterministic, local sample source used by the seed command."""

    def __init__(self, *, extra: bool = False) -> None:
        self.extra = extra

    def products(self) -> list[CatalogProduct]:
        return PRODUCTS + DEMO_EXTRA_PRODUCTS if self.extra else PRODUCTS

    def offers(self) -> list[CatalogOffer]:
        return OFFERS + DEMO_EXTRA_OFFERS if self.extra else OFFERS
