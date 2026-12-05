"""Unit and latency tests for the W5-01 DuckDB analytical storage layer."""

from __future__ import annotations

import copy
import json
import statistics
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from aegismar.anomaly.rules import FACTOR_GROUPS
from aegismar.clustering.export import get_cluster_assignments_arrow_schema
from aegismar.ingestion.schema import get_canonical_arrow_schema
from aegismar.staypoint.analytics import DWELL_STAT_KEYS, LABEL_CANDIDATE_INFORMAL_WAITING_ZONE
from aegismar.storage import (
    ANOMALY_FACTOR_SCORE_KEYS,
    ANOMALY_METADATA_KEYS,
    ANOMALY_OBSERVED_KEYS,
    AegisMarDuckDB,
    load_strict_json,
    validate_vessel_anomaly_v1,
    write_geojson,
)
from aegismar.storage.duckdb_engine import (
    ANOMALY_FACTOR_GROUPS,
    VESSEL_ANOMALIES_SCHEMA,
    ContractValidationError,
    geometry_error,
)

T0 = datetime(2025, 1, 1, tzinfo=UTC)
MMSI_A = "003669999"  # leading zeros must survive
MMSI_B = "366000001"


# ------------------------------------------------------------------------------------ builders
def write_ais(path: Path, rows: list[tuple[int, str, datetime, float, float]]) -> Path:
    """Canonical cleaned AIS Parquet with ``(source_row, mmsi, ts, lat, lon)`` rows."""
    schema = get_canonical_arrow_schema()
    records = [
        {
            "source_row": src,
            "mmsi": mmsi,
            "timestamp_utc": ts,
            "latitude": lat,
            "longitude": lon,
            "sog": 0.1,
            "quality_flags": ["IMPLIED_SPEED_VIOLATION"] if src % 2 else [],
        }
        for src, mmsi, ts, lat, lon in rows
    ]
    pq.write_table(pa.Table.from_pylist(records, schema=schema), path)
    return path


def dwell(total: float) -> dict[str, float | None]:
    return {
        k: (total if k in ("total", "max", "mean", "median", "p90", "min") else None)
        for k in DWELL_STAT_KEYS
    }


def stay_feature(stay_id: str, mmsi: str, start: str, end: str, **over: Any) -> dict[str, Any]:
    props: dict[str, Any] = {
        "stay_id": stay_id,
        "mmsi": mmsi,
        "vessel_type": 70,
        "vessel_type_category": "cargo",
        "start_ts_utc": start,
        "end_ts_utc": end,
        "duration_s": 3600.0,
        "dwell_hours": 1.0,
        "max_internal_gap_s": 60.0,
        "num_points": 3,
        "centroid_lat": 33.7,
        "centroid_lon": -118.2,
        "max_anchor_displacement_m": 12.5,
        "near_study_boundary": False,
        "is_day_truncated": False,
        "first_source_row": 1,
        "last_source_row": 3,
        "classification": "ANCHORED_DESIGNATED",
        "analytics_label": "ANCHORED_DESIGNATED",
        "candidate_zone_id": None,
        "is_berthed": False,
        "min_berth_distance_m": 900.0,
        "nearest_berth_id": "B1",
        "primary_anchorage_zone": "Z1",
        "special_anchorage_overlay": None,
        "deep_draft_subzone": None,
        "overlapping_anchorage_zone": None,
        "all_matching_anchorages": ["Z1"],
        "berth_buffer_m": 75.0,
    }
    props.update(over)
    return {
        "type": "Feature",
        "id": stay_id,
        "properties": props,
        "geometry": {
            "type": "Point",
            "coordinates": [props["centroid_lon"], props["centroid_lat"]],
        },
    }


def square(lon: float, lat: float, d: float = 0.01) -> dict[str, Any]:
    ring = [[lon, lat], [lon + d, lat], [lon + d, lat + d], [lon, lat + d], [lon, lat]]
    return {"type": "Polygon", "coordinates": [ring]}


def designated_feature(
    zone_id: str, role: str, stays: int | None, flagged: int = 0
) -> dict[str, Any]:
    props: dict[str, Any] = {
        "zone_id": zone_id,
        "zone_name": f"Zone {zone_id}",
        "cfr_section": "110.214",
        "zone_group": "LA",
        "layer_role": "primary" if role == "primary_zone_totals" else "deep_draft_subzone",
        "primary_rank": 1 if role == "primary_zone_totals" else None,
        "metrics_role": role,
        "source_layer": "test",
        "flagged_stay_count": flagged,
        "flagged_unique_vessel_count": min(flagged, 1),
    }
    if role == "primary_zone_totals":
        assert stays is not None
        props.update(
            stay_count=stays,
            unique_vessel_count=min(stays, 2),
            per_stay_dwell_hours=dwell(float(stays)),
            per_vessel_dwell_hours=dwell(float(stays)),
            vessel_type_mix_by_mmsi={"cargo": 2},
            day_truncated_stays=0,
            near_boundary_stays=0,
        )
    else:
        props.update(
            stay_count=None,
            unique_vessel_count=None,
            per_stay_dwell_hours=None,
            per_vessel_dwell_hours=None,
            vessel_type_mix_by_mmsi=None,
        )
    return {"type": "Feature", "properties": props, "geometry": square(-118.2, 33.7)}


def designated_doc() -> dict[str, Any]:
    return {
        "type": "FeatureCollection",
        "metadata": {"artifact": "w4_02_designated_anchorages"},
        "features": [
            designated_feature("Z1", "primary_zone_totals", 3),
            designated_feature("Z2", "primary_zone_totals", 2),
            # Sub-zone inside Z1: its 3 flagged stays are already counted in Z1.
            designated_feature("Z1_DD", "flag_only_not_additive", None, flagged=3),
        ],
    }


