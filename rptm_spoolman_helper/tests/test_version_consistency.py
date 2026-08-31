from __future__ import annotations

import asyncio
import re
from pathlib import Path

import httpx

from app.core.config import settings
from app.core.version import CONFIG_PATH, VERSION, read_version


ROOT = Path(__file__).resolve().parents[1]
REPOSITORY_ROOT = ROOT.parent


def test_config_yaml_is_the_authoritative_runtime_version() -> None:
    assert CONFIG_PATH == ROOT / "config.yaml"
    assert read_version() == VERSION == settings.version
    assert re.fullmatch(r"\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?", VERSION)


def test_runtime_assets_use_the_authoritative_template_version() -> None:
    template = (ROOT / "app/templates/index.html").read_text(encoding="utf-8")
    capture = (ROOT / "app/static/js/capture.js").read_text(encoding="utf-8")
    config = (ROOT / "app/core/config.py").read_text(encoding="utf-8")

    assert 'from app.core.version import VERSION' in config
    assert 'version: str = VERSION' in config
    assert "?v={{ version }}" in template
    assert not re.search(r"[?&]v=\d+\.\d+\.\d+", template)
    assert 'url.searchParams.set("v", scriptVersion)' in capture


def test_rendered_assets_receive_the_authoritative_version() -> None:
    from app.main import app

    async def request() -> httpx.Response:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.get("/")

    response = asyncio.run(request())

    assert response.status_code == 200
    assert response.text.count(f"?v={VERSION}") >= 10
    assert "?v={{ version }}" not in response.text


def test_build_files_do_not_embed_a_release_version() -> None:
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    run_script = (ROOT / "run.sh").read_text(encoding="utf-8")
    workflow = (REPOSITORY_ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")

    assert "ARG BUILD_VERSION\n" in dockerfile
    assert "ARG BUILD_VERSION=" not in dockerfile
    assert "from app.core.version import VERSION" in run_script
    assert "steps.version.outputs.value" in workflow
    assert not re.search(r"BUILD_VERSION=\d+\.\d+\.\d+", workflow)


def test_current_documentation_release_matches_config() -> None:
    repository_readme = (REPOSITORY_ROOT / "README.md").read_text(encoding="utf-8")
    app_readme = (ROOT / "README.md").read_text(encoding="utf-8")
    docs = (ROOT / "DOCS.md").read_text(encoding="utf-8")

    assert re.search(rf"^\*\*Stable version:\s*`{re.escape(VERSION)}`\*\*$", repository_readme, re.MULTILINE)
    assert re.search(rf"^Version:\s*\*\*{re.escape(VERSION)}\*\*$", app_readme, re.MULTILINE)
    assert docs.startswith(f"# RPTM Spoolman Helper {VERSION}\n")

    for changelog in (REPOSITORY_ROOT / "CHANGELOG.md", ROOT / "CHANGELOG.md"):
        match = re.search(r"^##\s+([^\s]+)\s+-", changelog.read_text(encoding="utf-8"), re.MULTILINE)
        assert match and match.group(1) == VERSION
