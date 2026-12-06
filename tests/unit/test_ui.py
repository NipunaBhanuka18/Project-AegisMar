"""Tests for the W7-01 zero-build-step map dashboard served by the read-only API.

The dashboard is static (vanilla HTML/CSS/JS with vendored Leaflet), so these tests check asset
serving, security headers, read-only behavior and that ``/health`` and ``/api/v1/*`` are unchanged
when the UI is enabled. Browser rendering is not exercised here.
"""

from __future__ import annotations

import hashlib
import json
import math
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
from aegismar.api import ApiSettings, create_app
from aegismar.cli import build_parser, main
from aegismar.storage import AegisMarDuckDB
from aegismar.storage.duckdb_engine import ANOMALY_MOTION_STATES

REPO_ROOT = Path(__file__).resolve().parents[2]
UI_DIR = api_main.UI_DIR
LEAFLET_DIR = UI_DIR / "vendor" / "leaflet"
# SHA-256 of the vendored Leaflet 1.9.4 files (npm tarball sha512 verified against the registry).
LEAFLET_SHA256 = {
    "leaflet.js": "db49d009c841f5ca34a888c96511ae936fd9f5533e90d8b2c4d57596f4e5641a",
    "leaflet.css": "a7837102824184820dfa198d1ebcd109ff6d0ff9a2672a074b9a1b4d147d04c6",
}


def ui_text(name: str) -> str:
    return (UI_DIR / name).read_text(encoding="utf-8")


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
        "/ui/theme.js",
        "/ui/favicon.svg",
        "/ui/vendor/leaflet/leaflet.css",
        "/ui/styles.css",
        "/ui/vendor/leaflet/leaflet.js",
        "/ui/app.js",
    }
    expected_types = {".js": "javascript", ".css": "text/css", ".svg": "image/svg+xml"}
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
    for name in ("app.js", "theme.js"):
        text = ui_text(name)
        assert not re.search(r"\.(innerHTML|outerHTML)\b|insertAdjacentHTML|document\.write", text)
        assert not re.search(r"\beval\(|new Function\(", text)
    assert "fetch(" not in ui_text("theme.js")  # the theme bootstrap makes no requests


# ------------------------------------------------------------------------------------ theme
def test_theme_toggle_markup_is_accessible() -> None:
    html = ui_text("index.html")
    button = re.search(r'<button[^>]*id="theme-toggle"[^>]*>', html)
    assert button is not None
    tag = button.group(0)
    assert 'type="button"' in tag
    assert 'aria-pressed="false"' in tag
    assert 'aria-label="Switch to dark mode"' in tag
    assert 'id="theme-label"' in html
    assert '<meta name="color-scheme" content="light dark">' in html


def test_theme_is_applied_before_first_paint_without_inline_script() -> None:
    html = ui_text("index.html")
    head = html.split("</head>")[0]
    # CSP forbids inline scripts, so the bootstrap is a same-origin file loaded in <head>,
    # before the stylesheets, without defer/async (no light/dark flash).
    assert '<script src="/ui/theme.js"></script>' in head
    assert head.index("/ui/theme.js") < head.index("/ui/styles.css")
    assert not re.search(r"<script(?![^>]*\bsrc=)[^>]*>", html)  # no inline <script> blocks
    assert not re.search(r"\son[a-z]+=", html)  # no inline event handlers
    assert "style=" not in html  # no inline style attributes


def test_theme_storage_is_validated_and_follows_system_preference() -> None:
    boot = ui_text("theme.js")
    source = ui_text("app.js")
    for text in (boot, source):
        assert '"aegismar-theme"' in text
        assert "(prefers-color-scheme: dark)" in text
        assert "try {" in text  # storage may be unavailable (private mode, blocked cookies)
    # Only "light"/"dark" are accepted from storage; anything else falls back to the system.
    assert 'theme !== "light" && theme !== "dark"' in boot
    assert 'const THEMES = ["light", "dark"];' in source
    assert "THEMES.indexOf(value) >= 0 ? value : null" in source
    assert "window.localStorage.setItem(THEME_KEY, theme)" in source
    assert "if (!storedTheme()) applyTheme(" in source  # live system changes until user picks
    assert 'button.setAttribute("aria-pressed", String(theme === "dark"))' in source


def test_both_themes_define_the_palette_and_honor_reduced_motion() -> None:
    css = ui_text("styles.css")
    light = css.split(':root[data-theme="light"]')[1].split("}")[0]
    dark = css.split(':root[data-theme="dark"]')[1].split("}")[0]
    for block in (light, dark):
        for var in ("--bg", "--panel", "--text", "--muted", "--border", "--contour", "--current"):
            assert f"{var}:" in block, var
    assert "color-scheme: light" in light and "color-scheme: dark" in dark
    reduced = css.split("@media (prefers-reduced-motion: reduce)")[1].split("\n}")[0]
    assert "animation: none" in reduced
    assert "transition: none" in reduced


