"""Read-only, stateless FastAPI service over the W5-01 DuckDB analytical store (W6-01).

The service exposes ``GET`` endpoints only. Every response is computed from an
:class:`~aegismar.storage.AegisMarDuckDB` that is either

* injected by the caller (``create_app(store=...)``; the caller keeps ownership and closes it), or
* built at startup from :class:`ApiSettings` (factory argument or ``AEGISMAR_API_*`` environment
  variables). A ``database`` path is opened with DuckDB ``read_only=True``; otherwise an in-memory
  store is filled from the precomputed artifacts. Source files are only read, never written, and
  the store is closed on shutdown.

Each artifact layer loads independently. A layer that fails to load (missing file, contract
violation) is reported by ``/health`` and its endpoint answers ``503`` instead of serving stale or
partial data. An absent anomaly export is not an error: ``/api/v1/anomalies`` then serves a valid
empty ``vessel_anomaly_v1`` collection.

One DuckDB connection is not safe for concurrent use, so store access is serialized with a lock
(FastAPI runs the ``def`` endpoints in a thread pool).

With ``ui=True`` (the default) the W7-01 map dashboard is served too: ``GET /`` returns
``aegismar/ui/index.html`` and ``/ui/*`` serves its static assets (vanilla JS, vendored Leaflet;
no build step). The dashboard reads the same GET endpoints and adds no new data routes.
"""

from __future__ import annotations

import os
import threading
from collections.abc import AsyncIterator, Callable, Iterator, Mapping
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated, Any, Final, Literal, TypeVar

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from aegismar import __version__
from aegismar.storage import (
    ANOMALY_SCHEMA_VERSION,
    METRICS_ROLE_FLAG_ONLY,
    METRICS_ROLE_PRIMARY,
    AegisMarDuckDB,
)
from aegismar.storage.duckdb_engine import (
    CANDIDATE_INFORMAL_ZONES,
    CLUSTER_ASSIGNMENTS,
    CLUSTERS,
    DESIGNATED_ANCHORAGES,
    ENGINE_VERSION,
    STAY_POINTS,
    VESSEL_ANOMALIES,
)

API_VERSION: Final[str] = "v1"
SERVICE_NAME: Final[str] = "aegismar-api"
DEFAULT_HOST: Final[str] = "127.0.0.1"
DEFAULT_PORT: Final[int] = 8000

ENV_DATABASE: Final[str] = "AEGISMAR_API_DATABASE"
ENV_ANCHORAGES_DIR: Final[str] = "AEGISMAR_API_ANCHORAGES_DIR"
ENV_CLUSTER_ASSIGNMENTS: Final[str] = "AEGISMAR_API_CLUSTER_ASSIGNMENTS"
ENV_ANOMALIES: Final[str] = "AEGISMAR_API_ANOMALIES"

GEOJSON_MEDIA_TYPE: Final[str] = "application/geo+json"
FEATURE_LAYER_DESIGNATED: Final[str] = "designated_anchorage"
FEATURE_LAYER_INFORMAL: Final[str] = "candidate_informal_zone"

UI_DIR: Final[Path] = Path(__file__).resolve().parent.parent / "ui"
UI_MOUNT: Final[str] = "/ui"
UI_FAVICON: Final[str] = "favicon.svg"
# The dashboard loads only same-origin scripts, styles and data. Images may also come from the
# optional OpenStreetMap basemap; the analytical layers render without it (offline use).
# The page sends no Referer; only the basemap tiles opt in to sending the origin, because the
# OpenStreetMap tile usage policy blocks tile requests without one (HTTP 403).
UI_CONTENT_SECURITY_POLICY: Final[str] = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: https://tile.openstreetmap.org; connect-src 'self'; "
    "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'"
)

_MMSI_PATTERN: Final[str] = r"^\d{9}$"
_ZONE_GROUP_PATTERN: Final[str] = r"^[A-Za-z0-9_-]{1,64}$"

_T = TypeVar("_T")


