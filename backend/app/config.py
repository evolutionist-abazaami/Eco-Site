"""Settings, read from the environment or backend/.env."""
import ssl
from pathlib import Path
from typing import Literal

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND = Path(__file__).resolve().parents[1]
DEV_SECRET = "development-only-secret-change-me-please"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND / ".env", env_prefix="ECOSITE_", extra="ignore")

    environment: str = "development"  # development | production
    # The API role must not own the tables, otherwise row-level security is bypassed.
    database_url: str = "postgresql+pg8000://ecosite_app:ecosite_app@127.0.0.1:54329/ecosite"
    migration_database_url: str = "postgresql+pg8000://postgres@127.0.0.1:54329/ecosite"
    database_ssl: bool = False  # hosted databases need an encrypted connection
    secret_key: str = DEV_SECRET
    token_hours: int = 12
    # Development only: store geometry as GeoJSON where PostGIS cannot be loaded.
    dev_without_postgis: bool = False
    storage_dir: Path = BACKEND.parent / "storage"
    storage: Literal["disk", "database"] = "disk"  # database: storage_dir is only a cache
    max_upload_mb: int = 200
    user_quota_mb: int = 0  # total uploads per person, 0 for no limit
    # Hosts that stop a process between requests: finish jobs before answering.
    inline_jobs: bool = False
    root_path: str = ""  # set when a proxy sends /api/... without removing the prefix
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]
    frontend_url: str = "http://localhost:5173"
    embedded_worker: bool = True
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""

    @model_validator(mode="after")
    def safe_production(self):
        if self.environment == "production" and self.dev_without_postgis:
            raise ValueError("ECOSITE_DEV_WITHOUT_POSTGIS cannot be used in production.")
        if self.environment == "production" and (self.secret_key == DEV_SECRET or len(self.secret_key) < 32):
            raise ValueError("Set ECOSITE_SECRET_KEY to a random value of at least 32 characters.")
        return self

    def connect_args(self) -> dict:
        return {"ssl_context": ssl.create_default_context()} if self.database_ssl else {}


settings = Settings()
