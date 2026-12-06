"""Tests for the W7-01 zero-build-step map dashboard served by the read-only API.

The dashboard is static (vanilla HTML/CSS/JS with vendored Leaflet), so these tests check asset
serving, security headers, read-only behavior and that ``/health`` and ``/api/v1/*`` are unchanged
when the UI is enabled. Browser rendering is not exercised here.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterator
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from test_api import API_PATHS, load_all, two_incidents

import aegismar.api
import aegismar.api.main as api_main
from aegismar.api import create_app
from aegismar.cli import build_parser, main
from aegismar.storage import AegisMarDuckDB

UI_DIR = api_main.UI_DIR
LEAFLET_DIR = UI_DIR / "vendor" / "leaflet"
# SHA-256 of the vendored Leaflet 1.9.4 files (npm tarball sha512 verified against the registry).
LEAFLET_SHA256 = {
    "leaflet.js": "db49d009c841f5ca34a888c96511ae936fd9f5533e90d8b2c4d57596f4e5641a",
    "leaflet.css": "a7837102824184820dfa198d1ebcd109ff6d0ff9a2672a074b9a1b4d147d04c6",
}


class _AssetRefs(HTMLParser):
    """Collects ``<script src>`` and ``<link href>`` references from index.html."""

    def __init__(self) -> None:
        super().__init__()
        self.refs: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        ref = {"script": values.get("src"), "link": values.get("href")}.get(tag)
        if ref:
            self.refs.append(ref)


def index_refs() -> list[str]:
    parser = _AssetRefs()
    parser.feed((UI_DIR / "index.html").read_text(encoding="utf-8"))
    return parser.refs


@pytest.fixture
def store() -> Iterator[AegisMarDuckDB]:
    with AegisMarDuckDB() as engine:
        yield load_all(engine, two_incidents())


@pytest.fixture
def client(store: AegisMarDuckDB) -> Iterator[TestClient]:
    with TestClient(create_app(store=store)) as test_client:
        yield test_client


# ------------------------------------------------------------------------------------ serving
def test_root_serves_dashboard_with_security_headers(client: TestClient) -> None:
    response = client.get("/")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    csp = response.headers["content-security-policy"]
    assert "script-src 'self'" in csp
    assert "connect-src 'self'" in csp
    assert response.headers["x-content-type-options"] == "nosniff"
    assert "/ui/app.js" in response.text
    assert "/ui/vendor/leaflet/leaflet.js" in response.text


def test_every_referenced_asset_is_served_locally(client: TestClient) -> None:
    refs = index_refs()
    assert set(refs) == {
        "/ui/vendor/leaflet/leaflet.css",
        "/ui/styles.css",
        "/ui/vendor/leaflet/leaflet.js",
        "/ui/app.js",
    }
    expected_types = {".js": "javascript", ".css": "text/css"}
    for ref in refs:
        response = client.get(ref)
        assert response.status_code == 200, ref
        assert expected_types[Path(ref).suffix] in response.headers["content-type"], ref


def test_dashboard_has_no_external_script_or_style(client: TestClient) -> None:
    # Offline/local serving: no CDN dependencies (only the optional basemap tiles are remote).
    assert all(ref.startswith("/ui/") for ref in index_refs())
    html = client.get("/").text
    assert "https://" not in html and "http://" not in html


def test_leaflet_images_and_license_are_vendored(client: TestClient) -> None:
    for name in ("layers.png", "layers-2x.png", "marker-icon.png", "marker-shadow.png"):
        response = client.get(f"/ui/vendor/leaflet/images/{name}")
        assert response.status_code == 200
        assert response.headers["content-type"] == "image/png"
    assert "BSD 2-Clause" in (LEAFLET_DIR / "LICENSE").read_text(encoding="utf-8")


@pytest.mark.parametrize(("name", "digest"), sorted(LEAFLET_SHA256.items()))
def test_vendored_leaflet_is_pinned(name: str, digest: str) -> None:
    assert hashlib.sha256((LEAFLET_DIR / name).read_bytes()).hexdigest() == digest
    assert "1.9.4" in (LEAFLET_DIR / "leaflet.js").read_text(encoding="utf-8")[:200]


def test_app_js_reads_the_get_api_only() -> None:
    source = (UI_DIR / "app.js").read_text(encoding="utf-8")
    for path in ("/health", *API_PATHS):
        assert f'"{path}"' in source
    assert 'method: "GET"' in source
    assert not re.search(r"\b(POST|PUT|PATCH|DELETE)\b", source)
    # Feature properties come from data files: render with textContent, never as HTML.
    assert not re.search(r"\.(innerHTML|outerHTML)\b|insertAdjacentHTML|document\.write", source)


def test_dashboard_carries_required_caveats() -> None:
    html = (UI_DIR / "index.html").read_text(encoding="utf-8")
    for text in ("flag_only_not_additive", "CANDIDATE_INFORMAL_WAITING_ZONE", "vessel_anomaly_v1"):
        assert text in html
    source = (UI_DIR / "app.js").read_text(encoding="utf-8")
    assert "anomaly_layer_available" in source  # empty-export caveat is driven by the API


# ------------------------------------------------------------------------------------ read-only
@pytest.mark.parametrize("path", ["/", "/ui/app.js", "/ui/index.html"])
@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
def test_ui_routes_reject_write_methods(client: TestClient, method: str, path: str) -> None:
    assert client.request(method, path).status_code == 405


@pytest.mark.parametrize(
    "path",
    [
        "/ui/missing.js",
        "/ui/../api/main.py",
        "/ui/%2e%2e/api/main.py",
        "/ui/..%2fapi%2fmain.py",
        "/ui/vendor/../../api/main.py",
    ],
)
def test_ui_does_not_serve_outside_its_directory(client: TestClient, path: str) -> None:
    response = client.get(path)
    assert response.status_code == 404
    assert "def create_app" not in response.text


def test_ui_assets_unchanged_by_serving(client: TestClient) -> None:
    before = {p: p.read_bytes() for p in UI_DIR.rglob("*") if p.is_file()}
    for ref in index_refs():
        client.get(ref)
    client.get("/")
    assert {p: p.read_bytes() for p in UI_DIR.rglob("*") if p.is_file()} == before


# ------------------------------------------------------------------------------------ compatibility
def _payloads(app: FastAPI) -> dict[str, Any]:
    with TestClient(app) as c:
        return {path: c.get(path).json() for path in ("/health", *API_PATHS)}


def test_api_payloads_identical_with_and_without_ui(store: AegisMarDuckDB) -> None:
    with_ui = _payloads(create_app(store=store))
    without_ui = _payloads(create_app(store=store, ui=False))
    assert with_ui == without_ui
    for path in API_PATHS:
        assert with_ui[path]["type"] == "FeatureCollection"
    assert with_ui["/health"]["read_only"] is True


def test_ui_disabled_removes_dashboard_routes(store: AegisMarDuckDB) -> None:
    with TestClient(create_app(store=store, ui=False)) as c:
        assert c.get("/").status_code == 404
        assert c.get("/ui/app.js").status_code == 404
        assert c.get("/health").status_code == 200


def test_ui_routes_are_get_only_and_hidden_from_openapi(client: TestClient) -> None:
    methods = {
        m for route in create_app().routes for m in getattr(route, "methods", set()) if m != "HEAD"
    }
    assert methods == {"GET"}
    assert "/" not in client.get("/openapi.json").json()["paths"]


def test_missing_ui_assets_fail_fast(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(api_main, "UI_DIR", tmp_path)
    with pytest.raises(FileNotFoundError, match="dashboard assets not found"):
        create_app()


# ------------------------------------------------------------------------------------ serve / CLI
def test_serve_forwards_ui_flag() -> None:
    apps: list[Any] = []
    aegismar.api.serve(ui=False, runner=lambda app, **_: apps.append(app))
    aegismar.api.serve(runner=lambda app, **_: apps.append(app))
    paths = [{getattr(r, "path", None) for r in app.routes} for app in apps]
    assert "/" not in paths[0] and "/ui" not in paths[0]
    assert {"/", "/ui"} <= paths[1]


@pytest.mark.parametrize(("argv", "expected"), [([], True), (["--no-ui"], False)])
def test_cli_serve_ui_flag(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    argv: list[str],
    expected: bool,
) -> None:
    captured: dict[str, Any] = {}
    monkeypatch.setattr(aegismar.api, "serve", lambda **kw: captured.update(kw))
    assert build_parser().parse_args(["serve", *argv]).no_ui is not expected
    assert main(["serve", *argv]) == 0
    assert captured["ui"] is expected
    out = capsys.readouterr().out
    assert ("http://127.0.0.1:8000/" in out.split("Map dashboard:")[1]) is expected