def informal_doc() -> dict[str, Any]:
    props = {
        "candidate_zone_id": "INFORMAL_WZ_01",
        "label": LABEL_CANDIDATE_INFORMAL_WAITING_ZONE,
        "stay_count": 2,
        "unique_vessel_count": 2,
        "per_stay_dwell_hours": dwell(2.0),
        "per_vessel_dwell_hours": dwell(2.0),
        "vessel_type_mix_by_mmsi": {"cargo": 2},
        "centroid_lat": 33.6,
        "centroid_lon": -118.1,
        "day_truncated_stays": 0,
        "near_boundary_stays": 0,
        "stay_ids": ["A_0001", "B_0001"],
        "caveat": "unconfirmed",
    }
    return {
        "type": "FeatureCollection",
        "metadata": {"artifact": "w4_02_candidate_informal_waiting_zones"},
        "features": [
            {
                "type": "Feature",
                "id": "INFORMAL_WZ_01",
                "properties": props,
                "geometry": square(-118.1, 33.6),
            }
        ],
    }


def stay_doc() -> dict[str, Any]:
    return {
        "type": "FeatureCollection",
        "metadata": {"artifact": "w4_02_stay_points"},
        "features": [
            # +00:00 with microseconds, as written by StayPoint.to_dict().
            stay_feature(
                f"{MMSI_A}_0001",
                MMSI_A,
                "2025-01-01T00:00:00.000001+00:00",
                "2025-01-01T00:02:00+00:00",
            ),
            # A non-UTC offset is normalized to UTC: 05:40+05:30 == 00:10Z.
            stay_feature(
                f"{MMSI_B}_0001",
                MMSI_B,
                "2025-01-01T05:40:00+05:30",
                "2025-01-01T05:50:00+05:30",
                classification="STATIONARY_UNDESIGNATED",
                analytics_label=LABEL_CANDIDATE_INFORMAL_WAITING_ZONE,
                candidate_zone_id="INFORMAL_WZ_01",
                primary_anchorage_zone=None,
            ),
        ],
    }


def anomaly_feature(
    incident_id: str = f"INC-20250101-{MMSI_A}-001",
    mmsi: str = MMSI_A,
    rows: tuple[int, ...] = (1, 2, 3),
    score: float = 0.8,
    start: str = "2025-01-01T00:00:00Z",
    end: str = "2025-01-01T00:02:00Z",
) -> dict[str, Any]:
    contributions: dict[str, float | None] = dict.fromkeys(
        ANOMALY_FACTOR_SCORE_KEYS + ANOMALY_OBSERVED_KEYS
    )
    contributions["speed_discontinuity_score"] = score
    contributions["observed_max_abs_delta_sog_kt"] = 12.5
    return {
        "type": "Feature",
        "id": incident_id,
        "geometry": {"type": "LineString", "coordinates": [[-118.2, 33.7], [-118.19, 33.71]]},
        "properties": {
            "schema_version": "vessel_anomaly_v1",
            "incident_id": incident_id,
            "mmsi": mmsi,
            "vessel_name": "TEST VESSEL",
            "vessel_type": 70,
            "transceiver_class": "A",
            "start_timestamp_utc": start,
            "end_timestamp_utc": end,
            "observation_source_rows": list(rows),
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
                "average_reporting_interval_s": 60.0,
                "n_observations": len(rows),
                "n_windows": 1,
            },
        },
    }


def anomaly_doc(*features: dict[str, Any]) -> dict[str, Any]:
    metadata: dict[str, Any] = {key: f"test-{key}" for key in ANOMALY_METADATA_KEYS}
    metadata["input"] = {"path": "cleaned_ais.parquet"}
    metadata["git"] = {"commit": "abc"}
    return {
        "type": "FeatureCollection",
        "schema_version": "vessel_anomaly_v1",
        "metadata": metadata,
        "features": list(features) if features else [anomaly_feature()],
    }


@pytest.fixture
def ais_path(tmp_path: Path) -> Path:
    rows = [
        (1, MMSI_A, T0, 33.70, -118.20),
        (2, MMSI_A, T0 + timedelta(minutes=1), 33.701, -118.201),
        (3, MMSI_A, T0 + timedelta(minutes=2), 33.702, -118.202),
        (4, MMSI_A, T0 + timedelta(minutes=30), 33.75, -118.25),
        (5, MMSI_B, T0 + timedelta(minutes=10), 33.60, -118.10),
        (6, MMSI_B, T0 + timedelta(minutes=15), 33.601, -118.101),
        (7, MMSI_B, T0 + timedelta(minutes=20), 33.602, -118.102),
    ]
    return write_ais(tmp_path / "cleaned_ais.parquet", rows)


@pytest.fixture
def db(ais_path: Path) -> Any:
    with AegisMarDuckDB() as engine:
        engine.register_ais_parquet(ais_path)
        yield engine


def cluster_table(rows: list[tuple[int, str, int, str]]) -> Any:
    """Cluster assignments from ``(source_row, mmsi, cluster_id, point_role)``."""
    records = [
        {
            "source_row": src,
            "mmsi": mmsi,
            "timestamp_utc": T0 + timedelta(seconds=src),
            "latitude": 33.7 + 0.001 * (src % 5),
            "longitude": -118.2 + 0.001 * (src % 3),
            "cluster_id": cid,
            "point_role": role,
        }
        for src, mmsi, cid, role in rows
    ]
    return pa.Table.from_pylist(records, schema=get_cluster_assignments_arrow_schema())


CLUSTER_ROWS = [
    (1, MMSI_A, 0, "core"),
    (2, MMSI_A, 0, "core"),
    (3, MMSI_B, 0, "border"),
    (4, MMSI_A, 1, "core"),
    (5, MMSI_B, 1, "core"),
    (6, MMSI_A, -1, "noise"),
    (7, MMSI_B, -1, "noise"),
]


# ------------------------------------------------------------------------------------ lifecycle
def test_in_memory_lifecycle_and_context_manager() -> None:
    with AegisMarDuckDB() as engine:
        assert engine.database == ":memory:"
        assert not engine.closed
        assert engine.query("SELECT current_setting('TimeZone') AS tz") == [{"tz": "UTC"}]
    assert engine.closed
    engine.close()  # idempotent
    with pytest.raises(RuntimeError, match="closed"):
        engine.query("SELECT 1")
    with AegisMarDuckDB(":memory:") as other:
        assert other.layers() == []
    with pytest.raises(ValueError, match="read_only"):
        AegisMarDuckDB(read_only=True)


