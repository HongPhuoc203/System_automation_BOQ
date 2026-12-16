from decimal import Decimal
from functools import lru_cache
from typing import List

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables or .env file."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Application
    APP_NAME: str = "ME-BOQ-Estimator"
    APP_ENV: str = "development"
    DEBUG: bool = True
    API_V1_PREFIX: str = "/api/v1"
    CORS_ORIGINS: str = "http://localhost:3000"

    # Database
    DATABASE_URL: str = (
        "postgresql+asyncpg://me_user:me_secret_password@localhost:5432/me_boq_db"
    )
    DATABASE_URL_SYNC: str = (
        "postgresql+psycopg://me_user:me_secret_password@localhost:5432/me_boq_db"
    )

    # Redis & Celery
    CELERY_BROKER_URL: str = "redis://localhost:6379/0"
    CELERY_RESULT_BACKEND: str = "redis://localhost:6379/1"

    # MinIO / S3
    MINIO_ENDPOINT: str = "localhost:9000"
    MINIO_PUBLIC_ENDPOINT: str = "localhost:9000"
    MINIO_ACCESS_KEY: str = "minioadmin"
    MINIO_SECRET_KEY: str = "minioadmin123"
    MINIO_BUCKET_NAME: str = "me-cad-assets"
    MINIO_USE_SSL: bool = False

    # AI Layer (LiteLLM / Ollama)
    LITELLM_CHAT_MODEL: str = "deepseek/deepseek-flash"
    LITELLM_EMBEDDING_MODEL: str = "ollama/qwen3-embedding:4b"
    EMBEDDING_DIMENSION: int = 1536
    OLLAMA_API_BASE: str = "http://host.docker.internal:11434"

    # CAD & Geometry
    ODA_CONVERTER_PATH: str = "/usr/bin/ODAFileConverter"
    CAD_MAX_TEXT_SEARCH_RADIUS_M: float = 1.5
    CAD_CURVE_FLATTENING_DISTANCE_M: float = 0.01
    CAD_VERTICAL_ASSOCIATION_TOLERANCE_M: float = Field(default=0.15, gt=0, allow_inf_nan=False)
    CAD_SHEET_DEDUP_TOLERANCE_M: float = Field(default=0.02, gt=0, allow_inf_nan=False)
    CAD_ROUTE_OVERLAP_TOLERANCE_M: float = Field(default=0.001, gt=0, allow_inf_nan=False)
    CAD_OUTLINE_DUPLICATE_TOLERANCE_M: float = Field(default=0.001, gt=0, allow_inf_nan=False)
    CAD_OUTLINE_MIN_WIDTH_M: float = Field(default=0.02, gt=0, allow_inf_nan=False)
    CAD_OUTLINE_MAX_WIDTH_M: float = Field(default=3.0, gt=0, allow_inf_nan=False)
    CAD_OUTLINE_MIN_ASPECT_RATIO: float = Field(default=4, gt=1, allow_inf_nan=False)
    CAD_SCHEDULE_DIFFERENCE_PCT: Decimal = Field(default=Decimal("10"), gt=0, allow_inf_nan=False)

    # Estimation Defaults (VN - TT 38/2026/TT-BXD)
    DEFAULT_PROVINCE_CODE: str = "79"
    DEFAULT_NORM_APPENDIX: str = "TT38/2026-TT-BXD"

    @property
    def cors_origins_list(self) -> List[str]:
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
