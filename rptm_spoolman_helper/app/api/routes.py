"""Public API routes."""

from __future__ import annotations

from typing import Any, Literal
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from fastapi import APIRouter, HTTPException, Request, Response, status
from pydantic import BaseModel, Field

from app.core.config import settings
from app.core.i18n import get_catalog, resolve_language
from app.models.spoolman import (
    CaptureExecuteRequest,
    CapturePreviewRequest,
    SpoolMaintenanceExecuteRequest,
    SpoolMaintenancePreviewRequest,
    SpoolLifecycleExecuteRequest,
    SpoolLifecyclePreviewRequest,
    SpoolFilamentChangeExecuteRequest,
    SpoolFilamentChangePreviewRequest,
    SpoolAssignmentExecuteRequest,
    SpoolAssignmentPreviewRequest,
    LocationCreateExecuteRequest,
    LocationCreatePreviewRequest,
)
from app.services.capture_preview_service import (
    CapturePreviewError,
    build_capture_preview,
)
from app.services.capture_execution_service import (
    CaptureExecutionError,
    capture_execution_service,
)
from app.services.helper_settings_service import (
    HelperPreferences,
    LabelTemplatePreferences,
    helper_settings_service,
)
from app.services.ha_tray_registry_service import (
    HomeAssistantTrayRegistryError,
    ha_tray_registry_service,
)
from app.services.location_sync_service import (
    LocationSyncError,
    location_sync_service,
)
from app.services.spoolman_service import (
    SpoolmanConnectionError,
    SpoolmanOperationError,
    spoolman_client,
)
from app.services.spool_assignment_service import (
    SpoolAssignmentError,
    spool_assignment_service,
)
from app.services.virtual_location_assignment_service import (
    VirtualLocationAssignmentError,
    virtual_location_assignment_service,
)
from app.services.label_service import render_label_svg, render_qr_svg
from app.services.location_catalog_service import (
    LocationCatalogError,
    location_catalog_service,
)
from app.services.spool_maintenance_service import (
    SpoolMaintenanceError,
    build_spool_maintenance_preview,
    spool_maintenance_service,
)
from app.services.spool_lifecycle_service import (
    SpoolLifecycleError,
    build_spool_lifecycle_preview,
    spool_lifecycle_service,
)
from app.services.spool_filament_change_service import (
    SpoolFilamentChangeError,
    build_spool_filament_change_preview,
    spool_filament_change_service,
)
from app.services.status_service import health_payload, instance_payload, version_payload
from app.services.spoolmansync_service import (
    SpoolmanSyncConnectionError,
    spoolmansync_client,
)
from app.services.supervisor_service import (
    SupervisorConnectionError,
    supervisor_client,
)

router = APIRouter()


async def _spoolmansync_location_sync_enabled() -> bool:
    """Return whether SpoolmanSync itself currently writes Spoolman locations."""
    try:
        payload = await spoolmansync_client.get_settings()
    except SpoolmanSyncConnectionError:
        return False
    return bool(payload.get("sync_spoolman_location"))


def _raise_spoolmansync_location_conflict() -> None:
    raise HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail={"key": "error.spoolmansync_location_sync_conflict", "params": {}},
    )


class LocationSyncExecuteRequest(BaseModel):
    preview_id: str = Field(min_length=20, max_length=128)
    confirmation: Literal["WRITE_LOCATIONS_TO_SPOOLMAN"]


@router.get("/health", tags=["system"])
async def health() -> dict[str, str]:
    """Return application health information."""
    return health_payload()


@router.get("/version", tags=["system"])
async def version() -> dict[str, str]:
    """Return application version information."""
    return version_payload()


@router.get("/helper/instance", tags=["helper", "system"])
async def helper_instance() -> dict[str, str]:
    """Return an ID that changes whenever this Helper process starts."""
    return instance_payload()


