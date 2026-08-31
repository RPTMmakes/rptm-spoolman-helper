import asyncio

import httpx

from app.core.config import settings
from app.services.status_service import health_payload, instance_payload, version_payload


def test_health_payload_is_ok() -> None:
    payload = health_payload()

    assert payload["status"] == "ok"
    assert payload["service"] == "RPTM Spoolman Helper"
    assert payload["version"] == settings.version


def test_version_payload_contains_version() -> None:
    payload = version_payload()

    assert payload == {
        "name": "RPTM Spoolman Helper",
        "version": settings.version,
    }


def test_instance_payload_is_stable_for_the_current_process() -> None:
    first = instance_payload()
    second = instance_payload()

    assert first == second
    assert first["version"] == settings.version
    assert len(first["boot_id"]) >= 20


def test_instance_route_is_registered_normally() -> None:
    from app.main import app

    async def request() -> httpx.Response:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.get("/api/helper/instance")

    response = asyncio.run(request())

    assert response.status_code == 200
    assert response.json() == instance_payload()
