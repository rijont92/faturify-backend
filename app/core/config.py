from functools import lru_cache
from typing import List

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    APP_NAME: str = "Faturify API"
    APP_ENV: str = "development"
    API_V1_PREFIX: str = "/api/v1"
    SECRET_KEY: str = "change-me-to-a-long-random-string"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 1440
    REFRESH_TOKEN_EXPIRE_DAYS: int = 30
    ALGORITHM: str = "HS256"

    DATABASE_URL: str = "postgresql+psycopg://faturify:faturify@localhost:5432/faturify"

    CORS_ORIGINS: str = "http://localhost:3000,http://127.0.0.1:3000"

    OPENAI_API_KEY: str = ""
    OPENAI_MODEL: str = "gpt-4o-mini"
    OPENAI_VISION_MODEL: str = "gpt-4o-mini"

    USE_MOCK_AI: bool = True
    UPLOAD_DIR: str = "uploads"
    LOW_STOCK_THRESHOLD: int = 50
    EXPIRY_WARNING_DAYS: int = 30
    DB_CONNECTION_TIMEOUT_SECONDS: int = 5

    @field_validator("OPENAI_API_KEY", mode="before")
    @classmethod
    def strip_api_key(cls, v: object) -> str:
        if v is None:
            return ""
        key = str(v).strip()
        # Allow .env values wrapped in quotes
        if (key.startswith('"') and key.endswith('"')) or (
            key.startswith("'") and key.endswith("'")
        ):
            key = key[1:-1].strip()
        return key

    @field_validator("USE_MOCK_AI", mode="before")
    @classmethod
    def parse_bool(cls, v: object) -> bool:
        if isinstance(v, bool):
            return v
        if v is None or v == "":
            return True
        return str(v).lower() in {"1", "true", "yes", "on"}

    @property
    def cors_origins_list(self) -> List[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def openai_enabled(self) -> bool:
        return bool(self.OPENAI_API_KEY.strip()) and not self.USE_MOCK_AI


@lru_cache
def get_settings() -> Settings:
    return Settings()