@router.get("/settings", tags=["system"])
async def public_settings(
    request: Request,
) -> dict[str, Any]:
    """Expose only non-sensitive runtime settings to the frontend."""
    ingress_path = str(
        getattr(request.state, "ingress_path", "")
    ).rstrip("/")

    forwarded_proto = request.headers.get("x-forwarded-proto") or request.url.scheme
    forwarded_host = request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc
    public_path = f"/local_{settings.slug}"
    # Home Assistant Ingress URLs contain a temporary token. Printed QR codes
    # must always use the stable local app route instead.
    suggested_public_url = f"{forwarded_proto}://{forwarded_host}{public_path}"

    return {
        "app_name": settings.app_name,
        "slug": settings.slug,
        "version": settings.version,
        "port": settings.port,
        "ingress": bool(ingress_path),
        "ingress_path": ingress_path or None,
        "public_path": public_path,
        "suggested_qr_base_url": suggested_public_url,
        "spoolman_url": settings.spoolman_url,
        "spoolman_timeout": settings.spoolman_timeout,
        "default_language": settings.default_language,
        "fallback_language": settings.fallback_language,
        "supported_languages": settings.supported_languages,
    }


@router.get("/i18n/{language}", tags=["i18n"])
async def i18n_catalog(language: str) -> dict[str, Any]:
    """Return a complete selected catalog with English key fallback."""
    selected = resolve_language(language)
    return {
        "language": selected,
        "default_language": settings.default_language,
        "fallback_language": settings.fallback_language,
        "catalog": get_catalog(selected),
    }


def _raise_spoolman_http_error(
    exc: SpoolmanConnectionError | SpoolmanOperationError,
) -> None:
    raise HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail=str(exc),
    ) from exc


@router.get("/home-assistant/spoolmansync", tags=["home-assistant"])
async def home_assistant_spoolmansync() -> dict[str, Any]:
    """Resolve Home Assistant links for the installed SpoolmanSync app."""
    try:
        addon = await supervisor_client.find_spoolmansync()
    except SupervisorConnectionError:
        addon = None

    slug = str((addon or {}).get("slug") or "").strip()
    if not slug:
        return {
            "available": False,
            "slug": None,
            "info_url": None,
            "logs_url": None,
        }

    return {
        "available": True,
        "slug": slug,
        "name": str(addon.get("name") or "SpoolmanSync"),
        "info_url": f"/config/app/{slug}/info",
        "logs_url": f"/config/app/{slug}/logs",
    }




@router.get("/home-assistant/spoolmansync/inventory", tags=["home-assistant"])
async def home_assistant_spoolmansync_inventory(force: bool = False) -> dict[str, Any]:
    """Return the read-only real and virtual printer topology from SpoolmanSync."""
    try:
        return await spoolmansync_client.get_inventory(force=force)
    except SpoolmanSyncConnectionError as exc:
        return {
            "available": False,
            "source": None,
            "printers": [],
            "virtual_printers": [],
            "message": str(exc),
        }


@router.get("/home-assistant/spoolmansync/logs", tags=["home-assistant"])
async def home_assistant_spoolmansync_logs(lines: int = 400) -> dict[str, Any]:
    """Return SpoolmanSync activity events; raw add-on logs are fallback only."""
    try:
        structured_payload = await spoolmansync_client.get_activity_logs(
            limit=min(max(int(lines), 20), 100),
            filter_name="all",
        )
        return {
            "available": True,
            "source": structured_payload.get("source"),
            "logs": "",
            "entries": structured_payload.get("logs", []),
            "pagination": structured_payload.get("pagination", {}),
        }
    except SpoolmanSyncConnectionError:
        pass

    try:
        addon = await supervisor_client.find_spoolmansync()
        slug = str((addon or {}).get("slug") or (addon or {}).get("id") or "").strip()
        if not slug:
            return {"available": False, "logs": "", "entries": [], "slug": None}
        logs = await supervisor_client.get_addon_logs(slug, lines=lines)
        return {
            "available": True,
            "slug": slug,
            "name": str((addon or {}).get("name") or "SpoolmanSync"),
            "logs": logs,
            "entries": [],
            "fallback_raw": True,
        }
    except SupervisorConnectionError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"key": "error.spoolmansync_logs_unavailable", "params": {"message": str(exc)}},
        ) from exc


@router.get("/helper/location-settings", tags=["helper", "settings"])
async def helper_location_settings() -> dict[str, Any]:
    """Return local location display and mapping preferences."""
    return helper_settings_service.load().model_dump()


