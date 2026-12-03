from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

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

    # Rate limiting
    trust_proxy_headers: bool = False
    rate_limit_enabled: bool = True

    # First scan: "live" reads each selected shop with its adapter and falls back to
    # the products already saved for that shop; "catalog" only uses the saved products.
    scan_mode: str = "live"
    # Pages read per shop during a scan (SpaceNet waits 10 s between pages).
    scan_max_pages: int = 3


settings = Settings()