def test_maritime_background_stays_outside_the_map() -> None:
    css = ui_text("styles.css")
    deco = css.split("body::before,\nbody::after {")[1].split("}")[0]
    assert "z-index: -1" in deco
    assert "pointer-events: none" in deco
    assert "position: fixed" in deco
    assert "isolation: isolate" in css  # decorative layers stay behind every UI element
    # The map cell is opaque and stacked above the decoration; nothing styles Leaflet panes.
    map_rule = css.split("\n.map {")[1].split("}")[0]
    assert "background:" in map_rule and "z-index: 0" in map_rule
    assert ".leaflet-" not in css
    # Background art is a same-origin SVG (allowed by img-src 'self'), used as a mask.
    assert 'url("/ui/bg-currents.svg")' in css
    assert not re.search(r"url\((?![\"']?/ui/)", css)  # no remote or data: URLs in the CSS


def test_background_asset_is_static_svg(client: TestClient) -> None:
    response = client.get("/ui/bg-currents.svg")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("image/svg+xml")
    svg = response.text
    assert svg.lstrip().startswith("<svg")
    assert not re.search(r"<script|\son[a-z]+=|href=", svg)  # inert artwork only


def test_csp_still_blocks_inline_scripts(client: TestClient) -> None:
    csp = client.get("/").headers["content-security-policy"]
    directives = dict(d.strip().split(" ", 1) for d in csp.split(";") if d.strip())
    assert directives["script-src"] == "'self'"
    assert directives["default-src"] == "'self'"
    assert directives["connect-src"] == "'self'"
    assert directives["img-src"] == "'self' data: https://tile.openstreetmap.org"
    assert directives["object-src"] == "'none'"
    assert directives["frame-ancestors"] == "'none'"


def test_dashboard_carries_required_caveats() -> None:
    html = (UI_DIR / "index.html").read_text(encoding="utf-8")
    for text in ("flag_only_not_additive", "CANDIDATE_INFORMAL_WAITING_ZONE", "vessel_anomaly_v1"):
        assert text in html
    source = (UI_DIR / "app.js").read_text(encoding="utf-8")
    assert "anomaly_layer_available" in source  # empty-export caveat is driven by the API


def test_favicon_is_served_instead_of_404(client: TestClient) -> None:
    for path in ("/favicon.ico", "/ui/favicon.svg"):
        response = client.get(path)
        assert response.status_code == 200, path
        assert response.headers["content-type"].startswith("image/svg+xml"), path
        assert response.text.lstrip().startswith("<svg")


# ------------------------------------------------------------------------------------ basemap
def test_basemap_sends_origin_referrer_only_for_tiles(client: TestClient) -> None:
    # tile.openstreetmap.org answers "403 Access blocked" without a Referer. The page keeps
    # sending none; only the tile layer opts in to the origin (never path or query).
    headers = client.get("/").headers
    assert headers["referrer-policy"] == "no-referrer"
    csp = headers["content-security-policy"]
    assert "img-src 'self' data: https://tile.openstreetmap.org;" in csp
    source = ui_text("app.js")
    assert 'const TILE_REFERRER_POLICY = "strict-origin-when-cross-origin";' in source
    assert "referrerPolicy: TILE_REFERRER_POLICY" in source
    assert '"https://tile.openstreetmap.org/{z}/{x}/{y}.png"' in source


def test_basemap_is_optional_with_offline_choice_and_failure_fallback() -> None:
    html = ui_text("index.html")
    assert 'id="basemap-select"' in html
    assert '<option value="osm" selected>' in html
    assert '<option value="none">' in html
    assert 'id="toggle-basemap"' not in html  # replaced by the select
    source = ui_text("app.js")
    # Blocked (403) or offline tiles switch the map to the plain background, with a reason shown.
    assert 'basemap.on("tileerror"' in source
    assert 'setBasemap("none")' in source
    assert "TILE_FAILURE_LIMIT" in source
    assert ".map.no-basemap" in ui_text("styles.css")