@router.post("/helper/location-settings", tags=["helper", "settings"])
async def save_helper_location_settings(
    preferences: HelperPreferences,
) -> dict[str, Any]:
    """Persist only Helper preferences; inventory stays in Spoolman."""
    saved = await helper_settings_service.save(preferences)
    return saved.model_dump()


def _public_spool_link(spool_id: int) -> str:
    preferences = helper_settings_service.load()
    base_url = preferences.qr_base_url.strip()
    if not base_url:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"key": "error.qr_base_url_missing", "params": {}},
        )
    parsed = urlsplit(base_url)
    query = dict(parse_qsl(parsed.query, keep_blank_values=True))
    query["spool"] = str(spool_id)
    return urlunsplit((parsed.scheme, parsed.netloc, parsed.path.rstrip("/"), urlencode(query), "spulen"))


def _direct_addon_netloc(parsed) -> str:
    """Keep the configured host but point local HA URLs at the app's direct port."""
    host = parsed.hostname or ""
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    return f"{host}:{settings.port}" if host else parsed.netloc


def _public_spool_short_link(spool_id: int) -> str:
    """Return a compact, stable QR URL that opens the requested spool directly."""
    preferences = helper_settings_service.load()
    base_url = preferences.qr_base_url.strip()
    if not base_url:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"key": "error.qr_base_url_missing", "params": {}},
        )
    parsed = urlsplit(base_url)
    saved_path = parsed.path.rstrip("/")
    local_paths = {
        f"/local_{settings.slug}",
        "/local_rptm_spoolman_helper",
        "/local_rptm_spoolman_helper_dev",
    }

    # The HA stable/local route is useful for opening the dashboard, but it makes
    # QR payloads unnecessarily long and has proven capable of dropping the
    # deep-link query when the app is opened. The app already exposes its
    # direct port, so local Helper URLs use a short branded path there instead.
    if saved_path in local_paths or saved_path.startswith("/api/hassio_ingress/"):
        return urlunsplit(("http", _direct_addon_netloc(parsed), f"/rptm_sm-helper/s/{spool_id}", "", ""))

    if saved_path.endswith("/rptm_sm-helper"):
        short_path = f"{saved_path}/s/{spool_id}"
    elif not saved_path:
        short_path = f"/rptm_sm-helper/s/{spool_id}"
    else:
        short_path = f"{saved_path}/rptm_sm-helper/s/{spool_id}"
    return urlunsplit((parsed.scheme, parsed.netloc, short_path, "", ""))


@router.get("/helper/spools/{spool_id}/share", tags=["helper", "sharing"])
async def helper_spool_share(spool_id: int) -> dict[str, Any]:
    """Return stable public Helper, QR and label endpoints for one spool."""
    if spool_id <= 0:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid spool id")
    return {
        "spool_id": spool_id,
        "url": _public_spool_link(spool_id),
        "short_url": _public_spool_short_link(spool_id),
        "qr_svg_url": f"helper/spools/{spool_id}/qr.svg",
        "label_svg_url": f"helper/spools/{spool_id}/label.svg",
    }


@router.get("/helper/label-settings", tags=["helper", "settings"])
async def helper_label_settings() -> dict[str, Any]:
    """Return the locally stored default label template."""
    return helper_settings_service.load().label_template.model_dump()


@router.post("/helper/label-settings", tags=["helper", "settings"])
async def save_helper_label_settings(template: LabelTemplatePreferences) -> dict[str, Any]:
    """Persist only label layout preferences; no inventory data is stored."""
    preferences = helper_settings_service.load()
    preferences.label_template = template
    saved = await helper_settings_service.save(preferences)
    return saved.label_template.model_dump()


