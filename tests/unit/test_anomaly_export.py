"""Unit tests for the ``vessel_anomaly_v1`` incident export (ML-05)."""

from __future__ import annotations

import copy
import json
import math
from datetime import UTC, datetime, timedelta
from typing import Any

import numpy as np
import pyarrow as pa
import pytest

from aegismar.anomaly.evaluation import merge_incidents
from aegismar.anomaly.export import (
    FACTOR_SCORE_KEYS,
    MODEL_ID,
    OBSERVED_KEYS,
    SCHEMA_VERSION,
    SCORE_SEMANTICS,
    build_incident_features,
    feature_collection,
    group_incidents,
    validate_vessel_anomaly_v1,
)
from aegismar.anomaly.features import destination_point, extract_features
from aegismar.anomaly.rules import FACTOR_NAMES
from aegismar.ingestion.cleaner import process_and_clean_observations
from aegismar.ingestion.storage import canonical_pings_to_arrow_table

T0 = datetime(2025, 1, 1, tzinfo=UTC)
NM = 1852.0
MOVER = "366000060"
MOORED = "366000061"


def _rows(
    mmsi: str, n: int, dt_s: float, sog: float, cog: float, **kw: Any
) -> list[dict[str, Any]]:
    lat, lon = kw.get("lat0", 33.7), kw.get("lon0", -118.25)
    out: list[dict[str, Any]] = []
    for k in range(n):
        if k and sog > 0:
            la, lo = destination_point(
                np.array([lat]),
                np.array([lon]),
                np.array([cog]),
                np.array([sog * dt_s / 3600 * NM]),
            )
            lat, lon = float(la[0]), float(lo[0])
        out.append(
            {
                "mmsi": mmsi,
                "timestamp_utc": T0 + timedelta(seconds=k * dt_s),
                "latitude": lat,
                "longitude": lon,
                "sog": sog,
                "cog": cog if sog > 0 else None,
                "heading": kw.get("heading"),
                "nav_status": 0,
                "vessel_type": kw.get("vessel_type", 70),
                "vessel_name": kw.get("name"),
                "transceiver_class": kw.get("cls", "A"),
            }
        )
    return out


def _day() -> tuple[pa.Table, pa.Table]:
    rows = _rows(MOVER, 120, 60.0, 10.0, 45.0, heading=45.0, name="TEST MOVER")
    rows += _rows(MOORED, 60, 120.0, 0.0, 0.0, cls="B", vessel_type=37, lat0=33.75)
    pings, _ = process_and_clean_observations(rows)
    table = canonical_pings_to_arrow_table(pings)
    return table, extract_features(table, outages=[]).windows


def _scores(windows: pa.Table, alert: list[int]) -> tuple[Any, list[str | None], dict[str, Any]]:
    """Composite 0.5 everywhere, 0.99 on ``alert``; SPEED_DISCONTINUITY is the alerted factor."""
    n = windows.num_rows
    composite = np.full(n, 0.5)
    composite[alert] = 0.99
    groups = {name: np.full(n, np.nan) for name in FACTOR_NAMES}
    groups["SPEED_DISCONTINUITY"] = composite.copy()
    groups["REPORTING_GAP"] = np.full(n, 0.2)
    return composite, ["SPEED_DISCONTINUITY"] * n, groups


def _export(table: pa.Table, windows: pa.Table, alert: list[int]) -> dict[str, Any]:
    composite, primary, groups = _scores(windows, alert)
    feats = build_incident_features(table, windows, composite, primary, groups, 0.97, "test-v1")
    return feature_collection(feats, {"day": "2025-01-01"})


# ======================================================================= incident merging
def test_group_incidents_matches_ml03_merge_rule() -> None:
    starts = [0.0, 600.0, 1200.0, 5000.0, 6800.0, 5000.0]
    ends = [1800.0, 2400.0, 3000.0, 6800.0, 8600.0, 5500.0]
    groups = group_incidents(starts, ends)
    assert len(groups) == merge_incidents(starts, ends) == 3
    assert [sorted(g) for g in groups] == [[0, 1, 2], [3, 5], [4]]  # 6800 >= end 6800: new incident
    assert group_incidents([], []) == []