def test_data_layers_render_independently_of_the_basemap() -> None:
    source = ui_text("app.js")
    # Own pane above the tile pane and a dedicated canvas renderer for every data layer.
    assert 'map.createPane(DATA_PANE).style.zIndex = "450"' in source
    assert "L.canvas({ pane: DATA_PANE" in source
    assert source.count("renderer: dataRenderer") >= 2  # vector features and point markers
    assert "pane: DATA_PANE," in source
    # Fixed zoom limits (no dependence on a tile layer), resize sync and a "zoom to data" control.
    assert "minZoom: 3, maxZoom: 18" in source
    assert "map.invalidateSize()" in source
    assert 'id="fit-data"' in ui_text("index.html")


# ------------------------------------------------------------------------------------ anomalies
def test_anomaly_copy_reflects_agreed_contract() -> None:
    html = ui_text("index.html")
    source = ui_text("app.js")
    for text in (html, source):
        assert "awaits ADR-010" not in text
        assert "rovisional" not in text  # "Provisional"/"provisional" copy is gone
        assert "ECDF" in text
        assert "ADR-010" in text
    assert "not probabilities" in html
    assert '"probability of an anomaly."' in source
    assert "stationary" in html and "92%" in html
    assert "development day" in html and "synthetic perturbations" in html


def test_motion_state_filter_matches_contract_values() -> None:
    html = ui_text("index.html")
    select = html.split('id="motion-state"')[1].split("</select>")[0]
    options = set(re.findall(r'<option value="([a-z]+)"', select))
    assert options == {"all", *ANOMALY_MOTION_STATES}
    source = ui_text("app.js")
    states = re.search(r"const MOTION_STATES = \[([^\]]*)\]", source)
    assert states is not None
    assert set(re.findall(r'"([a-z]+)"', states.group(1))) == set(ANOMALY_MOTION_STATES)
    for state in ANOMALY_MOTION_STATES:
        assert f"swatch-{state}" in html
        assert f".swatch-{state}" in ui_text("styles.css")
    assert '$("motion-state").addEventListener("change", renderAnomalies)' in source


# ------------------------------------------------------------------------------------ read-only
@pytest.mark.parametrize("path", ["/", "/favicon.ico", "/ui/app.js", "/ui/index.html"])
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
        assert c.get("/favicon.ico").status_code == 404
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


# ------------------------------------------------------------------------------------ artifacts
# Local, git-ignored outputs (never in CI). Read-only: the store loads them into memory.
REAL_CLUSTERS = REPO_ROOT / "experiments/outputs/w2_01_lalb_balltree/cluster_assignments.parquet"
REAL_ANCHORAGES = REPO_ROOT / "experiments/outputs/w4_02_anchorages"
# Generous LA/LB San Pedro Bay window (lon, lat) for the 2025-01-01 artifacts.
LALB_BOUNDS = (-118.6, 33.3, -117.8, 34.0)


def _positions(coordinates: Any) -> Iterator[list[float]]:
    if coordinates and isinstance(coordinates[0], (int, float)):
        yield coordinates
        return
    for item in coordinates:
        yield from _positions(item)


@pytest.mark.skipif(
    not (REAL_CLUSTERS.is_file() and REAL_ANCHORAGES.is_dir()),
    reason="local W2-01 / W4-02 artifacts not available",
)
def test_real_artifacts_serve_map_ready_geojson() -> None:
    before = {p: p.stat().st_mtime_ns for p in (REAL_CLUSTERS, *REAL_ANCHORAGES.iterdir())}
    settings = ApiSettings(anchorages_dir=REAL_ANCHORAGES, cluster_assignments=REAL_CLUSTERS)
    paths = (
        "/api/v1/clusters?geometry=hull",
        "/api/v1/clusters?geometry=centroid",
        "/api/v1/anchorages?include_informal=true",
    )
    with TestClient(create_app(settings=settings)) as c:
        docs = {path: c.get(path) for path in paths}
    min_lon, min_lat, max_lon, max_lat = LALB_BOUNDS
    for path, response in docs.items():
        assert response.status_code == 200, path
        doc = response.json()
        json.dumps(doc, allow_nan=False)  # strict JSON: no NaN/Infinity reaches the browser
        assert doc["features"], path
        for feature in doc["features"]:
            positions = list(_positions(feature["geometry"]["coordinates"]))
            assert positions, path
            for lon, lat in (p[:2] for p in positions):
                assert math.isfinite(lon) and math.isfinite(lat), path
                # [lon, lat] order inside the bay (a swapped pair would fail here).
                assert min_lon <= lon <= max_lon and min_lat <= lat <= max_lat, (path, lon, lat)
    layers = {f["properties"]["layer"] for f in docs[paths[2]].json()["features"]}
    assert layers == {"designated_anchorage", "candidate_informal_zone"}
    assert {p: p.stat().st_mtime_ns for p in before} == before  # sources untouched