def test_no_extensions_are_autoloaded() -> None:
    with AegisMarDuckDB() as engine:
        settings = engine.query(
            "SELECT current_setting('autoinstall_known_extensions') AS i, "
            "current_setting('autoload_known_extensions') AS l"
        )[0]
        assert settings == {"i": False, "l": False}
        loaded = {
            r["extension_name"]
            for r in engine.query("SELECT extension_name FROM duckdb_extensions() WHERE loaded")
        }
        assert "spatial" not in loaded


def test_file_backed_database_persists_and_reopens_read_only(
    tmp_path: Path, ais_path: Path
) -> None:
    db_path = tmp_path / "aegismar.duckdb"
    with AegisMarDuckDB(db_path) as engine:
        engine.register_ais_parquet(ais_path)
        engine.load_designated_anchorages(designated_doc())
        engine.load_vessel_anomalies(None)
    assert db_path.is_file()
    with AegisMarDuckDB(db_path, read_only=True) as engine:
        assert engine.row_count("ais_observations") == 7
        assert engine.designated_anchorage_summary()["additive_stay_count"] == 5
        assert engine.layer_metadata("designated_anchorages") == {
            "artifact": "w4_02_designated_anchorages"
        }
        assert {r["layer"] for r in engine.layers()} == {
            "ais_observations",
            "designated_anchorages",
            "vessel_anomalies",
        }
        with pytest.raises(PermissionError):
            engine.load_vessel_anomalies(None)


# ------------------------------------------------------------------------------- ais Parquet
def test_parquet_view_types_and_mmsi_preservation(db: AegisMarDuckDB) -> None:
    types = db.column_types("ais_observations")
    assert types["mmsi"] == "VARCHAR"
    assert types["source_row"] == "BIGINT"
    assert types["timestamp_utc"] == "TIMESTAMP WITH TIME ZONE"
    assert types["quality_flags"] == "VARCHAR[]"
    views = db.query("SELECT view_name FROM duckdb_views() WHERE view_name = 'ais_observations'")
    assert len(views) == 1  # a view over read_parquet, not a copied table
    assert (
        db.query("SELECT COUNT(*) AS n FROM duckdb_tables() WHERE table_name = 'ais_observations'")[
            0
        ]["n"]
        == 0
    )
    mmsis = [r["mmsi"] for r in db.query("SELECT DISTINCT mmsi FROM ais_observations ORDER BY 1")]
    assert mmsis == [MMSI_A, MMSI_B]
    summary = db.ais_summary()
    assert summary["row_count"] == 7
    assert summary["unique_vessels"] == 2
    assert summary["first_timestamp_utc"] == "2025-01-01T00:00:00+00:00"
    assert summary["flagged_rows"] == 4
    top = db.vessel_activity(limit=1)
    assert top[0]["mmsi"] == MMSI_A and top[0]["ping_count"] == 4


def test_parquet_multiple_files_and_schema_rejection(tmp_path: Path, ais_path: Path) -> None:
    second = write_ais(
        tmp_path / "day2.parquet", [(1, MMSI_B, T0 + timedelta(days=1), 33.0, -118.0)]
    )
    bad_path = tmp_path / "bad.parquet"
    table = pa.table(
        {
            "source_row": pa.array([1], pa.int64()),
            "mmsi": pa.array([3669999], pa.int64()),  # integer MMSI loses leading zeros
            "timestamp_utc": pa.array([datetime(2025, 1, 1)], pa.timestamp("us")),  # naive
        }
    )
    pq.write_table(table, bad_path)
    with AegisMarDuckDB() as engine:
        assert engine.register_ais_parquet([ais_path, second]) == 8
        with pytest.raises(ContractValidationError) as info:
            engine.register_ais_parquet(bad_path)
        text = str(info.value)
        assert "'mmsi' has type int64" in text and "missing column 'latitude'" in text
        assert "'timestamp_utc' has type timestamp[us]" in text
        with pytest.raises(FileNotFoundError):
            engine.register_ais_parquet(tmp_path / "missing.parquet")
        with pytest.raises(ValueError, match="at least one"):
            engine.register_ais_parquet([])


def test_timestamptz_normalization_across_sources(db: AegisMarDuckDB) -> None:
    db.load_stay_points(stay_doc())
    db.load_vessel_anomalies(anomaly_doc())
    types = db.column_types("stay_points")
    assert types["start_ts_utc"] == "TIMESTAMP WITH TIME ZONE"
    assert db.column_types("vessel_anomalies")["start_timestamp_utc"] == "TIMESTAMP WITH TIME ZONE"
    row = db.query(
        f"""
        SELECT
          (SELECT timestamp_utc FROM ais_observations WHERE source_row = 1) AS parquet_ts,
          (SELECT start_ts_utc FROM stay_points WHERE mmsi = '{MMSI_A}') AS stay_ts,
          (SELECT start_ts_utc FROM stay_points WHERE mmsi = '{MMSI_B}') AS offset_ts,
          (SELECT start_timestamp_utc FROM vessel_anomalies) AS anomaly_ts
        """
    )[0]
    assert row["parquet_ts"] == T0
    assert row["anomaly_ts"] == T0
    assert row["stay_ts"] == T0 + timedelta(microseconds=1)
    assert row["offset_ts"] == T0 + timedelta(minutes=10)


# ------------------------------------------------------------------------------- joins
def test_stay_points_join_observations_by_mmsi_and_time_window(db: AegisMarDuckDB) -> None:
    db.load_stay_points(stay_doc())
    counts = {r["stay_id"]: r["observed_rows"] for r in db.stay_point_observation_counts()}
    # MMSI_A stay starts 1 us after row 1, so rows 2 and 3 fall inside; row 4 is later.
    assert counts[f"{MMSI_A}_0001"] == 2
    # MMSI_B stay is 00:10-00:20Z (given as +05:30): rows 5, 6, 7.
    assert counts[f"{MMSI_B}_0001"] == 3


