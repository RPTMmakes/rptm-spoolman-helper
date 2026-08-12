"""Central application configuration."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _env_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True, slots=True)
class Settings:
    """Runtime settings shared by all application modules."""

    app_name: str = "RPTM Spoolman Helper"
    slug: str = "rptm_spoolman_helper"
    version: str = "1.0.0"
    port: int = int(os.getenv("RPTM_PORT", "8765"))
    log_level: str = os.getenv("RPTM_LOG_LEVEL", "info").lower()
    data_dir: Path = Path(os.getenv("RPTM_DATA_DIR", "/data"))
    spoolman_url: str = os.getenv(
        "RPTM_SPOOLMAN_URL",
        "http://homeassistant.local:7912",
    ).rstrip("/")
    spoolman_timeout: float = float(os.getenv("RPTM_SPOOLMAN_TIMEOUT", "8"))
    default_language: str = "de"
    fallback_language: str = "en"
    supported_languages: tuple[str, ...] = ("de", "en")
    write_enabled: bool = _env_bool("RPTM_WRITE_ENABLED", False)
    preview_ttl_minutes: int = int(os.getenv("RPTM_PREVIEW_TTL_MINUTES", "30"))

    @property
    def preview_only(self) -> bool:
        """Report whether this runtime is globally locked to previews."""
        return not self.write_enabled


settings = Settings()
