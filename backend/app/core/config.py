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


settings = Settings()