def test_anomaly_unnest_join_on_mmsi_and_source_row(db: AegisMarDuckDB) -> None:
    db.load_vessel_anomalies(
        anomaly_doc(
            anomaly_feature(rows=(1, 2, 3)),
            # Row 5 exists but belongs to MMSI_B, so (MMSI_A, 5) must not match; row 99 is absent.
            anomaly_feature(
                incident_id=f"INC-20250101-{MMSI_A}-002",
                rows=(4, 5, 99),
                start="2025-01-01T00:29:00Z",
                end="2025-01-01T00:31:00Z",
            ),
        )
    )
    exploded = db.query(
        "SELECT incident_id, source_row FROM vessel_anomaly_observations ORDER BY 1, 2"
    )
    assert [r["source_row"] for r in exploded] == [1, 2, 3, 4, 5, 99]
    audit = db.anomaly_observation_audit()
    assert audit["exploded_rows"] == 6
    assert audit["matched_rows"] == 4
    assert audit["unmatched_rows"] == 2
    assert [(r["mmsi"], r["source_row"]) for r in audit["unmatched_examples"]] == [
        (MMSI_A, 5),
        (MMSI_A, 99),
    ]
    assert audit["out_of_span_rows"] == 0


def test_anomaly_audit_flags_rows_outside_incident_span(db: AegisMarDuckDB) -> None:
    # Row 4 is at 00:30, far outside 00:00-00:02 (beyond the 1 s truncation tolerance).
    db.load_vessel_anomalies(anomaly_doc(anomaly_feature(rows=(1, 2, 3, 4))))
    assert db.anomaly_observation_audit()["out_of_span_rows"] == 1


def test_queries_require_registered_relations() -> None:
    with AegisMarDuckDB() as engine:
        with pytest.raises(LookupError, match="ais_observations"):
            engine.ais_summary()
        engine.load_vessel_anomalies(None)
        with pytest.raises(LookupError, match="ais_observations"):
            engine.anomaly_observation_audit()


# ---------------------------------------------------------------------- additive anchorages
def test_flag_only_subzones_are_not_double_counted(db: AegisMarDuckDB) -> None:
    db.load_designated_anchorages(designated_doc())
    db.load_stay_points(stay_doc())
    summary = db.designated_anchorage_summary()
    assert summary["primary_zone_count"] == 2
    assert summary["flag_only_zone_count"] == 1
    assert summary["additive_stay_count"] == 5  # Z1 (3) + Z2 (2); Z1_DD's 3 flags excluded
    assert summary["additive_dwell_hours"] == pytest.approx(5.0)
    assert [z["zone_id"] for z in summary["zones"]] == ["Z1", "Z2"]
    assert summary["flag_only_zones"] == [
        {
            "zone_id": "Z1_DD",
            "zone_name": "Zone Z1_DD",
            "layer_role": "deep_draft_subzone",
            "flagged_stay_count": 3,
            "flagged_unique_vessel_count": 1,
        }
    ]
    assert summary["designated_stays_in_stay_points"] == 1
    assert summary["unique_vessels_designated"] == 1


def test_designated_summary_without_stay_points() -> None:
    with AegisMarDuckDB() as engine:
        engine.load_designated_anchorages(designated_doc())
        summary = engine.designated_anchorage_summary()
        assert summary["unique_vessels_designated"] is None


def test_stay_and_informal_summaries(db: AegisMarDuckDB) -> None:
    db.load_stay_points(stay_doc())
    db.load_candidate_informal_zones(informal_doc())
    stays = db.stay_point_summary()
    assert stays["stay_count"] == 2
    assert stays["total_dwell_hours"] == pytest.approx(2.0)
    assert stays["by_analytics_label"][LABEL_CANDIDATE_INFORMAL_WAITING_ZONE]["stay_count"] == 1
    assert stays["by_classification"]["ANCHORED_DESIGNATED"] == {
        "stay_count": 1,
        "unique_vessels": 1,
    }
    zones = db.informal_zone_summary()
    assert zones["zone_count"] == 1 and zones["stay_count"] == 2


def test_load_anchorage_outputs_from_directory(tmp_path: Path) -> None:
    for name, doc in (
        ("stay_points.geojson", stay_doc()),
        ("designated_anchorages.geojson", designated_doc()),
        ("candidate_informal_zones.geojson", informal_doc()),
    ):
        (tmp_path / name).write_text(json.dumps(doc), encoding="utf-8")
    with AegisMarDuckDB() as engine:
        assert engine.load_anchorage_outputs(tmp_path) == {
            "stay_points": 2,
            "designated_anchorages": 3,
            "candidate_informal_zones": 1,
        }
        with pytest.raises(FileNotFoundError):
            engine.load_stay_points(tmp_path / "missing.geojson")


# ------------------------------------------------------------------- layer validation errors
def _mutate(doc: dict[str, Any], fn: Callable[[dict[str, Any]], None]) -> dict[str, Any]:
    out = copy.deepcopy(doc)
    fn(out)
    return out


def _set_prop(index: int, key: str, value: Any) -> Callable[[dict[str, Any]], None]:
    def fn(doc: dict[str, Any]) -> None:
        doc["features"][index]["properties"][key] = value

    return fn


def _del_prop(index: int, key: str) -> Callable[[dict[str, Any]], None]:
    def fn(doc: dict[str, Any]) -> None:
        del doc["features"][index]["properties"][key]

    return fn


