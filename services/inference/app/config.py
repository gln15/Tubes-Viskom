"""Service settings, read from environment variables (or a local .env file)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

SERVICE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=SERVICE_DIR / ".env", extra="ignore")

    ckpt_path: Path = SERVICE_DIR / "model_artifacts" / "parameter_finetune.pt"
    device: str | None = None  # None = CUDA when available, else CPU
    model_version: str = "thoraxground-dn121-dbiobert-v1.0"
    default_threshold: float = 0.50
    prob_nofind_threshold: float = 0.50
    cors_origins: list[str] = ["http://localhost:3000"]
    max_image_bytes: int = 10 * 1024 * 1024  # JPG/PNG
    max_dicom_bytes: int = 25 * 1024 * 1024  # DICOM

    # Supabase: JWT verification (JWKS), verified-doctor lookup and audit log (service role, server only).
    supabase_url: str = ""
    supabase_service_role_key: str = ""
    supabase_jwt_secret: str = ""  # optional HS256 fallback for legacy projects
    rate_limit_per_minute: int = 20
    # Local development without Supabase only; never set in a deployed environment.
    auth_disabled: bool = False


@lru_cache
def get_settings() -> Settings:
    return Settings()
