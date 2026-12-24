"""Settings, read from the environment or backend/.env."""
from pathlib import Path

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
    secret_key: str = DEV_SECRET
    token_hours: int = 12
    # Development only: store geometry as GeoJSON where PostGIS cannot be loaded.
    dev_without_postgis: bool = False
    storage_dir: Path = BACKEND.parent / "storage"
    max_upload_mb: int = 200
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


settings = Settings()
