"""Small runtime hooks for RPTM Spoolman Helper 1.1.0."""

from __future__ import annotations

import secrets

from app.api import routes
from app.core.config import settings

_BOOT_ID = secrets.token_urlsafe(18)


@routes.router.get("/helper/instance", tags=["helper", "system"])
async def helper_instance() -> dict[str, str]:
    """Return an ID that changes whenever this Helper process starts."""
    return {"boot_id": _BOOT_ID, "version": settings.version}
