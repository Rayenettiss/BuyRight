import math

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_SCAN_SHOP_SECONDS = 120.0


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @field_validator("scan_shop_seconds", mode="before")
    @classmethod
    def positive_scan_shop_seconds(cls, value: object) -> object:
        try:
            seconds = float(value)
        except (TypeError, ValueError, OverflowError):
            return DEFAULT_SCAN_SHOP_SECONDS
        if isinstance(value, bool) or not math.isfinite(seconds) or seconds <= 0:
            return DEFAULT_SCAN_SHOP_SECONDS
        return seconds

    environment: str = "development"
    cors_origins: str = "http://localhost:3000"
    jwt_secret: str
    access_token_minutes: int = 15
    refresh_token_days: int = 7
    database_url: str
    qdrant_url: str = "http://localhost:6333"
    qdrant_api_key: str = ""

    # Semantic search indexing (python -m scripts.index_catalog)
    embedding_model: str = "sentence-transformers/paraphrase-multilingual-mpnet-base-v2"
    embedding_batch_size: int = 32
    qdrant_products_collection: str = "products"
    qdrant_chunks_collection: str = "product_chunks"

    # Google OAuth: empty client id/secret means the feature is switched off
    google_client_id: str = ""
    google_client_secret: str = ""
    google_redirect_uri: str = "http://localhost:8000/api/v1/auth/oauth/google/callback"
    frontend_url: str = "http://localhost:3000"

    # Password reset and email. Empty smtp_host = dev mode (the email is only logged)
    reset_token_minutes: int = 30
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "BuyRight <no-reply@buyright.local>"

    # AI explanations (Gemini). Empty key = the fixed template is used.
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    gemini_timeout_seconds: float = 8.0

    # Rate limiting
    trust_proxy_headers: bool = False
    rate_limit_enabled: bool = True

    # First scan: "live" reads each selected shop with its adapter and falls back to
    # the products already saved for that shop; "catalog" only uses the saved products.
    scan_mode: str = "live"
    # Product pages read per shop during a scan, at most (SpaceNet waits 10 s
    # between pages, so it reaches fewer within the time budget).
    scan_max_products: int = 40
    # Seconds spent reading one shop during a scan; what was read is kept.
    scan_shop_seconds: float = DEFAULT_SCAN_SHOP_SECONDS
    #: Shops of one scan read at the same time (each keeps its own pace).
    scan_parallel_shops: int = 4
    # Product pages read within this many hours are not fetched again.
    scan_fresh_hours: float = 12
    # Live search (search page, mode "new"): the chosen shops are read for the words
    # of the query. Bounded so a search never hangs.
    search_live_max_shops: int = 3
    search_live_max_products: int = 15  # product pages per shop
    search_live_shop_seconds: float = 45  # time budget per shop
    # A search job still "running" after this many minutes is a crashed one: it no
    # longer blocks a new live search.
    search_live_stale_minutes: float = 10


settings = Settings()