@pytest.mark.parametrize(
    ("mutation", "message"),
    [
        (_set_prop(0, "classification", "MOORED"), "invalid values for ['classification']"),
        (_set_prop(0, "mmsi", "12345"), "invalid values for ['mmsi']"),
        (_set_prop(0, "start_ts_utc", "2025-01-01T00:00:00"), "start_ts_utc"),  # naive
        (_set_prop(0, "end_ts_utc", "2024-12-31T00:00:00+00:00"), "start_ts_utc after end_ts_utc"),
        (_del_prop(0, "dwell_hours"), "missing properties ['dwell_hours']"),
        (_set_prop(1, "stay_id", f"{MMSI_A}_0001"), "duplicate stay_id"),
        (_set_prop(0, "candidate_zone_id", "INFORMAL_WZ_01"), "candidate_zone_id must be set iff"),
        (
            lambda d: d["features"][0].update(geometry={"type": "Point", "coordinates": [200, 0]}),
            "invalid Point coordinates",
        ),
        (lambda d: d["features"].append({"type": "Nope"}), "must be a Feature"),
    ],
)
def test_stay_point_validation_fails_closed(
    mutation: Callable[[dict[str, Any]], None], message: str
) -> None:
    with AegisMarDuckDB() as engine:
        with pytest.raises(ContractValidationError) as info:
            engine.load_stay_points(_mutate(stay_doc(), mutation))
        assert message in str(info.value)
        assert not engine.has_relation("stay_points")


@pytest.mark.parametrize(
    ("mutation", "message"),
    [
        (
            _set_prop(2, "stay_count", 3),
            "(flag_only_not_additive): invalid values for ['stay_count']",
        ),
        (
            _set_prop(0, "stay_count", None),
            "(primary_zone_totals): invalid values for ['stay_count']",
        ),
        (_set_prop(0, "metrics_role", "other"), "invalid values for ['metrics_role']"),
        (_set_prop(1, "zone_id", "Z1"), "duplicate zone_id Z1"),
        (
            _set_prop(0, "per_stay_dwell_hours", {"total": 1.0}),
            "invalid values for ['per_stay_dwell_hours']",
        ),
        (
            lambda d: d["features"][0]["geometry"]["coordinates"][0].pop(),  # unclosed ring
            "invalid Polygon coordinates",
        ),
    ],
)
def test_designated_validation_fails_closed(
    mutation: Callable[[dict[str, Any]], None], message: str
) -> None:
    with AegisMarDuckDB() as engine, pytest.raises(ContractValidationError) as info:
        engine.load_designated_anchorages(_mutate(designated_doc(), mutation))
    assert message in str(info.value)


@pytest.mark.parametrize(
    ("mutation", "message"),
    [
        (_set_prop(0, "stay_ids", ["only_one"]), "stay_ids length does not match stay_count"),
        (_set_prop(0, "label", "OTHER"), "invalid values for ['label']"),
        (lambda d: d["features"][0].update(id="WRONG"), "feature id must equal candidate_zone_id"),
        (
            lambda d: d["features"].append(copy.deepcopy(d["features"][0])),
            "duplicate candidate_zone_id",
        ),
    ],
)
def test_informal_validation_fails_closed(
    mutation: Callable[[dict[str, Any]], None], message: str
) -> None:
    with AegisMarDuckDB() as engine, pytest.raises(ContractValidationError) as info:
        engine.load_candidate_informal_zones(_mutate(informal_doc(), mutation))
    assert message in str(info.value)


def test_nan_and_infinity_rejected_for_files_and_mappings(tmp_path: Path) -> None:
    text = json.dumps(stay_doc()).replace('"dwell_hours": 1.0', '"dwell_hours": NaN', 1)
    path = tmp_path / "stay_points.geojson"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ValueError, match="non-finite"):
        load_strict_json(path)
    with AegisMarDuckDB() as engine:
        with pytest.raises(ContractValidationError, match="NaN"):
            engine.load_stay_points(path)
        doc = _mutate(stay_doc(), _set_prop(0, "dwell_hours", float("inf")))
        with pytest.raises(ContractValidationError, match="non-finite number at"):
            engine.load_stay_points(doc)
        with pytest.raises(ContractValidationError, match="FeatureCollection"):
            engine.load_stay_points({"type": "Feature"})
        with pytest.raises(ContractValidationError, match="not JSON-serializable"):
            engine.load_stay_points({"type": "FeatureCollection", "features": [object()]})


def test_geometry_error_covers_all_types() -> None:
    allowed = frozenset({"Point", "LineString", "Polygon", "MultiPolygon"})
    poly = square(0.0, 0.0)
    assert geometry_error(poly, allowed) is None
    assert (
        geometry_error({"type": "MultiPolygon", "coordinates": [poly["coordinates"]]}, allowed)
        is None
    )
    assert geometry_error({"type": "MultiPolygon", "coordinates": []}, allowed) is not None
    assert geometry_error({"type": "LineString", "coordinates": [[0, 0]]}, allowed) is not None
    assert geometry_error({"type": "Point", "coordinates": [0, 91]}, allowed) is not None
    assert geometry_error({"type": "Point", "coordinates": [True, 0]}, allowed) is not None
    assert geometry_error("nope", allowed) == "geometry must be an object"
    assert "not allowed" in str(geometry_error({"type": "Polygon"}, frozenset({"Point"})))


# ------------------------------------------------------------------------------------ clusters
def test_cluster_noise_excluded_from_clusters(db: AegisMarDuckDB) -> None:
    assert db.register_cluster_assignments(cluster_table(CLUSTER_ROWS)) == 7
    ids = [r["cluster_id"] for r in db.query("SELECT cluster_id FROM clusters ORDER BY 1")]
    assert ids == [0, 1]
    summary = db.cluster_summary()
    assert summary["cluster_count"] == 2
    assert summary["noise_points"] == 2
    assert summary["clustered_points"] == 5
    largest = summary["largest_clusters"][0]
    assert largest["cluster_id"] == 0
    assert largest["point_count"] == 3
    assert largest["core_point_count"] == 2 and largest["border_point_count"] == 1
    assert largest["unique_vessel_count"] == 2
    assert 33.7 <= largest["centroid_lat"] <= 33.705


