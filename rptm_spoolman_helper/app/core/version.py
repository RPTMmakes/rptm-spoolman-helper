"""Read the application version from the Home Assistant app manifest."""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path


APP_ROOT = Path(__file__).resolve().parents[2]
CONFIG_PATH = APP_ROOT / "config.yaml"
_VERSION_PATTERN = re.compile(
    r"^version:\s*[\"']?([^\s#\"']+)[\"']?\s*(?:#.*)?$",
    re.MULTILINE,
)


@lru_cache(maxsize=1)
def read_version(path: Path = CONFIG_PATH) -> str:
    """Return the single authoritative version from ``config.yaml``."""
    try:
        contents = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise RuntimeError(f"Version source is unavailable: {path}") from exc

    match = _VERSION_PATTERN.search(contents)
    if not match:
        raise RuntimeError(f"No top-level version found in {path}")
    return match.group(1)


VERSION = read_version()
