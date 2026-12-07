"""W7-02 end-to-end pipeline integration tests.

One deterministic synthetic AIS day is driven through the real CLI stages and the read-only API:

``ingest`` (raw CSV -> canonical Parquet + manifest) -> ``cluster`` (BallTree ST-DBSCAN, with H3
parity) -> ``anchorages`` (W4-02 stay-points, designated dwell, candidate informal zones, using the
committed ADR-012 reference geometry) -> ``serve`` API (``create_app`` over the produced
artifacts, GET only).

The anomaly layer is exercised twice: with ``--anomalies`` omitted (valid empty layer) and with a
contract-valid ``vessel_anomaly_v1`` fixture written under ``tmp_path`` whose incident references
real ``source_row`` values of the ingested day. The real Track B export is not needed. Nothing
under ``data/raw`` or ``data/processed`` is read or written; every artifact lives in ``tmp_path``.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq
import pytest
from fastapi.testclient import TestClient

from aegismar.api import ApiSettings, create_app
from aegismar.cli import main
from aegismar.ingestion.provenance import compute_content_fingerprint, compute_file_sha256
from aegismar.staypoint.analytics import (
    OUTPUT_DESIGNATED,
    OUTPUT_FILES,
    OUTPUT_INFORMAL,
    OUTPUT_STAY_POINTS,
)
from aegismar.staypoint.geometry import point_in_polygon
from aegismar.storage import (
    ANOMALY_FACTOR_SCORE_KEYS,
    ANOMALY_METADATA_KEYS,
    ANOMALY_OBSERVED_KEYS,
    validate_vessel_anomaly_v1,
    write_geojson,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
ANCHORAGES_GEOJSON = REPO_ROOT / "data" / "reference" / "lalb_anchorages_20250101.geojson"
BERTHS_GEOJSON = REPO_ROOT / "data" / "reference" / "lalb_berth_infrastructure.geojson"

CSV_HEADER = (
    "mmsi,base_date_time,longitude,latitude,sog,cog,heading,vessel_name,imo,call_sign,"
    "vessel_type,status,length,width,draft,cargo,transceiver"
)
T0 = datetime(2025, 1, 1, tzinfo=UTC)

# Two vessels anchored together inside designated anchorage F (offshore, primary rank 5).
ANCHOR_ZONE = "F"
ANCHOR_SITE = (33.6931, -118.1409)
ANCHORED_MMSIS = ("366000001", "366000002")
# Three vessels holding position at one undesignated spot -> one candidate informal zone.
INFORMAL_SITE = (33.6000, -118.0600)
INFORMAL_MMSIS = ("367000001", "367000002", "367000003")
# One vessel in transit (12 kn, eastbound): sparse, so ST-DBSCAN noise; the anomaly fixture
# points at its observations.
TRANSIT_MMSI = "368000009"
STATIONARY_REPORTS = 41  # every 3 min for 2 h: dense enough for min_samples=5 within 900 s
REPORT_INTERVAL = timedelta(minutes=3)


def _jitter(i: int, k: int) -> tuple[float, float]:
    """Deterministic sub-50 m position wobble (no RNG)."""
    return 0.0002 * math.sin(0.7 * i + k), 0.0002 * math.cos(0.9 * i + 2 * k)


def _row(
    mmsi: str,
    when: datetime,
    lat: float,
    lon: float,
    sog: float,
    cog: float,
    name: str,
    vessel_type: int,
) -> str:
    stamp = when.strftime("%Y-%m-%d %H:%M:%S")
    return (
        f"{mmsi},{stamp},{lon:.6f},{lat:.6f},{sog:.1f},{cog:.1f},{int(cog)},{name},,CALL{mmsi[-4:]},"
        f"{vessel_type},0,180,30,10.0,{vessel_type},A"
    )


def synthetic_day_csv() -> str:
    """Deterministic raw AIS CSV (NOAA 2025 schema) exercising every pipeline layer."""
    rows: list[str] = []
    for k, mmsi in enumerate(ANCHORED_MMSIS):
        for i in range(STATIONARY_REPORTS):
            dlat, dlon = _jitter(i, k)
            lat, lon = ANCHOR_SITE[0] + dlat + 0.001 * k, ANCHOR_SITE[1] + dlon
            rows.append(_row(mmsi, T0 + i * REPORT_INTERVAL, lat, lon, 0.1, 90.0, "ANCHOR", 70))
    for k, mmsi in enumerate(INFORMAL_MMSIS):
        start = T0 + timedelta(hours=3 + k)
        for i in range(STATIONARY_REPORTS):
            dlat, dlon = _jitter(i, k + 5)
            lat, lon = INFORMAL_SITE[0] + dlat + 0.0005 * k, INFORMAL_SITE[1] + dlon
            rows.append(_row(mmsi, start + i * REPORT_INTERVAL, lat, lon, 0.2, 180.0, "WAIT", 80))
    for i in range(12):
        lon = -118.30 + 0.01 * i  # ~925 m per 5 min at 12 kn
        rows.append(
            _row(TRANSIT_MMSI, T0 + timedelta(minutes=5 * i), 33.65, lon, 12.0, 90.0, "TRANSIT", 70)
        )
    return CSV_HEADER + "\n" + "\n".join(rows) + "\n"


def sha256_tree(base: Path) -> dict[str, str]:
    return {
        str(p.relative_to(base)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(base.rglob("*"))
        if p.is_file()
    }


@dataclass(frozen=True)
class PipelineRun:
    root: Path
    raw_csv: Path
    parquet: Path
    manifest: Path
    clusters_dir: Path
    anchorages_dir: Path

    @property
    def assignments(self) -> Path:
        return self.clusters_dir / "cluster_assignments.parquet"

    @property
    def cluster_summary(self) -> dict[str, Any]:
        loaded: dict[str, Any] = json.loads(
            (self.clusters_dir / "clustering_summary.json").read_text(encoding="utf-8")
        )
        return loaded


def run_pipeline(root: Path, *, provider: str = "balltree") -> PipelineRun:
    """Run ingest -> cluster -> anchorages through the CLI entry point into ``root``."""
    root.mkdir(parents=True, exist_ok=True)
    raw_csv = root / "raw_ais.csv"
    raw_csv.write_text(synthetic_day_csv(), encoding="utf-8", newline="\n")
    ingest_dir = root / "processed"
    clusters_dir = root / "clusters"
    anchorages_dir = root / "anchorages"
    assert main(["ingest", "-i", str(raw_csv), "-o", str(ingest_dir)]) == 0
    parquet = ingest_dir / "cleaned_ais.parquet"
    cluster_args = ["cluster", "-i", str(parquet), "-o", str(clusters_dir), "--provider", provider]
    assert main(cluster_args) == 0
    anchorage_args = [
        "anchorages",
        "-i",
        str(parquet),
        "--anchorages",
        str(ANCHORAGES_GEOJSON),
        "--berths",
        str(BERTHS_GEOJSON),
        "-o",
        str(anchorages_dir),
    ]
    assert main(anchorage_args) == 0
    return PipelineRun(
        root, raw_csv, parquet, ingest_dir / "manifest.json", clusters_dir, anchorages_dir
    )


@pytest.fixture(scope="module")
def pipeline(tmp_path_factory: pytest.TempPathFactory) -> PipelineRun:
    return run_pipeline(tmp_path_factory.mktemp("w7_02_e2e"))


def transit_anomaly_doc(parquet: Path, *, score: float = 0.9) -> dict[str, Any]:
    """A contract-valid ``vessel_anomaly_v1`` export whose one incident cites real source rows."""
    table = pq.read_table(parquet, columns=["source_row", "mmsi", "timestamp_utc"]).to_pylist()
    transit = [r for r in table if r["mmsi"] == TRANSIT_MMSI][2:6]
    rows = [int(r["source_row"]) for r in transit]
    start, end = (
        transit[i]["timestamp_utc"].astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ") for i in (0, -1)
    )
    contributions: dict[str, float | None] = dict.fromkeys(
        ANOMALY_FACTOR_SCORE_KEYS + ANOMALY_OBSERVED_KEYS
    )
    contributions["speed_discontinuity_score"] = score
    contributions["observed_max_abs_delta_sog_kt"] = 11.9
    incident_id = f"INC-20250101-{TRANSIT_MMSI}-001"
    metadata: dict[str, Any] = {key: f"w7-02-fixture-{key}" for key in ANOMALY_METADATA_KEYS}
    metadata.update(
        day="2025-01-01",
        input={"path": str(parquet.name), "file_sha256": compute_file_sha256(parquet)},
        git={"commit": "fixture"},
        note="synthetic W7-02 integration fixture; not a Track B export",
    )
    feature = {
        "type": "Feature",
        "id": incident_id,
        "geometry": {"type": "LineString", "coordinates": [[-118.28, 33.65], [-118.25, 33.65]]},
        "properties": {
            "schema_version": "vessel_anomaly_v1",
            "incident_id": incident_id,
            "mmsi": TRANSIT_MMSI,
            "vessel_name": "TRANSIT",
            "vessel_type": 70,
            "transceiver_class": "A",
            "start_timestamp_utc": start,
            "end_timestamp_utc": end,
            "observation_source_rows": rows,
            "model_id": "aegismar_r1_rules",
            "model_version": "ml05-freeze-v1",
            "anomaly_score": score,
            "score_semantics": "relative_anomaly_index_non_probabilistic",
            "primary_factor": "SPEED_DISCONTINUITY",
            "factor_contributions": contributions,
            "motion_state": "moving",
            "data_quality_context": {
                "quality_flags_present": [],
                "missing_heading_count": 0,
                "average_reporting_interval_s": 300.0,
                "n_observations": len(rows),
                "n_windows": 1,
            },
        },
    }
    return {
        "type": "FeatureCollection",
        "schema_version": "vessel_anomaly_v1",
        "metadata": metadata,
        "features": [feature],
    }


@pytest.fixture
def anomaly_export(pipeline: PipelineRun, tmp_path: Path) -> Path:
    doc = transit_anomaly_doc(pipeline.parquet)
    assert validate_vessel_anomaly_v1(doc) == []
    path = tmp_path / "vessel_anomaly_v1.geojson"
    write_geojson(doc, path)
    return path


def serve_client(pipeline: PipelineRun, anomalies: Path | None) -> TestClient:
    settings = ApiSettings(
        anchorages_dir=pipeline.anchorages_dir,
        cluster_assignments=pipeline.assignments,
        anomalies=anomalies,
    )
    return TestClient(create_app(settings=settings))


@pytest.fixture
def client_without_anomalies(pipeline: PipelineRun) -> Iterator[TestClient]:
    with serve_client(pipeline, None) as client:
        yield client


# ------------------------------------------------------------------------------- ingest stage
def test_reference_sites_fall_where_the_fixture_expects() -> None:
    zones = json.loads(ANCHORAGES_GEOJSON.read_text(encoding="utf-8"))["features"]
    containing = [
        f["properties"]["zone_id"]
        for f in zones
        if point_in_polygon(ANCHOR_SITE[0], ANCHOR_SITE[1], f["geometry"])
    ]
    assert containing == [ANCHOR_ZONE]
    assert not any(
        point_in_polygon(INFORMAL_SITE[0], INFORMAL_SITE[1], f["geometry"]) for f in zones
    )


def test_ingest_produces_canonical_parquet_and_manifest(pipeline: PipelineRun) -> None:
    expected_rows = len(ANCHORED_MMSIS + INFORMAL_MMSIS) * STATIONARY_REPORTS + 12
    manifest = json.loads(pipeline.manifest.read_text(encoding="utf-8"))
    fingerprint = compute_content_fingerprint(pipeline.parquet)
    assert fingerprint.row_count == expected_rows
    assert fingerprint.canonical_order_verified is True
    assert manifest["output_row_count"] == expected_rows
    assert manifest["unique_vessels_count"] == 6
    assert manifest["hard_invalid_row_count"] == 0


def test_pipeline_is_deterministic_across_runs(pipeline: PipelineRun, tmp_path: Path) -> None:
    again = run_pipeline(tmp_path / "again")
    assert compute_file_sha256(again.parquet) == compute_file_sha256(pipeline.parquet)
    assert pq.read_table(again.assignments).equals(pq.read_table(pipeline.assignments))
    first, second = pipeline.cluster_summary, again.cluster_summary
    assert first["clustering_summary"] == second["clustering_summary"]
    for name in (OUTPUT_STAY_POINTS, OUTPUT_DESIGNATED, OUTPUT_INFORMAL):
        a = json.loads((pipeline.anchorages_dir / name).read_text(encoding="utf-8"))["features"]
        b = json.loads((again.anchorages_dir / name).read_text(encoding="utf-8"))["features"]
        assert a == b, name


# ------------------------------------------------------------------------------ cluster stage
def test_cluster_summary_records_input_provenance(pipeline: PipelineRun) -> None:
    meta = pipeline.cluster_summary["metadata"]
    fingerprint = compute_content_fingerprint(pipeline.parquet)
    assert meta["input_parquet_path"] == str(pipeline.parquet.resolve())
    assert meta["input_file_sha256"] == compute_file_sha256(pipeline.parquet)
    assert meta["input_content_fingerprint_sha256"] == fingerprint.content_fingerprint_sha256
    assert meta["input_content_fingerprint_version"] == fingerprint.content_fingerprint_version
    assert meta["input_row_count"] == fingerprint.row_count
    assert meta["max_rows"] is None


def test_clusters_cover_stationary_vessels_and_leave_transit_as_noise(
    pipeline: PipelineRun,
) -> None:
    rows = pq.read_table(pipeline.assignments).to_pylist()
    summary = pipeline.cluster_summary["clustering_summary"]
    assert summary["accounting_check_passed"] is True
    clusters_by_mmsi = {
        mmsi: {r["cluster_id"] for r in rows if r["mmsi"] == mmsi}
        for mmsi in (*ANCHORED_MMSIS, *INFORMAL_MMSIS, TRANSIT_MMSI)
    }
    assert clusters_by_mmsi[TRANSIT_MMSI] == {-1}
    for mmsi in (*ANCHORED_MMSIS, *INFORMAL_MMSIS):
        assert -1 not in clusters_by_mmsi[mmsi], mmsi
    # The two co-located anchored vessels share one space-time cluster.
    assert clusters_by_mmsi[ANCHORED_MMSIS[0]] == clusters_by_mmsi[ANCHORED_MMSIS[1]]
    assert summary["num_clusters"] == len({r["cluster_id"] for r in rows} - {-1})


def test_static_cluster_map_is_self_contained_offline(pipeline: PipelineRun) -> None:
    """The W2-01 static map artifact opens offline: inline SVG, no external or scripted loads."""
    html = (pipeline.clusters_dir / "clusters_map.html").read_text(encoding="utf-8")
    lowered = html.lower()
    assert lowered.lstrip().startswith("<!doctype html>")
    assert "<svg" in lowered and "</svg>" in lowered
    assert "<circle" in lowered or "<path" in lowered or "<polygon" in lowered
    for marker in ("http://", "https://", "<script", "<link", "<iframe", "@import", "url("):
        assert marker not in lowered, marker
    preview = json.loads((pipeline.clusters_dir / "clusters_preview.geojson").read_text("utf-8"))
    assert preview["type"] == "FeatureCollection"
    assert (
        preview["metadata"]["num_clusters"]
        == pipeline.cluster_summary["clustering_summary"]["num_clusters"]
    )


def test_h3_provider_matches_balltree_end_to_end(pipeline: PipelineRun, tmp_path: Path) -> None:
    h3_run = run_pipeline(tmp_path / "h3", provider="h3")
    columns = ["source_row", "cluster_id", "point_role"]
    balltree = pq.read_table(pipeline.assignments, columns=columns)
    h3 = pq.read_table(h3_run.assignments, columns=columns)
    assert h3.equals(balltree)


# --------------------------------------------------------------------------- anchorages stage
def test_anchorage_outputs_classify_designated_and_informal_stays(pipeline: PipelineRun) -> None:
    assert sorted(p.name for p in pipeline.anchorages_dir.iterdir()) == sorted(OUTPUT_FILES)
    stays = json.loads((pipeline.anchorages_dir / OUTPUT_STAY_POINTS).read_text("utf-8"))
    by_mmsi = {f["properties"]["mmsi"]: f["properties"] for f in stays["features"]}
    assert sorted(by_mmsi) == sorted((*ANCHORED_MMSIS, *INFORMAL_MMSIS))
    for mmsi in ANCHORED_MMSIS:
        assert by_mmsi[mmsi]["primary_anchorage_zone"] == ANCHOR_ZONE
    for mmsi in INFORMAL_MMSIS:
        assert by_mmsi[mmsi]["analytics_label"] == "CANDIDATE_INFORMAL_WAITING_ZONE"
        assert by_mmsi[mmsi]["is_berthed"] is False


# ------------------------------------------------------------------------------- serve stage
def test_api_serves_pipeline_outputs_without_anomalies(
    pipeline: PipelineRun, client_without_anomalies: TestClient
) -> None:
    client = client_without_anomalies
    health = client.get("/health").json()
    assert health["status"] == "ok"
    assert health["read_only"] is True
    assert health["store"]["load_errors"] == {}
    assert health["store"]["anomalies_available"] is False

    clusters = client.get("/api/v1/clusters").json()
    assert (
        len(clusters["features"]) == pipeline.cluster_summary["clustering_summary"]["num_clusters"]
    )
    centroids = client.get("/api/v1/clusters", params={"geometry": "centroid"}).json()
    for feature in centroids["features"]:
        lon, lat = feature["geometry"]["coordinates"]
        assert 33.5 <= lat <= 33.9 and -118.4 <= lon <= -118.0

    anchorages = client.get("/api/v1/anchorages").json()
    zone_f = [
        f["properties"]
        for f in anchorages["features"]
        if f["properties"].get("zone_id") == ANCHOR_ZONE
    ]
    assert len(zone_f) == 1
    assert zone_f[0]["stay_count"] == 2 and zone_f[0]["unique_vessel_count"] == 2
    totals = anchorages["metadata"]["totals"]
    assert totals["additive_stay_count"] == 2
    assert totals["informal_zone_count"] == 1
    assert totals["informal_stay_count"] == 3

    empty = client.get("/api/v1/anomalies")
    assert empty.status_code == 200
    doc = empty.json()
    assert doc["schema_version"] == "vessel_anomaly_v1"
    assert doc["features"] == []
    assert doc["metadata"]["anomaly_layer_available"] is False


def test_api_serves_contract_valid_anomaly_fixture(
    pipeline: PipelineRun, anomaly_export: Path
) -> None:
    with serve_client(pipeline, anomaly_export) as client:
        health = client.get("/health").json()
        assert health["status"] == "ok"
        assert health["store"]["anomalies_available"] is True
        doc = client.get("/api/v1/anomalies").json()
        assert validate_vessel_anomaly_v1(doc) == []
        assert [f["properties"]["mmsi"] for f in doc["features"]] == [TRANSIT_MMSI]
        cited = set(doc["features"][0]["properties"]["observation_source_rows"])
        source_rows = set(pq.read_table(pipeline.parquet, columns=["source_row"]).column(0))
        assert cited <= {int(r.as_py()) for r in source_rows}
        assert client.get("/api/v1/anomalies", params={"min_score": 0.95}).json()["features"] == []
        other = client.get("/api/v1/anomalies", params={"mmsi": ANCHORED_MMSIS[0]}).json()
        assert other["features"] == []


def test_api_and_dashboard_are_read_only_over_pipeline_artifacts(
    pipeline: PipelineRun, anomaly_export: Path
) -> None:
    before = sha256_tree(pipeline.root) | {"anomalies": compute_file_sha256(anomaly_export)}
    with serve_client(pipeline, anomaly_export) as client:
        page = client.get("/")
        assert page.status_code == 200
        assert "text/html" in page.headers["content-type"]
        for path in ("/api/v1/clusters", "/api/v1/anchorages", "/api/v1/anomalies"):
            assert client.get(path).status_code == 200
            assert client.post(path).status_code == 405
    after = sha256_tree(pipeline.root) | {"anomalies": compute_file_sha256(anomaly_export)}
    assert after == before