def _label_template_from_request(request: Request) -> LabelTemplatePreferences:
    stored = helper_settings_service.load().label_template.model_dump()
    params = request.query_params
    float_fields = {"width_mm", "height_mm"}
    int_fields = {"qr_percent", "font_scale", "title_scale"}
    bool_fields = {
        "show_name", "show_spool_id", "show_vendor", "show_material", "show_weight",
        "show_location", "show_color",
    }
    for key in float_fields:
        if key in params:
            stored[key] = float(params[key])
    for key in int_fields:
        if key in params:
            stored[key] = int(params[key])
    for key in bool_fields:
        if key in params:
            stored[key] = str(params[key]).strip().lower() in {"1", "true", "yes", "on"}
    if "qr_position" in params:
        stored["qr_position"] = params["qr_position"]
    return LabelTemplatePreferences.model_validate(stored)


async def _normalized_spool_or_404(spool_id: int) -> dict[str, Any]:
    try:
        spools = await spoolman_client.get_spools()
    except (SpoolmanConnectionError, SpoolmanOperationError) as exc:
        _raise_spoolman_http_error(exc)
    spool = next((item for item in spools if int(item.get("id") or 0) == spool_id), None)
    if spool is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Spool not found")
    return spool


@router.get("/helper/spools/{spool_id}/qr.svg", tags=["helper", "sharing"])
async def helper_spool_qr_svg(spool_id: int) -> Response:
    """Render a local SVG QR code containing the stable Helper deep link."""
    if spool_id <= 0:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid spool id")
    svg = render_qr_svg(_public_spool_short_link(spool_id))
    return Response(content=svg, media_type="image/svg+xml", headers={"Cache-Control": "no-store"})


@router.get("/helper/spools/{spool_id}/label.svg", tags=["helper", "sharing"])
async def helper_spool_label_svg(spool_id: int, request: Request) -> Response:
    """Render one printable SVG label using the current editor settings."""
    if spool_id <= 0:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid spool id")
    spool = await _normalized_spool_or_404(spool_id)
    try:
        template = _label_template_from_request(request)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    rendered = render_label_svg(spool, _public_spool_short_link(spool_id), template)
    return Response(
        content=rendered.svg,
        media_type="image/svg+xml",
        headers={
            "Cache-Control": "no-store",
            "Content-Disposition": f'inline; filename="{rendered.filename}"',
        },
    )


@router.post("/spoolman/assignments/preview", tags=["spoolman", "preview"])
async def spoolman_assignment_preview(
    request: SpoolAssignmentPreviewRequest,
) -> dict[str, Any]:
    """Validate a SpoolmanSync-compatible active_tray assignment."""
    registry_error = ""
    try:
        catalog = await spoolman_client.get_raw_catalog()
        if request.destination_type == "location":
            preferences = helper_settings_service.load()
            mapped_target = await virtual_location_assignment_service.resolve_existing_spool_target(
                str(request.target_location or ""),
                catalog,
                preferences,
                spool_id=int(request.spool_id or 0),
                force=True,
            )
            if mapped_target is not None:
                if await _spoolmansync_location_sync_enabled():
                    _raise_spoolmansync_location_conflict()
                mapped_request = SpoolAssignmentPreviewRequest(
                    destination_type="sync",
                    printer_serial=mapped_target["printer_serial"],
                    printer_name=mapped_target["virtual_printer_name"],
                    assignment_type="ams",
                    ams_number=1,
                    slot_number=mapped_target["slot_number"],
                    spool_id=request.spool_id,
                )
                return spool_assignment_service.build_preview(
                    mapped_request,
                    catalog,
                    exact_active_tray=mapped_target["active_tray"],
                )
            return spool_assignment_service.build_preview(request, catalog)
        if await _spoolmansync_location_sync_enabled():
            _raise_spoolmansync_location_conflict()

        exact_active_tray = None
        try:
            exact_active_tray = await ha_tray_registry_service.resolve_active_tray(
                printer_serial=str(request.printer_serial or ""),
                assignment_type=request.assignment_type or "ams",
                ams_number=request.ams_number,
                slot_number=request.slot_number,
            )
        except HomeAssistantTrayRegistryError as exc:
            # A known exact SpoolmanSync assignment can still be used as a safe
            # fallback. The assignment service refuses guessed serial-only IDs.
            registry_error = str(exc)
        return spool_assignment_service.build_preview(
            request,
            catalog,
            exact_active_tray=exact_active_tray,
        )
    except SpoolAssignmentError as exc:
        if exc.key == "error.assignment_exact_tray_id_missing" and registry_error:
            exc.params["registry_error"] = registry_error
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=exc.as_detail(),
        ) from exc
    except VirtualLocationAssignmentError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=exc.as_detail(),
        ) from exc
    except (SpoolmanConnectionError, SpoolmanOperationError) as exc:
        _raise_spoolman_http_error(exc)


