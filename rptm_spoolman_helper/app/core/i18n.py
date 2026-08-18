"""Translation catalog loading with German default, English fallback and release overlays."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.core.config import settings

LOCALE_DIR = Path(__file__).resolve().parents[1] / "locales"
RELEASE_LOCALE_DIR = LOCALE_DIR / "release110"


def _merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged: dict[str, Any] = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _merge(merged[key], value)
        else:
            merged[key] = value
    return merged


@lru_cache(maxsize=None)
def load_raw_catalog(language: str) -> dict[str, Any]:
    if language not in settings.supported_languages:
        language = settings.fallback_language
    path = LOCALE_DIR / f"{language}.json"
    return json.loads(path.read_text(encoding="utf-8"))


@lru_cache(maxsize=None)
def load_release_catalog(language: str) -> dict[str, Any]:
    if language not in settings.supported_languages:
        language = settings.fallback_language
    path = RELEASE_LOCALE_DIR / f"{language}.json"
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def resolve_language(language: str | None) -> str:
    if not language:
        return settings.default_language
    normalized = language.strip().lower().split("-", 1)[0]
    if normalized in settings.supported_languages:
        return normalized
    return settings.fallback_language


def get_catalog(language: str | None) -> dict[str, Any]:
    selected_language = resolve_language(language)
    fallback = load_raw_catalog(settings.fallback_language)
    selected = load_raw_catalog(selected_language)
    merged = _merge(fallback, selected)
    release_fallback = load_release_catalog(settings.fallback_language)
    release_selected = load_release_catalog(selected_language)
    return _merge(_merge(merged, release_fallback), release_selected)


def flatten_keys(value: dict[str, Any], prefix: str = "") -> set[str]:
    keys: set[str] = set()
    for key, child in value.items():
        current = f"{prefix}.{key}" if prefix else key
        if isinstance(child, dict):
            keys.update(flatten_keys(child, current))
        else:
            keys.add(current)
    return keys