# ------------------------------------------------------------------------------------ settings
def _env_path(name: str) -> Path | None:
    value = os.environ.get(name, "").strip()
    return Path(value) if value else None


@dataclass(frozen=True)
class ApiSettings:
    """Where the service reads its layers from (all optional; nothing is ever written).

    ``database``: an existing DuckDB file built with :class:`AegisMarDuckDB`, opened read-only.
    When it is set the artifact paths below are ignored. Otherwise an in-memory store is loaded
    from ``anchorages_dir`` (the three W4-02 GeoJSON artifacts), ``cluster_assignments`` (W2/W3
    assignment Parquet) and ``anomalies`` (an optional ``vessel_anomaly_v1`` export).
    """

    database: Path | None = None
    anchorages_dir: Path | None = None
    cluster_assignments: Path | None = None
    anomalies: Path | None = None

    @classmethod
    def from_env(cls) -> ApiSettings:
        """Settings from the ``AEGISMAR_API_*`` environment variables (unset/empty = ``None``)."""
        return cls(
            database=_env_path(ENV_DATABASE),
            anchorages_dir=_env_path(ENV_ANCHORAGES_DIR),
            cluster_assignments=_env_path(ENV_CLUSTER_ASSIGNMENTS),
            anomalies=_env_path(ENV_ANOMALIES),
        )


@dataclass
class StoreState:
    """The store the endpoints query, plus per-layer load failures recorded at startup."""

    store: AegisMarDuckDB
    owned: bool
    load_errors: dict[str, str] = field(default_factory=dict)
    lock: threading.Lock = field(default_factory=threading.Lock)


def _attempt(errors: dict[str, str], layer: str, action: Callable[[], object]) -> None:
    try:
        action()
    except Exception as exc:  # noqa: BLE001 - recorded and surfaced as 503 / degraded health
        errors[layer] = f"{type(exc).__name__}: {exc}"


def build_store(settings: ApiSettings) -> StoreState:
    """Open or build the analytical store described by ``settings`` (read-only on all sources)."""
    if settings.database is not None:
        if not settings.database.is_file():
            raise FileNotFoundError(f"DuckDB database not found: {settings.database}")
        return StoreState(AegisMarDuckDB(settings.database, read_only=True), owned=True)

    store = AegisMarDuckDB()
    errors: dict[str, str] = {}
    if settings.anchorages_dir is not None:
        anchorages_dir = settings.anchorages_dir
        _attempt(errors, "anchorages", lambda: store.load_anchorage_outputs(anchorages_dir))
    if settings.cluster_assignments is not None:
        assignments = settings.cluster_assignments
        _attempt(
            errors, CLUSTER_ASSIGNMENTS, lambda: store.register_cluster_assignments(assignments)
        )
    # ``None`` or a missing file registers the empty fixed-schema table (export not produced yet);
    # an existing file that violates ``vessel_anomaly_v1`` is recorded and served as 503.
    anomalies = settings.anomalies
    _attempt(errors, VESSEL_ANOMALIES, lambda: store.load_vessel_anomalies(anomalies))
    return StoreState(store, owned=True, load_errors=errors)


# ------------------------------------------------------------------------------------ helpers
def _state(request: Request) -> StoreState:
    state: StoreState | None = getattr(request.app.state, "aegismar", None)
    if state is None or state.store.closed:
        raise HTTPException(status_code=503, detail="analytical store is not available")
    return state


@contextmanager
def _locked(state: StoreState) -> Iterator[AegisMarDuckDB]:
    with state.lock:
        if state.store.closed:
            raise HTTPException(status_code=503, detail="analytical store is closed")
        yield state.store


def _require_layers(state: StoreState, store: AegisMarDuckDB, *relations: str) -> None:
    """503 with a precise reason when a relation the endpoint needs is not registered."""
    missing = [r for r in relations if not store.has_relation(r)]
    if not missing:
        return
    failures = {k: v for k, v in state.load_errors.items() if k in (*missing, "anchorages")}
    detail: dict[str, Any] = {"message": "required layer is not loaded", "missing": missing}
    if failures:
        detail["load_errors"] = failures
    raise HTTPException(status_code=503, detail=detail)