@router.post("/spoolman/assignments/execute", tags=["spoolman", "write"])
async def spoolman_assignment_execute(
    request: SpoolAssignmentExecuteRequest,
) -> dict[str, Any]:
    """Execute one validated active_tray assignment plan."""
    try:
        if await _spoolmansync_location_sync_enabled():
            _raise_spoolmansync_location_conflict()
        return await spool_assignment_service.execute(
            request.preview_id, request.confirmation
        )
    except SpoolAssignmentError as exc:
        raise HTTPException(
            status_code=(
                status.HTTP_409_CONFLICT
                if exc.key in {"error.preview_expired", "error.preview_already_used"}
                else status.HTTP_403_FORBIDDEN
                if exc.key in {"error.assignment_confirmation_missing"}
                else status.HTTP_422_UNPROCESSABLE_ENTITY
            ),
            detail=exc.as_detail(),
        ) from exc


@router.post("/spoolman/locations/create/preview", tags=["spoolman", "preview"])
async def spoolman_location_create_preview(
    request: LocationCreatePreviewRequest,
) -> dict[str, Any]:
    """Validate appending one native Spoolman storage location."""
    try:
        catalog = await spoolman_client.get_raw_catalog()
        return location_catalog_service.build_preview(request.name, catalog)
    except LocationCatalogError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=exc.as_detail(),
        ) from exc
    except (SpoolmanConnectionError, SpoolmanOperationError) as exc:
        _raise_spoolman_http_error(exc)


@router.post("/spoolman/locations/create/execute", tags=["spoolman", "write"])
async def spoolman_location_create_execute(
    request: LocationCreateExecuteRequest,
) -> dict[str, Any]:
    """Execute one validated native location creation plan."""
    try:
        return await location_catalog_service.execute(
            request.preview_id, request.confirmation
        )
    except LocationCatalogError as exc:
        raise HTTPException(
            status_code=(
                status.HTTP_409_CONFLICT
                if exc.key in {"error.preview_expired", "error.preview_already_used"}
                else status.HTTP_403_FORBIDDEN
                if exc.key in {"error.location_create_confirmation_missing"}
                else status.HTTP_422_UNPROCESSABLE_ENTITY
            ),
            detail=exc.as_detail(),
        ) from exc


@router.post("/spoolman/location-sync/preview", tags=["spoolman", "preview"])
async def spoolman_location_sync_preview() -> dict[str, Any]:
    """Prepare native parent-location updates without executing them."""
    try:
        if await _spoolmansync_location_sync_enabled():
            _raise_spoolmansync_location_conflict()
        catalog = await spoolman_client.get_raw_catalog()
        preferences = helper_settings_service.load()
        try:
            inventory = await spoolmansync_client.get_inventory(force=True)
            discovered = spoolmansync_client.printer_aliases(inventory)
            preferences.printer_aliases = {**discovered, **preferences.printer_aliases}
        except SpoolmanSyncConnectionError:
            pass
        return location_sync_service.build_preview(catalog, preferences)
    except (SpoolmanConnectionError, SpoolmanOperationError) as exc:
        _raise_spoolman_http_error(exc)


@router.post("/spoolman/location-sync/execute", tags=["spoolman", "write"])
async def spoolman_location_sync_execute(
    request: LocationSyncExecuteRequest,
) -> dict[str, Any]:
    """Execute only validated native parent-location updates."""
    try:
        if await _spoolmansync_location_sync_enabled():
            _raise_spoolmansync_location_conflict()
        return await location_sync_service.execute(
            request.preview_id,
            request.confirmation,
        )
    except LocationSyncError as exc:
        raise HTTPException(
            status_code=(
                status.HTTP_409_CONFLICT
                if exc.key in {"error.preview_expired", "error.preview_already_used"}
                else status.HTTP_403_FORBIDDEN
                if exc.key in {"error.location_confirmation_missing"}
                else status.HTTP_422_UNPROCESSABLE_ENTITY
            ),
            detail=exc.as_detail(),
        ) from exc