def test_cluster_assignments_from_parquet(tmp_path: Path) -> None:
    path = tmp_path / "cluster_assignments.parquet"
    pq.write_table(cluster_table(CLUSTER_ROWS), path)
    with AegisMarDuckDB() as engine:
        assert engine.register_cluster_assignments(path) == 7
        assert engine.query(
            "SELECT view_name FROM duckdb_views() WHERE view_name = 'cluster_assignments'"
        )
        assert engine.cluster_summary()["cluster_count"] == 2


@pytest.mark.parametrize(
    ("rows", "message"),
    [
        ([(1, MMSI_A, -1, "core")], "noise_mismatch"),
        ([(1, MMSI_A, 0, "noise")], "noise_mismatch"),
        ([(1, MMSI_A, -2, "noise")], "bad_cluster_id"),
        ([(1, MMSI_A, 0, "edge")], "bad_role"),
    ],
)
def test_cluster_assignment_validation(rows: list[tuple[int, str, int, str]], message: str) -> None:
    with AegisMarDuckDB() as engine:
        with pytest.raises(ContractValidationError, match=message):
            engine.register_cluster_assignments(cluster_table(rows))
        assert not engine.has_relation("cluster_assignments")


def test_cluster_arrow_schema_mismatch() -> None:
    with AegisMarDuckDB() as engine, pytest.raises(ContractValidationError, match="cluster_id"):
        engine.register_cluster_assignments(pa.table({"cluster_id": pa.array([1], pa.int32())}))


# ---------------------------------------------------------------------------- anomalies
def test_anomalies_absent_gives_empty_fixed_schema(tmp_path: Path) -> None:
    with AegisMarDuckDB() as engine:
        assert engine.load_vessel_anomalies(None) == 0
        assert engine.row_count("vessel_anomalies") == 0
        types = engine.column_types("vessel_anomalies")
        assert list(types) == VESSEL_ANOMALIES_SCHEMA.names
        assert types["observation_source_rows"] == "BIGINT[]"
        assert engine.row_count("vessel_anomaly_observations") == 0
        assert engine.load_vessel_anomalies(tmp_path / "not_there.geojson") == 0
        summary = engine.anomaly_summary()
        assert summary["incident_count"] == 0 and summary["available"] is False
        empty = engine.anomalies_geojson()
        assert empty["features"] == []
        assert empty["schema_version"] == "vessel_anomaly_v1"
        assert empty["metadata"]["anomaly_layer_available"] is False


def test_valid_anomalies_load_from_file(tmp_path: Path) -> None:
    doc = anomaly_doc(
        anomaly_feature(),
        anomaly_feature(
            incident_id=f"INC-20250101-{MMSI_B}-001", mmsi=MMSI_B, rows=(5,), score=0.4
        ),
    )
    doc["features"][1]["geometry"] = {"type": "Point", "coordinates": [-118.1, 33.6]}
    path = tmp_path / "vessel_anomaly_v1.geojson"
    path.write_text(json.dumps(doc), encoding="utf-8")
    assert validate_vessel_anomaly_v1(doc) == []
    with AegisMarDuckDB() as engine:
        assert engine.load_vessel_anomalies(path) == 2
        row = engine.query(
            "SELECT mmsi, anomaly_score, n_observations, "
            "struct_extract(factor_contributions, 'speed_discontinuity_score') AS s "
            "FROM vessel_anomalies ORDER BY incident_id"
        )[0]
        assert row == {"mmsi": MMSI_A, "anomaly_score": 0.8, "n_observations": 3, "s": 0.8}
        summary = engine.anomaly_summary()
        assert summary["incident_count"] == 2
        assert summary["vessel_count"] == 2
        assert summary["by_primary_factor"] == {"SPEED_DISCONTINUITY": 2}
        assert summary["available"] is True


def _set_anomaly(key: str, value: Any) -> Callable[[dict[str, Any]], None]:
    return _set_prop(0, key, value)


def _set_dq(key: str, value: Any) -> Callable[[dict[str, Any]], None]:
    def fn(doc: dict[str, Any]) -> None:
        doc["features"][0]["properties"]["data_quality_context"][key] = value

    return fn


def _set_contrib(key: str, value: Any) -> Callable[[dict[str, Any]], None]:
    def fn(doc: dict[str, Any]) -> None:
        doc["features"][0]["properties"]["factor_contributions"][key] = value

    return fn


def _duplicate_incident(doc: dict[str, Any]) -> None:
    doc["features"].append(copy.deepcopy(doc["features"][0]))