def _query(state: StoreState, relations: tuple[str, ...], fn: Callable[[AegisMarDuckDB], _T]) -> _T:
    with _locked(state) as store:
        _require_layers(state, store, *relations)
        try:
            return fn(store)
        except LookupError as exc:  # relation dropped between check and query
            raise HTTPException(status_code=503, detail=str(exc)) from exc


def _geojson(document: Mapping[str, Any]) -> JSONResponse:
    # Starlette serializes with allow_nan=False, so a non-finite value can never leak out.
    return JSONResponse(content=document, media_type=GEOJSON_MEDIA_TYPE)


def _empty_anomaly_collection(
    min_score: float | None, mmsi: str | None, reason: str
) -> dict[str, Any]:
    return {
        "type": "FeatureCollection",
        "schema_version": ANOMALY_SCHEMA_VERSION,
        "metadata": {
            "anomaly_layer_available": False,
            "reason": reason,
            "served_by": {
                "engine_version": ENGINE_VERSION,
                "filters": {"min_score": min_score, "mmsi": mmsi},
                "feature_count": 0,
            },
        },
        "features": [],
    }


def _anchorage_totals(features: list[dict[str, Any]]) -> dict[str, Any]:
    """Totals of the returned designated features; only ``primary_zone_totals`` rows are summed.

    ``flag_only_not_additive`` features describe stays already counted in a primary zone, so
    they are counted as zones but never added to the stay total.
    """
    primary = [
        f["properties"]
        for f in features
        if f["properties"].get("layer") == FEATURE_LAYER_DESIGNATED
        and f["properties"].get("metrics_role") == METRICS_ROLE_PRIMARY
    ]
    flag_only = [
        f
        for f in features
        if f["properties"].get("layer") == FEATURE_LAYER_DESIGNATED
        and f["properties"].get("metrics_role") == METRICS_ROLE_FLAG_ONLY
    ]
    informal = [
        f["properties"] for f in features if f["properties"].get("layer") == FEATURE_LAYER_INFORMAL
    ]
    return {
        "primary_zone_count": len(primary),
        "flag_only_zone_count": len(flag_only),
        "additive_stay_count": sum(int(p.get("stay_count") or 0) for p in primary),
        "informal_zone_count": len(informal),
        "informal_stay_count": sum(int(p.get("stay_count") or 0) for p in informal),
    }


# ------------------------------------------------------------------------------------ factory
def _mount_ui(app: FastAPI) -> None:
    """Serve the static dashboard: ``GET /`` (index.html) and read-only assets under ``/ui``."""
    index = UI_DIR / "index.html"
    if not index.is_file():
        raise FileNotFoundError(f"dashboard assets not found: {index}")
    headers = {
        "Content-Security-Policy": UI_CONTENT_SECURITY_POLICY,
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
        "Cache-Control": "no-cache",
    }

    @app.get("/", include_in_schema=False)
    def dashboard() -> FileResponse:
        """The W7-01 map dashboard (static HTML; data comes from the GET API)."""
        return FileResponse(index, media_type="text/html", headers=headers)

    # Browsers request /favicon.ico regardless of the <link rel="icon">; answer with the
    # dashboard icon instead of a noisy 404.
    @app.get("/favicon.ico", include_in_schema=False)
    def favicon() -> FileResponse:
        """The dashboard icon (SVG)."""
        return FileResponse(UI_DIR / UI_FAVICON, media_type="image/svg+xml")

    # StaticFiles answers GET/HEAD only (other methods get 405) and rejects paths outside UI_DIR.
    app.mount(UI_MOUNT, StaticFiles(directory=UI_DIR), name="ui")


