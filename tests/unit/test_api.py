"""Unit tests for the W6-01 read-only FastAPI service (``aegismar.api``).

All stores are synthetic (in-memory or under ``tmp_path``); no test reads ``data/``. The contract
fixture builders are shared with the W5-01 storage tests so both suites exercise one definition of
the W4-02 and ``vessel_anomaly_v1`` payloads.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq
import pytest
from fastapi.testclient import TestClient
from test_duckdb_engine import (
    CLUSTER_ROWS,
    MMSI_A,
    MMSI_B,
    anomaly_doc,
    anomaly_feature,
    cluster_table,
    designated_doc,
    informal_doc,
    stay_doc,
)

import aegismar.api
import aegismar.api.main as api_main
from aegismar.api import ApiSettings, build_store, create_app, serve
from aegismar.cli import build_parser, main
from aegismar.staypoint.analytics import OUTPUT_DESIGNATED, OUTPUT_INFORMAL, OUTPUT_STAY_POINTS
from aegismar.storage import AegisMarDuckDB, validate_vessel_anomaly_v1, write_geojson
from aegismar.storage.duckdb_engine import geometry_error

API_PATHS = ("/api/v1/clusters", "/api/v1/anchorages", "/api/v1/anomalies")
GEOMETRY_TYPES = frozenset({"Point", "LineString", "Polygon", "MultiPolygon"})
INCIDENT_B = f"INC-20250101-{MMSI_B}-001"


def two_incidents() -> dict[str, Any]:
    return anomaly_doc(
        anomaly_feature(),  # MMSI_A, score 0.8
        anomaly_feature(
            incident_id=INCIDENT_B,
            mmsi=MMSI_B,
            rows=(5, 6, 7),
            score=0.4,
            start="2025-01-01T00:10:00Z",
            end="2025-01-01T00:20:00Z",
        ),
    )


def load_all(store: AegisMarDuckDB, anomalies: dict[str, Any] | None) -> AegisMarDuckDB:
    store.load_stay_points(stay_doc())
    store.load_designated_anchorages(designated_doc())
    store.load_candidate_informal_zones(informal_doc())
    store.register_cluster_assignments(cluster_table(CLUSTER_ROWS))
    store.load_vessel_anomalies(anomalies)
    return store


def assert_feature_collection(doc: dict[str, Any]) -> list[dict[str, Any]]:
    assert doc["type"] == "FeatureCollection"
    assert isinstance(doc["features"], list)
    for feature in doc["features"]:
        assert feature["type"] == "Feature"
        assert isinstance(feature["properties"], dict)
        assert geometry_error(feature["geometry"], GEOMETRY_TYPES) is None
    features: list[dict[str, Any]] = doc["features"]
    return features


def write_artifacts(base: Path, anomalies: dict[str, Any] | None) -> ApiSettings:
    """W4-02 outputs, cluster Parquet and (optionally) an anomaly export under ``base``."""
    anchorages_dir = base / "anchorages"
    anchorages_dir.mkdir()
    write_geojson(stay_doc(), anchorages_dir / OUTPUT_STAY_POINTS)
    write_geojson(designated_doc(), anchorages_dir / OUTPUT_DESIGNATED)
    write_geojson(informal_doc(), anchorages_dir / OUTPUT_INFORMAL)
    clusters = base / "cluster_assignments.parquet"
    pq.write_table(cluster_table(CLUSTER_ROWS), clusters)
    anomaly_path = base / "vessel_anomalies.geojson"
    if anomalies is not None:
        write_geojson(anomalies, anomaly_path)
    return ApiSettings(
        anchorages_dir=anchorages_dir, cluster_assignments=clusters, anomalies=anomaly_path
    )


def tree_digest(base: Path) -> dict[str, str]:
    return {
        p.relative_to(base).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(base.rglob("*"))
        if p.is_file()
    }


@pytest.fixture
def store() -> Iterator[AegisMarDuckDB]:
    with AegisMarDuckDB() as engine:
        yield load_all(engine, two_incidents())


@pytest.fixture
def client(store: AegisMarDuckDB) -> Iterator[TestClient]:
    with TestClient(create_app(store=store)) as test_client:
        yield test_client


# ------------------------------------------------------------------------------------ health
def test_health_reports_read_only_and_layers(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["read_only"] is True
    assert body["api_version"] == "v1"
    assert body["version"] == aegismar.__version__
    store = body["store"]
    assert store["ready"] is True
    assert store["anomalies_available"] is True
    assert store["load_errors"] == {}
    assert set(store["layers_loaded"]) == {
        "stay_points",
        "designated_anchorages",
        "candidate_informal_zones",
        "cluster_assignments",
        "clusters",
        "vessel_anomalies",
    }


def test_health_without_started_store_is_degraded_and_endpoints_503() -> None:
    # Without the context manager the lifespan never runs, so no store is attached.
    bare = TestClient(create_app(store=AegisMarDuckDB()))
    body = bare.get("/health").json()
    assert body["status"] == "degraded"
    assert body["store"]["ready"] is False
    for path in API_PATHS:
        assert bare.get(path).status_code == 503


# ------------------------------------------------------------------------------------ clusters
def test_clusters_hull_feature_collection(client: TestClient) -> None:
    response = client.get("/api/v1/clusters")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/geo+json")
    doc = response.json()
    features = assert_feature_collection(doc)
    assert sorted(f["properties"]["cluster_id"] for f in features) == [0, 1]  # noise excluded
    assert doc["metadata"]["geometry_mode"] == "convex_hull"
    assert doc["metadata"]["noise_points"] == 2
    assert sum(f["properties"]["point_count"] for f in features) == 5


def test_clusters_centroid_mode(client: TestClient) -> None:
    doc = client.get("/api/v1/clusters", params={"geometry": "centroid"}).json()
    features = assert_feature_collection(doc)
    assert {f["geometry"]["type"] for f in features} == {"Point"}
    assert doc["metadata"]["geometry_mode"] == "centroid"


# ------------------------------------------------------------------------------------ anchorages
def test_anchorages_default_keeps_additive_semantics(client: TestClient) -> None:
    doc = client.get("/api/v1/anchorages").json()
    features = assert_feature_collection(doc)
    layers = [f["properties"]["layer"] for f in features]
    assert layers.count("designated_anchorage") == 3
    assert layers.count("candidate_informal_zone") == 1
    meta = doc["metadata"]
    assert meta["additive_metrics_role"] == "primary_zone_totals"
    assert meta["non_additive_metrics_role"] == "flag_only_not_additive"
    # Z1 (3) + Z2 (2); the Z1_DD sub-zone's 3 flagged stays are inside Z1 and never added.
    assert meta["totals"] == {
        "primary_zone_count": 2,
        "flag_only_zone_count": 1,
        "additive_stay_count": 5,
        "informal_zone_count": 1,
        "informal_stay_count": 2,
    }
    flag_only = next(f for f in features if f["id"] == "Z1_DD")
    assert flag_only["properties"]["stay_count"] is None
    assert set(meta["source_metadata"]) == {"designated_anchorages", "candidate_informal_zones"}


def test_anchorages_without_informal(client: TestClient) -> None:
    doc = client.get("/api/v1/anchorages", params={"include_informal": "false"}).json()
    features = assert_feature_collection(doc)
    assert {f["properties"]["layer"] for f in features} == {"designated_anchorage"}
    assert doc["metadata"]["totals"]["informal_zone_count"] == 0
    assert doc["metadata"]["filters"] == {"include_informal": False, "zone_group": None}


def test_anchorages_zone_group_filter(client: TestClient) -> None:
    doc = client.get("/api/v1/anchorages", params={"zone_group": "LA"}).json()
    features = assert_feature_collection(doc)
    assert len(features) == 3
    assert {f["properties"]["zone_group"] for f in features} == {"LA"}
    assert doc["metadata"]["totals"]["additive_stay_count"] == 5
    empty = client.get("/api/v1/anchorages", params={"zone_group": "deep_draft"}).json()
    assert assert_feature_collection(empty) == []
    assert empty["metadata"]["totals"]["additive_stay_count"] == 0


# ------------------------------------------------------------------------------------ anomalies
def test_anomalies_valid_payload_round_trips(client: TestClient) -> None:
    doc = client.get("/api/v1/anomalies").json()
    features = assert_feature_collection(doc)
    assert doc["schema_version"] == "vessel_anomaly_v1"
    assert doc["metadata"]["anomaly_layer_available"] is True
    assert len(features) == 2
    assert validate_vessel_anomaly_v1(doc) == []
    assert features[0]["properties"]["mmsi"] == MMSI_A  # leading zeros preserved


def test_anomalies_filters(client: TestClient) -> None:
    high = client.get("/api/v1/anomalies", params={"min_score": 0.5}).json()
    assert [f["properties"]["anomaly_score"] for f in high["features"]] == [0.8]
    by_vessel = client.get("/api/v1/anomalies", params={"mmsi": MMSI_B}).json()
    assert [f["id"] for f in by_vessel["features"]] == [INCIDENT_B]
    assert by_vessel["metadata"]["served_by"]["filters"] == {"min_score": None, "mmsi": MMSI_B}


def test_anomalies_absent_export_is_empty_collection() -> None:
    with AegisMarDuckDB() as engine, TestClient(create_app(store=load_all(engine, None))) as c:
        response = c.get("/api/v1/anomalies")
        assert response.status_code == 200
        doc = response.json()
        assert assert_feature_collection(doc) == []
        assert doc["metadata"]["anomaly_layer_available"] is False
        assert c.get("/health").json()["store"]["anomalies_available"] is False


def test_anomalies_unregistered_relation_is_empty_collection() -> None:
    with AegisMarDuckDB() as engine, TestClient(create_app(store=engine)) as c:
        doc = c.get("/api/v1/anomalies", params={"min_score": 0.1}).json()
        assert assert_feature_collection(doc) == []
        assert doc["schema_version"] == "vessel_anomaly_v1"
        assert doc["metadata"]["anomaly_layer_available"] is False
        assert doc["metadata"]["served_by"]["filters"]["min_score"] == 0.1


# ------------------------------------------------------------------------------------ read-only
@pytest.mark.parametrize("path", API_PATHS)
@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
def test_write_methods_are_not_allowed(client: TestClient, method: str, path: str) -> None:
    response = client.request(method, path, json={"type": "FeatureCollection", "features": []})
    assert response.status_code == 405
    assert "GET" in response.headers["allow"]


def test_only_get_routes_are_registered() -> None:
    methods = {
        m for route in create_app().routes for m in getattr(route, "methods", set()) if m != "HEAD"
    }
    assert methods == {"GET"}


@pytest.mark.parametrize(
    ("path", "params"),
    [
        ("/api/v1/clusters", {"geometry": "polygon"}),
        ("/api/v1/anchorages", {"include_informal": "maybe"}),
        ("/api/v1/anchorages", {"zone_group": "LA; DROP TABLE x"}),
        ("/api/v1/anchorages", {"zone_group": ""}),
        ("/api/v1/anomalies", {"min_score": "high"}),
        ("/api/v1/anomalies", {"min_score": 1.5}),
        ("/api/v1/anomalies", {"min_score": -0.1}),
        ("/api/v1/anomalies", {"mmsi": "12345"}),
        ("/api/v1/anomalies", {"mmsi": "36600000A"}),
    ],
)
def test_invalid_query_parameters_return_422(
    client: TestClient, path: str, params: dict[str, Any]
) -> None:
    assert client.get(path, params=params).status_code == 422


def test_missing_layer_returns_503() -> None:
    with AegisMarDuckDB() as engine, TestClient(create_app(store=engine)) as c:
        response = c.get("/api/v1/clusters")
        assert response.status_code == 503
        assert response.json()["detail"]["missing"] == ["cluster_assignments", "clusters"]
        detail = c.get("/api/v1/anchorages").json()["detail"]
        assert detail["missing"] == ["designated_anchorages", "candidate_informal_zones"]


# ------------------------------------------------------------------------------------ lifecycle
def test_injected_store_is_not_closed_by_app(store: AegisMarDuckDB) -> None:
    with TestClient(create_app(store=store)) as c:
        assert c.get("/health").status_code == 200
    assert not store.closed


def test_create_app_rejects_store_and_settings() -> None:
    with AegisMarDuckDB() as engine, pytest.raises(ValueError, match="either store or settings"):
        create_app(store=engine, settings=ApiSettings())


def test_settings_from_artifacts_serve_and_leave_sources_untouched(tmp_path: Path) -> None:
    settings = write_artifacts(tmp_path, two_incidents())
    before = tree_digest(tmp_path)
    app = create_app(settings=settings)
    with TestClient(app) as c:
        state = app.state.aegismar
        assert c.get("/health").json()["status"] == "ok"
        for path in API_PATHS:
            assert c.get(path).status_code == 200
        assert len(c.get("/api/v1/anomalies").json()["features"]) == 2
    assert state.store.closed  # owned store closed on shutdown
    assert app.state.aegismar is None
    assert tree_digest(tmp_path) == before


def test_settings_with_missing_anomaly_file_serve_empty(tmp_path: Path) -> None:
    settings = write_artifacts(tmp_path, None)
    with TestClient(create_app(settings=settings)) as c:
        health = c.get("/health").json()
        assert health["status"] == "ok"
        assert health["store"]["anomalies_available"] is False
        assert c.get("/api/v1/anomalies").json()["features"] == []


def test_invalid_anomaly_export_is_503_not_empty(tmp_path: Path) -> None:
    bad = two_incidents()
    bad["features"][0]["properties"]["anomaly_score"] = 7.0
    settings = write_artifacts(tmp_path, bad)
    with TestClient(create_app(settings=settings)) as c:
        health = c.get("/health").json()
        assert health["status"] == "degraded"
        assert "vessel_anomalies" in health["store"]["load_errors"]
        response = c.get("/api/v1/anomalies")
        assert response.status_code == 503
        assert "anomaly_score" in response.json()["detail"]["load_errors"]["vessel_anomalies"]
        # Other layers still serve.
        assert c.get("/api/v1/clusters").status_code == 200
        assert c.get("/api/v1/anchorages").status_code == 200


def test_missing_anchorage_dir_is_reported(tmp_path: Path) -> None:
    settings = ApiSettings(anchorages_dir=tmp_path / "does-not-exist")
    with TestClient(create_app(settings=settings)) as c:
        assert "anchorages" in c.get("/health").json()["store"]["load_errors"]
        response = c.get("/api/v1/anchorages")
        assert response.status_code == 503
        assert "anchorages" in response.json()["detail"]["load_errors"]


def test_read_only_database_file(tmp_path: Path) -> None:
    db_path = tmp_path / "aegismar.duckdb"
    with AegisMarDuckDB(db_path) as writer:
        load_all(writer, two_incidents())
    before = tree_digest(tmp_path)
    with TestClient(create_app(settings=ApiSettings(database=db_path))) as c:
        health = c.get("/health").json()
        assert health["status"] == "ok"
        assert health["store"]["database"] == str(db_path)
        for path in API_PATHS:
            assert c.get(path).status_code == 200
    assert tree_digest(tmp_path) == before


def test_missing_database_file_fails_startup(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="DuckDB database not found"):
        build_store(ApiSettings(database=tmp_path / "missing.duckdb"))


def test_settings_from_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv(api_main.ENV_DATABASE, "")
    monkeypatch.setenv(api_main.ENV_ANCHORAGES_DIR, str(tmp_path))
    monkeypatch.delenv(api_main.ENV_CLUSTER_ASSIGNMENTS, raising=False)
    monkeypatch.setenv(api_main.ENV_ANOMALIES, "  ")
    assert ApiSettings.from_env() == ApiSettings(anchorages_dir=tmp_path)


def test_default_app_uses_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (
        api_main.ENV_DATABASE,
        api_main.ENV_ANCHORAGES_DIR,
        api_main.ENV_CLUSTER_ASSIGNMENTS,
        api_main.ENV_ANOMALIES,
    ):
        monkeypatch.delenv(name, raising=False)
    with TestClient(aegismar.api.app) as c:
        health = c.get("/health").json()
        assert health["store"]["layers_loaded"] == ["vessel_anomalies"]
        assert c.get("/api/v1/anomalies").json()["features"] == []
        assert c.get("/api/v1/clusters").status_code == 503


# ------------------------------------------------------------------------------------ serve / CLI
def test_serve_passes_host_and_port_to_runner() -> None:
    calls: list[tuple[Any, dict[str, Any]]] = []

    def runner(app: Any, **kwargs: Any) -> None:
        calls.append((app, kwargs))

    serve(runner=runner)
    assert calls[0][1] == {"host": "127.0.0.1", "port": 8000}
    assert {r.path for r in calls[0][0].routes} >= {"/health", *API_PATHS}


def test_serve_defaults_to_uvicorn(monkeypatch: pytest.MonkeyPatch) -> None:
    import uvicorn

    seen: dict[str, Any] = {}
    monkeypatch.setattr(uvicorn, "run", lambda _app, **kw: seen.update(kw))
    serve(host="127.0.0.1", port=8123)
    assert seen == {"host": "127.0.0.1", "port": 8123}


def test_cli_serve_defaults() -> None:
    args = build_parser().parse_args(["serve"])
    assert (args.host, args.port) == ("127.0.0.1", 8000)
    assert args.database is None and args.anomalies is None


def test_cli_serve_wires_settings(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    captured: dict[str, Any] = {}

    def fake_serve(**kwargs: Any) -> None:
        captured.update(kwargs)

    monkeypatch.setattr(aegismar.api, "serve", fake_serve)
    monkeypatch.setenv(api_main.ENV_CLUSTER_ASSIGNMENTS, str(tmp_path / "env.parquet"))
    code = main(
        [
            "serve",
            "--host",
            "127.0.0.1",
            "--port",
            "8001",
            "--anchorages-dir",
            str(tmp_path),
            "--anomalies",
            str(tmp_path / "a.geojson"),
        ]
    )
    assert code == 0
    assert captured["host"] == "127.0.0.1" and captured["port"] == 8001
    assert captured["settings"] == ApiSettings(
        anchorages_dir=tmp_path,
        cluster_assignments=tmp_path / "env.parquet",  # env fallback
        anomalies=tmp_path / "a.geojson",
    )
    assert "Read-Only API Service" in capsys.readouterr().out


def test_cli_serve_rejects_bad_port(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["serve", "--port", "0"]) == 1
    assert "--port" in capsys.readouterr().err


def test_cli_serve_reports_runtime_failure(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def boom(**_: Any) -> None:
        raise FileNotFoundError("DuckDB database not found: x")

    monkeypatch.setattr(aegismar.api, "serve", boom)
    assert main(["serve"]) == 1
    assert "DuckDB database not found" in capsys.readouterr().err