@pytest.mark.parametrize(
    ("mutation", "message"),
    [
        (_set_anomaly("anomaly_score", 1.5), "anomaly_score must be a number in [0, 1]"),
        (_set_anomaly("anomaly_score", True), "anomaly_score must be a number in [0, 1]"),
        (_set_dq("n_observations", 4), "n_observations does not match"),
        (_duplicate_incident, "duplicate incident_id"),
        (_set_anomaly("mmsi", "12345678X"), "mmsi must be a 9-digit string"),
        (_set_anomaly("incident_id", "INC-1"), "bad incident_id"),
        (lambda d: d["features"][0].update(id="other"), "feature id must equal incident_id"),
        (
            _set_anomaly("start_timestamp_utc", "2025-01-01T00:00:00+00:00"),
            "must be ISO 8601 UTC with Z",
        ),
        (_set_anomaly("start_timestamp_utc", "2025-01-01T01:00:00Z"), "start after end"),
        (_set_anomaly("observation_source_rows", []), "non-empty integer list"),
        (_set_anomaly("observation_source_rows", [1, "2", 3]), "non-empty integer list"),
        (_set_anomaly("model_id", "other"), "model_id/model_version invalid"),
        (_set_anomaly("score_semantics", "probability"), "score_semantics must be"),
        (_set_anomaly("primary_factor", "MAGIC"), "primary_factor must be one of"),
        (_set_anomaly("motion_state", "drifting"), "motion_state invalid"),
        (_set_anomaly("vessel_type", "cargo"), "vessel_type must be an integer or null"),
        (_set_anomaly("vessel_name", 5), "vessel_name must be a string or null"),
        (_set_anomaly("transceiver_class", 5), "transceiver_class must be a string or null"),
        (_set_contrib("speed_discontinuity_score", None), "primary factor has no score"),
        (_set_contrib("course_change_score", 2.0), "course_change_score outside [0, 1]"),
        (_set_contrib("observed_tortuosity", "x"), "must be a number or null"),
        (_set_contrib("extra", 1.0), "factor_contributions keys invalid"),
        (_set_dq("extra", 1), "data_quality_context keys invalid"),
        (_set_dq("n_windows", 0), "n_windows must be a positive integer"),
        (_set_dq("missing_heading_count", -1), "missing_heading_count must be"),
        (_set_dq("average_reporting_interval_s", -5.0), "average_reporting_interval_s"),
        (_set_dq("quality_flags_present", [1]), "quality_flags_present must be"),
        (_del_prop(0, "motion_state"), "missing properties ['motion_state']"),
        (lambda d: d.update(schema_version="vessel_anomaly_v2"), "schema_version must be"),
        (_set_anomaly("schema_version", "v0"), "schema_version must be"),
        (lambda d: d["metadata"].pop("freeze_commit"), "metadata missing keys ['freeze_commit']"),
        (lambda d: d.update(metadata=[]), "metadata must be an object"),
        (
            lambda d: d["features"][0].update(
                geometry={"type": "LineString", "coordinates": [[0, 0]]}
            ),
            "invalid LineString coordinates",
        ),
        (
            lambda d: d["features"][0].update(geometry=square(0.0, 0.0)),
            "geometry type 'Polygon' not allowed",
        ),
        (lambda d: d["features"].append("x"), "must be a Feature"),
        (
            lambda d: d["features"].append({"type": "Feature", "properties": 1}),
            "properties must be an object",
        ),
    ],
)
def test_invalid_anomaly_payloads_fail_closed(
    mutation: Callable[[dict[str, Any]], None], message: str
) -> None:
    doc = _mutate(anomaly_doc(), mutation)
    assert any(message in e for e in validate_vessel_anomaly_v1(doc)), validate_vessel_anomaly_v1(
        doc
    )
    with AegisMarDuckDB() as engine:
        with pytest.raises(ValueError, match="vessel_anomalies"):
            engine.load_vessel_anomalies(doc)
        assert not engine.has_relation("vessel_anomalies")


def test_invalid_anomaly_reload_keeps_previous_layer() -> None:
    with AegisMarDuckDB() as engine:
        engine.load_vessel_anomalies(anomaly_doc())
        with pytest.raises(ContractValidationError):
            engine.load_vessel_anomalies(_mutate(anomaly_doc(), _set_anomaly("anomaly_score", 9.0)))
        assert engine.row_count("vessel_anomalies") == 1


def test_anomaly_nan_file_rejected(tmp_path: Path) -> None:
    text = json.dumps(anomaly_doc()).replace('"anomaly_score": 0.8', '"anomaly_score": NaN')
    path = tmp_path / "vessel_anomaly_v1.geojson"
    path.write_text(text, encoding="utf-8")
    with AegisMarDuckDB() as engine, pytest.raises(ValueError, match="non-finite"):
        engine.load_vessel_anomalies(path)
    doc = _mutate(anomaly_doc(), _set_contrib("observed_tortuosity", float("nan")))
    assert any("non-finite number" in e for e in validate_vessel_anomaly_v1(doc))


def test_validator_top_level_shapes() -> None:
    assert validate_vessel_anomaly_v1([]) == ["top level must be a GeoJSON FeatureCollection"]
    errors = validate_vessel_anomaly_v1(
        {
            "type": "FeatureCollection",
            "schema_version": "vessel_anomaly_v1",
            "metadata": {},
            "features": {},
        }
    )
    assert "features must be a list" in errors


def test_pinned_factor_groups_match_track_b_rules() -> None:
    """The consumer-side contract must track the R1 factor groups (ADR-010 drift guard)."""
    assert ANOMALY_FACTOR_GROUPS == FACTOR_GROUPS


# ------------------------------------------------------------------------------ GeoJSON output
def _assert_feature_collection(doc: dict[str, Any]) -> None:
    assert doc["type"] == "FeatureCollection"
    assert isinstance(doc["features"], list)
    json.dumps(doc, allow_nan=False)  # strict JSON
    for feat in doc["features"]:
        assert feat["type"] == "Feature"
        assert isinstance(feat["properties"], dict)
        allowed = frozenset({"Point", "LineString", "Polygon", "MultiPolygon"})
        assert geometry_error(feat["geometry"], allowed) is None


def test_clusters_geojson_hull_and_centroid(db: AegisMarDuckDB) -> None:
    db.register_cluster_assignments(cluster_table(CLUSTER_ROWS))
    hull = db.clusters_geojson()
    _assert_feature_collection(hull)
    assert [f["id"] for f in hull["features"]] == [0, 1]
    assert hull["features"][0]["geometry"]["type"] == "Polygon"
    assert hull["features"][1]["geometry"]["type"] == "LineString"
    assert hull["metadata"]["noise_points"] == 2
    assert hull["metadata"]["cluster_count"] == 2
    assert hull["features"][0]["properties"]["start_ts_utc"] == "2025-01-01T00:00:01+00:00"
    centroid = db.clusters_geojson(hull=False)
    _assert_feature_collection(centroid)
    assert {f["geometry"]["type"] for f in centroid["features"]} == {"Point"}
    assert centroid["metadata"]["geometry_mode"] == "centroid"