@router.get("/spoolman/status", tags=["spoolman"])
async def spoolman_status() -> dict[str, Any]:
    """Return connection state and dashboard counters."""
    try:
        return await spoolman_client.get_snapshot()
    except (SpoolmanConnectionError, SpoolmanOperationError) as exc:
        _raise_spoolman_http_error(exc)


@router.get("/spoolman/catalog", tags=["spoolman"])
async def spoolman_catalog() -> dict[str, Any]:
    """Return form and filter options from Spoolman."""
    try:
        return await spoolman_client.get_catalog()
    except (SpoolmanConnectionError, SpoolmanOperationError) as exc:
        _raise_spoolman_http_error(exc)


@router.get("/spoolman/spools", tags=["spoolman"])
async def spoolman_spools() -> dict[str, Any]:
    """Return normalized active and archived spools."""
    try:
        spools = await spoolman_client.get_spools()
        return {"spools": spools, "count": len(spools)}
    except (SpoolmanConnectionError, SpoolmanOperationError) as exc:
        _raise_spoolman_http_error(exc)


@router.get("/spoolman/locations", tags=["spoolman"])
async def spoolman_locations() -> dict[str, Any]:
    """Return the current Spoolman location list."""
    try:
        snapshot = await spoolman_client.get_snapshot()
        return {
            "locations": snapshot["locations"],
            "count": snapshot["location_count"],
            "checked_at": snapshot["checked_at"],
        }
    except (SpoolmanConnectionError, SpoolmanOperationError) as exc:
        _raise_spoolman_http_error(exc)


@router.post("/spoolman/capture/preview", tags=["spoolman", "preview"])
async def spoolman_capture_preview(
    request: CapturePreviewRequest,
) -> dict[str, Any]:
    """Validate a complete capture flow without writing to Spoolman."""
    try:
        catalog = await spoolman_client.get_raw_catalog()
        preferences = helper_settings_service.load()
        preview = build_capture_preview(
            request,
            catalog,
            # Required Helper metadata is an implementation detail in LIVE.
            # Prepare missing fields/choice values automatically instead of
            # exposing an extra review/enable step in the normal capture UI.
            auto_manage_extra_fields=True,
            create_missing_locations=True,
        )
        preview = await virtual_location_assignment_service.apply(
            preview, catalog, preferences, force=True
        )
        return capture_execution_service.register_preview(request, preview)
    except CapturePreviewError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=exc.as_detail(),
        ) from exc
    except (SpoolmanConnectionError, SpoolmanOperationError) as exc:
        _raise_spoolman_http_error(exc)


@router.post("/spoolman/capture/execute", tags=["spoolman", "write"])
async def spoolman_capture_execute(
    request: CaptureExecuteRequest,
) -> dict[str, Any]:
    """Execute one single-use server-validated capture plan."""
    try:
        return await capture_execution_service.execute(
            request.preview_id,
            request.confirmation,
        )
    except CaptureExecutionError as exc:
        raise HTTPException(
            status_code=(
                status.HTTP_409_CONFLICT
                if exc.key in {"error.preview_expired", "error.preview_already_used"}
                else status.HTTP_403_FORBIDDEN
                if exc.key in {"error.write_confirmation_missing"}
                else status.HTTP_502_BAD_GATEWAY
            ),
            detail=exc.as_detail(),
        ) from exc


@router.post("/spoolman/spool-maintenance/preview", tags=["spoolman", "preview"])
async def spoolman_spool_maintenance_preview(
    request: SpoolMaintenancePreviewRequest,
) -> dict[str, Any]:
    """Validate metadata updates for one existing spool."""
    try:
        catalog = await spoolman_client.get_raw_catalog()
        preview = build_spool_maintenance_preview(request, catalog)
        return spool_maintenance_service.register_preview(request, preview)
    except SpoolMaintenanceError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=exc.as_detail(),
        ) from exc
    except (SpoolmanConnectionError, SpoolmanOperationError) as exc:
        _raise_spoolman_http_error(exc)