# ======================================================================= feature content
def test_incident_features_content_and_contract() -> None:
    table, windows = _day()
    mmsi = windows.column("mmsi").to_pylist()
    mover = [k for k, m in enumerate(mmsi) if m == MOVER]
    moored = [k for k, m in enumerate(mmsi) if m == MOORED]
    alert = [mover[0], mover[1], mover[2], mover[-1], moored[0]]
    fc = _export(table, windows, alert)

    assert validate_vessel_anomaly_v1(fc) == []
    json.dumps(fc, allow_nan=False)  # no NaN / infinity anywhere
    props = [f["properties"] for f in fc["features"]]
    by_id = {p["incident_id"]: p for p in props}
    # Three overlapping mover windows -> one incident; the last mover window is separate.
    assert sorted(by_id) == [
        f"INC-20250101-{MOVER}-001",
        f"INC-20250101-{MOVER}-002",
        f"INC-20250101-{MOORED}-001",
    ]
    first = by_id[f"INC-20250101-{MOVER}-001"]
    assert first["data_quality_context"]["n_windows"] == 3
    assert first["schema_version"] == SCHEMA_VERSION and first["model_id"] == MODEL_ID
    assert first["model_version"] == "test-v1" and first["score_semantics"] == SCORE_SEMANTICS
    assert first["anomaly_score"] == pytest.approx(0.99)
    assert first["primary_factor"] == "SPEED_DISCONTINUITY"
    assert first["vessel_name"] == "TEST MOVER" and first["transceiver_class"] == "A"
    assert first["motion_state"] == "moving"
    c = first["factor_contributions"]
    assert set(c) == set(FACTOR_SCORE_KEYS + OBSERVED_KEYS)
    assert c["speed_discontinuity_score"] == pytest.approx(0.99)
    assert c["reporting_gap_score"] == pytest.approx(0.2)
    assert c["lateral_drift_score"] is None
    assert c["observed_max_abs_delta_sog_kt"] == pytest.approx(0.0)  # constant-speed track

    # Observation rows: union of the member windows' rows, in time order.
    w_rows = windows.column("source_rows").to_pylist()
    expected = set(w_rows[mover[0]]) | set(w_rows[mover[1]]) | set(w_rows[mover[2]])
    assert set(first["observation_source_rows"]) == expected
    src = table.column("source_row").to_pylist()
    ts = dict(zip(src, table.column("timestamp_utc").to_pylist(), strict=True))
    times = [ts[r] for r in first["observation_source_rows"]]
    assert times == sorted(times)
    assert first["data_quality_context"]["n_observations"] == len(expected)
    assert first["data_quality_context"]["average_reporting_interval_s"] == pytest.approx(60.0)
    assert first["start_timestamp_utc"] == windows.column("window_start_utc")[
        mover[0]
    ].as_py().strftime("%Y-%m-%dT%H:%M:%SZ")

    geoms = {f["id"]: f["geometry"] for f in fc["features"]}
    line = geoms[f"INC-20250101-{MOVER}-001"]
    assert line["type"] == "LineString" and len(line["coordinates"]) == len(expected)
    lon, lat = line["coordinates"][0]
    assert -118.3 < lon < -118.2 and 33.6 < lat < 33.8  # [lon, lat] order (RFC 7946)

    moored_inc = by_id[f"INC-20250101-{MOORED}-001"]
    assert geoms[f"INC-20250101-{MOORED}-001"]["type"] == "Point"  # one distinct position
    assert moored_inc["motion_state"] == "stationary"
    assert moored_inc["transceiver_class"] == "B" and moored_inc["vessel_type"] == 37
    assert (
        moored_inc["data_quality_context"]["missing_heading_count"]
        == (moored_inc["data_quality_context"]["n_observations"])
    )


def test_no_alert_gives_empty_collection_and_alignment_is_checked() -> None:
    table, windows = _day()
    fc = _export(table, windows, [])
    assert fc["features"] == [] and validate_vessel_anomaly_v1(fc) == []
    composite, primary, groups = _scores(windows, [])
    with pytest.raises(ValueError, match="aligned"):
        build_incident_features(table, windows, composite[:-1], primary, groups, 0.97, "v")


def test_unscored_windows_never_alert() -> None:
    table, windows = _day()
    composite, primary, groups = _scores(windows, [0])
    composite[0] = math.nan
    feats = build_incident_features(table, windows, composite, primary, groups, 0.0, "v")
    assert all(f["properties"]["anomaly_score"] is not None for f in feats)
    assert len(feats) == len(set(windows.column("mmsi").to_pylist()))  # all others alert


# ======================================================================= validator
def _valid() -> dict[str, Any]:
    table, windows = _day()
    return _export(table, windows, [0, 1, 2])


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda f: f["properties"].update(anomaly_score=1.5), "anomaly_score"),
        (lambda f: f["properties"].update(anomaly_score=float("nan")), "anomaly_score"),
        (lambda f: f["properties"].update(primary_factor="MAGIC"), "primary_factor"),
        (lambda f: f["properties"].pop("mmsi"), "missing properties"),
        (lambda f: f["properties"].update(mmsi="12345"), "mmsi"),
        (
            lambda f: f["properties"].update(start_timestamp_utc="2025-01-01 00:00"),
            "start_timestamp_utc",
        ),
        (
            lambda f: f["properties"].update(end_timestamp_utc="2024-12-31T00:00:00Z"),
            "start after end",
        ),
        (lambda f: f["properties"].update(observation_source_rows=[]), "observation_source_rows"),
        (lambda f: f["properties"].update(motion_state="drifting"), "motion_state"),
        (lambda f: f["properties"].update(score_semantics="probability"), "score_semantics"),
        (
            lambda f: f["properties"]["factor_contributions"].pop("observed_tortuosity"),
            "factor_contributions",
        ),
        (
            lambda f: f["properties"]["factor_contributions"].update(
                speed_discontinuity_score=None
            ),
            "primary factor has no score",
        ),
        (
            lambda f: f["properties"]["data_quality_context"].update(n_observations=-1),
            "n_observations",
        ),
        (lambda f: f["geometry"].update(coordinates=[[200.0, 33.0], [0.0, 0.0]]), "LineString"),
        (lambda f: f["geometry"].update(type="Polygon"), "geometry"),
    ],
)
def test_validator_rejects_contract_violations(mutate: Any, message: str) -> None:
    fc = _valid()
    feat = fc["features"][0]
    mutate(feat)
    errors = validate_vessel_anomaly_v1(fc)
    assert errors and any(message in e for e in errors)


def test_validator_collection_level_checks() -> None:
    assert validate_vessel_anomaly_v1([]) == ["top level must be a GeoJSON FeatureCollection"]
    fc = _valid()
    fc["features"].append(copy.deepcopy(fc["features"][0]))
    assert any("duplicate incident_id" in e for e in validate_vessel_anomaly_v1(fc))
    fc = _valid()
    fc["schema_version"] = "v0"
    fc["features"][0]["id"] = "other"
    errors = validate_vessel_anomaly_v1(fc)
    assert any("schema_version" in e for e in errors)
    assert any("feature id" in e for e in errors)