def test_anchorage_geojson_outputs(db: AegisMarDuckDB) -> None:
    db.load_designated_anchorages(designated_doc())
    db.load_candidate_informal_zones(informal_doc())
    db.load_stay_points(stay_doc())
    designated = db.designated_anchorages_geojson()
    _assert_feature_collection(designated)
    assert [f["id"] for f in designated["features"]] == ["Z1", "Z1_DD", "Z2"]
    assert designated["metadata"]["source_metadata"] == {"artifact": "w4_02_designated_anchorages"}
    assert designated["features"][1]["properties"]["stay_count"] is None
    informal = db.candidate_informal_zones_geojson()
    _assert_feature_collection(informal)
    combined = db.anchorages_geojson()
    _assert_feature_collection(combined)
    assert [f["properties"]["layer"] for f in combined["features"]] == [
        "designated_anchorage",
        "designated_anchorage",
        "designated_anchorage",
        "candidate_informal_zone",
    ]
    stays = db.stay_points_geojson()
    _assert_feature_collection(stays)
    # Properties round-trip unchanged (original +05:30 string kept for the API).
    assert stays["features"][1]["properties"]["start_ts_utc"] == "2025-01-01T05:40:00+05:30"


def test_anomalies_geojson_round_trips_and_filters(db: AegisMarDuckDB) -> None:
    source = anomaly_doc(
        anomaly_feature(),
        anomaly_feature(
            incident_id=f"INC-20250101-{MMSI_B}-001", mmsi=MMSI_B, rows=(5,), score=0.3
        ),
    )
    db.load_vessel_anomalies(source)
    out = db.anomalies_geojson()
    _assert_feature_collection(out)
    assert validate_vessel_anomaly_v1(out) == []
    assert out["features"][0] == source["features"][0]
    assert out["metadata"]["anomaly_layer_available"] is True
    assert out["metadata"]["experiment_id"] == "test-experiment_id"
    high = db.anomalies_geojson(min_score=0.5)
    assert [f["properties"]["mmsi"] for f in high["features"]] == [MMSI_A]
    only_b = db.anomalies_geojson(mmsi=MMSI_B)
    assert [f["id"] for f in only_b["features"]] == [f"INC-20250101-{MMSI_B}-001"]
    assert only_b["metadata"]["served_by"]["filters"] == {"min_score": None, "mmsi": MMSI_B}


def test_write_geojson_refuses_overwrite(tmp_path: Path) -> None:
    doc = {"type": "FeatureCollection", "features": []}
    path = write_geojson(doc, tmp_path / "out" / "layer.geojson")
    assert json.loads(path.read_text(encoding="utf-8")) == doc
    with pytest.raises(FileExistsError):
        write_geojson(doc, path)
    write_geojson({"type": "FeatureCollection", "features": [], "x": 1}, path, overwrite=True)
    assert json.loads(path.read_text(encoding="utf-8"))["x"] == 1
    with pytest.raises(ValueError):
        write_geojson({"bad": float("nan")}, tmp_path / "nan.geojson")
    assert not (tmp_path / "nan.geojson").exists()


# ------------------------------------------------------------------------------------- latency
LATENCY_ROWS = 120_000
LATENCY_BUDGET_MS = 50.0


def test_analytical_query_latency_over_100k_rows(tmp_path: Path) -> None:
    """W5-01 acceptance: aggregations over >= 100k records run well under 50 ms (median)."""
    n = LATENCY_ROWS
    rng = np.random.default_rng(7)
    vessels = np.array([f"{366000000 + i:09d}" for i in range(400)])
    vessel_idx = rng.integers(0, len(vessels), n)
    ts = [T0 + timedelta(milliseconds=700 * i) for i in range(n)]
    schema = get_canonical_arrow_schema()
    columns: dict[str, Any] = {name: pa.nulls(n, schema.field(name).type) for name in schema.names}
    columns.update(
        source_row=pa.array(np.arange(1, n + 1), pa.int64()),
        mmsi=pa.array(vessels[vessel_idx], pa.string()),
        timestamp_utc=pa.array(ts, pa.timestamp("us", tz="UTC")),
        latitude=pa.array(33.5 + rng.random(n) * 0.4, pa.float64()),
        longitude=pa.array(-118.4 + rng.random(n) * 0.4, pa.float64()),
        sog=pa.array(rng.random(n).astype(np.float32) * 15, pa.float32()),
        quality_flags=pa.array(
            [[] if i % 3 else ["FLAG"] for i in range(n)], pa.list_(pa.string())
        ),
    )
    ais = tmp_path / "ais_100k.parquet"
    pq.write_table(pa.table(columns, schema=schema), ais)

    cluster_ids = np.where(rng.random(n) < 0.05, -1, rng.integers(0, 250, n))
    clusters = pa.table(
        {
            "source_row": columns["source_row"],
            "mmsi": columns["mmsi"],
            "timestamp_utc": columns["timestamp_utc"],
            "latitude": columns["latitude"],
            "longitude": columns["longitude"],
            "cluster_id": pa.array(cluster_ids, pa.int64()),
            "point_role": pa.array(np.where(cluster_ids == -1, "noise", "core"), pa.string()),
        },
        schema=get_cluster_assignments_arrow_schema(),
    )
    clusters_path = tmp_path / "clusters_100k.parquet"
    pq.write_table(clusters, clusters_path)

    with AegisMarDuckDB() as engine:
        assert engine.register_ais_parquet(ais) == n
        assert engine.register_cluster_assignments(clusters_path) == n
        queries: dict[str, Callable[[], Any]] = {
            "ais_summary": engine.ais_summary,
            "vessel_activity": lambda: engine.vessel_activity(limit=20),
            "cluster_summary": lambda: engine.cluster_summary(limit=20),
        }
        timings: dict[str, float] = {}
        for name, run in queries.items():
            run()  # warm-up (Parquet metadata, plan)
            samples = []
            for _ in range(15):
                start = time.perf_counter()
                run()
                samples.append((time.perf_counter() - start) * 1000.0)
            timings[name] = statistics.median(samples)
        print(
            f"\nW5-01 latency over {n} rows (median of 15, ms): "
            + ", ".join(f"{k}={v:.2f}" for k, v in timings.items())
        )
        assert engine.cluster_summary()["noise_points"] == int((cluster_ids == -1).sum())
        for name, ms in timings.items():
            assert ms < LATENCY_BUDGET_MS, f"{name} took {ms:.2f} ms"