@router.post("/spoolman/spool-maintenance/execute", tags=["spoolman", "write"])
async def spoolman_spool_maintenance_execute(
    request: SpoolMaintenanceExecuteRequest,
) -> dict[str, Any]:
    """Execute one validated metadata update plan."""
    try:
        return await spool_maintenance_service.execute(
            request.preview_id,
            request.confirmation,
        )
    except SpoolMaintenanceError as exc:
        raise HTTPException(
            status_code=(
                status.HTTP_409_CONFLICT
                if exc.key in {"error.preview_expired", "error.preview_already_used"}
                else status.HTTP_403_FORBIDDEN
                if exc.key in {"error.maintenance_confirmation_missing"}
                else status.HTTP_502_BAD_GATEWAY
            ),
            detail=exc.as_detail(),
        ) from exc


@router.post("/spoolman/spool-lifecycle/preview", tags=["spoolman", "preview"])
async def spoolman_spool_lifecycle_preview(request: SpoolLifecyclePreviewRequest) -> dict[str, Any]:
    """Preview archive, restore or destructive deletion for one spool."""
    try:
        catalog = await spoolman_client.get_raw_catalog()
        preview = build_spool_lifecycle_preview(request, catalog)
        return spool_lifecycle_service.register_preview(request, preview)
    except SpoolLifecycleError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=exc.as_detail()) from exc
    except (SpoolmanConnectionError, SpoolmanOperationError) as exc:
        _raise_spoolman_http_error(exc)


@router.post("/spoolman/spool-lifecycle/execute", tags=["spoolman", "write"])
async def spoolman_spool_lifecycle_execute(request: SpoolLifecycleExecuteRequest) -> dict[str, Any]:
    """Execute one reviewed lifecycle action."""
    try:
        return await spool_lifecycle_service.execute(request.preview_id, request.confirmation)
    except SpoolLifecycleError as exc:
        raise HTTPException(
            status_code=(
                status.HTTP_409_CONFLICT
                if exc.key in {"error.preview_expired", "error.preview_already_used"}
                else status.HTTP_403_FORBIDDEN
                if exc.key in {"error.lifecycle_confirmation_missing"}
                else status.HTTP_502_BAD_GATEWAY
            ),
            detail=exc.as_detail(),
        ) from exc


@router.post("/spoolman/spool-filament/preview", tags=["spoolman", "preview"])
async def spoolman_spool_filament_preview(request: SpoolFilamentChangePreviewRequest) -> dict[str, Any]:
    """Preview reassigning a spool to an existing or new color variant."""
    try:
        catalog = await spoolman_client.get_raw_catalog()
        preview = build_spool_filament_change_preview(request, catalog)
        return spool_filament_change_service.register_preview(request, preview)
    except SpoolFilamentChangeError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=exc.as_detail()) from exc
    except (SpoolmanConnectionError, SpoolmanOperationError) as exc:
        _raise_spoolman_http_error(exc)


@router.post("/spoolman/spool-filament/execute", tags=["spoolman", "write"])
async def spoolman_spool_filament_execute(request: SpoolFilamentChangeExecuteRequest) -> dict[str, Any]:
    """Execute one reviewed filament/color reassignment."""
    try:
        return await spool_filament_change_service.execute(request.preview_id, request.confirmation)
    except SpoolFilamentChangeError as exc:
        raise HTTPException(
            status_code=(
                status.HTTP_409_CONFLICT
                if exc.key in {"error.preview_expired", "error.preview_already_used"}
                else status.HTTP_403_FORBIDDEN
                if exc.key in {"error.filament_change_confirmation_missing"}
                else status.HTTP_502_BAD_GATEWAY
            ),
            detail=exc.as_detail(),
        ) from exc


@router.post("/spoolman/sync", tags=["spoolman"])
async def spoolman_sync() -> dict[str, Any]:
    """Manually reload the dashboard snapshot."""
    try:
        return await spoolman_client.get_snapshot()
    except (SpoolmanConnectionError, SpoolmanOperationError) as exc:
        _raise_spoolman_http_error(exc)