def create_app(
    *,
    store: AegisMarDuckDB | None = None,
    settings: ApiSettings | None = None,
    ui: bool = True,
) -> FastAPI:
    """Build the read-only AegisMar API.

    With ``store`` the given instance is served as-is and never closed by the app. Otherwise the
    store is built at startup from ``settings`` (or :meth:`ApiSettings.from_env` when ``None``)
    and closed at shutdown. ``ui`` adds the W7-01 map dashboard at ``/`` (assets under ``/ui``).
    """
    if store is not None and settings is not None:
        raise ValueError("pass either store or settings, not both")

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if store is not None:
            state = StoreState(store, owned=False)
        else:
            state = build_store(settings if settings is not None else ApiSettings.from_env())
        app.state.aegismar = state
        try:
            yield
        finally:
            app.state.aegismar = None
            if state.owned:
                with state.lock:
                    state.store.close()

    app = FastAPI(
        title="AegisMar Read-Only API",
        version=__version__,
        description=(
            "Stateless read-only GeoJSON access to precomputed AegisMar clusters, anchorages "
            "and vessel anomalies (W6-01). GET only."
        ),
        lifespan=lifespan,
    )

    if ui:
        _mount_ui(app)

    @app.get("/health")
    def health(request: Request) -> dict[str, Any]:
        """Service status, read-only mode and analytical-store readiness (always ``200``)."""
        state: StoreState | None = getattr(request.app.state, "aegismar", None)
        store_info: dict[str, Any] = {
            "ready": False,
            "engine_version": ENGINE_VERSION,
            "database": None,
            "layers_loaded": [],
            "anomalies_available": False,
            "load_errors": {},
        }
        if state is not None and not state.store.closed:
            with state.lock:
                db = state.store
                layers = [
                    name
                    for name in (
                        STAY_POINTS,
                        DESIGNATED_ANCHORAGES,
                        CANDIDATE_INFORMAL_ZONES,
                        CLUSTER_ASSIGNMENTS,
                        CLUSTERS,
                        VESSEL_ANOMALIES,
                    )
                    if db.has_relation(name)
                ]
                store_info.update(
                    ready=True,
                    database=db.database,
                    layers_loaded=layers,
                    anomalies_available=VESSEL_ANOMALIES in layers
                    and db.layer_metadata(VESSEL_ANOMALIES) is not None,
                    load_errors=dict(state.load_errors),
                )
        healthy = store_info["ready"] and not store_info["load_errors"]
        return {
            "status": "ok" if healthy else "degraded",
            "service": SERVICE_NAME,
            "version": __version__,
            "api_version": API_VERSION,
            "read_only": True,
            "store": store_info,
        }

    @app.get("/api/v1/clusters", response_class=JSONResponse)
    def clusters(
        request: Request,
        geometry: Annotated[
            Literal["hull", "centroid"],
            Query(description="Cluster footprint: convex hull of its points, or its centroid"),
        ] = "hull",
    ) -> JSONResponse:
        """Precomputed ST-DBSCAN clusters (noise excluded) as a GeoJSON FeatureCollection."""
        state = _state(request)
        doc = _query(
            state,
            (CLUSTER_ASSIGNMENTS, CLUSTERS),
            lambda db: db.clusters_geojson(hull=geometry == "hull"),
        )
        return _geojson(doc)

    @app.get("/api/v1/anchorages", response_class=JSONResponse)
    def anchorages(
        request: Request,
        include_informal: Annotated[
            bool, Query(description="Include candidate informal waiting zones (unconfirmed)")
        ] = True,
        zone_group: Annotated[
            str | None,
            Query(
                pattern=_ZONE_GROUP_PATTERN,
                description=(
                    "Keep designated zones of this zone_group only; candidate informal zones "
                    "have no zone_group and are then excluded"
                ),
            ),
        ] = None,
    ) -> JSONResponse:
        """Designated anchorages (+ candidate informal zones) as a GeoJSON FeatureCollection.

        Stay totals are additive over ``primary_zone_totals`` features only;
        ``flag_only_not_additive`` features are reported but never summed.
        """
        state = _state(request)
        relations: tuple[str, ...] = (DESIGNATED_ANCHORAGES,)
        if include_informal and zone_group is None:
            relations += (CANDIDATE_INFORMAL_ZONES,)

        def build(db: AegisMarDuckDB) -> dict[str, Any]:
            designated = db.designated_anchorages_geojson()
            features: list[dict[str, Any]] = []
            for feature in designated["features"]:
                if zone_group is not None and feature["properties"].get("zone_group") != zone_group:
                    continue
                feature["properties"]["layer"] = FEATURE_LAYER_DESIGNATED
                features.append(feature)
            source_metadata: dict[str, Any] = {
                DESIGNATED_ANCHORAGES: designated["metadata"]["source_metadata"]
            }
            if CANDIDATE_INFORMAL_ZONES in relations:
                informal = db.candidate_informal_zones_geojson()
                for feature in informal["features"]:
                    feature["properties"]["layer"] = FEATURE_LAYER_INFORMAL
                    features.append(feature)
                source_metadata[CANDIDATE_INFORMAL_ZONES] = informal["metadata"]["source_metadata"]
            return {
                "type": "FeatureCollection",
                "metadata": {
                    "artifact": "w6_01_anchorages",
                    "engine_version": ENGINE_VERSION,
                    "feature_count": len(features),
                    "additive_metrics_role": METRICS_ROLE_PRIMARY,
                    "non_additive_metrics_role": METRICS_ROLE_FLAG_ONLY,
                    "filters": {"include_informal": include_informal, "zone_group": zone_group},
                    "totals": _anchorage_totals(features),
                    "source_metadata": source_metadata,
                },
                "features": features,
            }

        return _geojson(_query(state, relations, build))

    @app.get("/api/v1/anomalies", response_class=JSONResponse)
    def anomalies(
        request: Request,
        min_score: Annotated[
            float | None,
            Query(ge=0.0, le=1.0, description="Minimum relative anomaly index (inclusive)"),
        ] = None,
        mmsi: Annotated[
            str | None, Query(pattern=_MMSI_PATTERN, description="9-digit MMSI")
        ] = None,
    ) -> JSONResponse:
        """``vessel_anomaly_v1`` incidents as a GeoJSON FeatureCollection.

        Empty (``anomaly_layer_available: false``) when no export is loaded; ``503`` when an
        export was configured but failed contract validation.
        """
        state = _state(request)
        if VESSEL_ANOMALIES in state.load_errors:
            raise HTTPException(
                status_code=503,
                detail={
                    "message": "vessel_anomaly_v1 export failed validation",
                    "load_errors": {VESSEL_ANOMALIES: state.load_errors[VESSEL_ANOMALIES]},
                },
            )
        with _locked(state) as db:
            if not db.has_relation(VESSEL_ANOMALIES):
                doc = _empty_anomaly_collection(min_score, mmsi, "no anomaly layer registered")
            else:
                doc = db.anomalies_geojson(min_score=min_score, mmsi=mmsi)
        return _geojson(doc)

    return app


app: FastAPI = create_app()
"""Default application; layers come from ``AEGISMAR_API_*`` environment variables at startup."""


def serve(
    *,
    host: str = DEFAULT_HOST,
    port: int = DEFAULT_PORT,
    settings: ApiSettings | None = None,
    ui: bool = True,
    runner: Callable[..., None] | None = None,
) -> None:
    """Run the API with uvicorn (``runner`` is injectable for tests)."""
    if runner is None:
        import uvicorn

        runner = uvicorn.run
    runner(create_app(settings=settings, ui=ui), host=host, port=port)


__all__ = [
    "API_VERSION",
    "DEFAULT_HOST",
    "DEFAULT_PORT",
    "ENV_ANCHORAGES_DIR",
    "ENV_ANOMALIES",
    "ENV_CLUSTER_ASSIGNMENTS",
    "ENV_DATABASE",
    "ApiSettings",
    "StoreState",
    "UI_DIR",
    "app",
    "build_store",
    "create_app",
    "serve",
]
