"""Synthetic unit tests for W4-02 anchorage dwell analytics (ADR-012, Milestone W4-02).

Offline and AIS-free: stay-points and pings are synthetic, reference layers are small boxes.
"""

from __future__ import annotations

import json
import math
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from aegismar.cli import (
    DEFAULT_ANCHORAGES_GEOJSON,
    DEFAULT_ANCHORAGES_INPUT,
    DEFAULT_ANCHORAGES_OUTPUT,
    DEFAULT_BERTHS_GEOJSON,
    build_parser,
    main,
)
from aegismar.ingestion.provenance import compute_file_sha256
from aegismar.ingestion.schema import get_canonical_arrow_schema
from aegismar.spatial.haversine import EARTH_RADIUS_METERS
from aegismar.staypoint import (
    EXPLOSIVES_ANCHORAGE_ID,
    INFORMAL_ZONE_CAVEAT,
    LABEL_CANDIDATE_INFORMAL_WAITING_ZONE,
    VESSEL_TYPE_CATEGORIES,
    AnchorageAnalyticsConfig,
    AnchorageLayer,
    StayPoint,
    StayPointConfig,
    build_anchorage_report,
    cluster_informal_waiting_zones,
    compute_designated_zone_metrics,
    extract_stay_points,
    run_anchorage_analytics,
    write_anchorage_outputs,
)
from aegismar.staypoint.analytics import (
    OUTPUT_FILES,
    berth_exclusion_summary,
    convex_hull_geometry,
    dwell_statistics,
    summarize_designated,
    vessel_type_category,
    vessel_type_mix_by_mmsi,
)
from aegismar.staypoint.berth import BerthExclusionLayer

T0 = datetime(2025, 1, 1, 10, 0, 0, tzinfo=UTC)


def destination(
    lat: float, lon: float, bearing_deg: float, distance_m: float
) -> tuple[float, float]:
    """Independent spherical direct problem."""
    delta = distance_m / EARTH_RADIUS_METERS
    theta = math.radians(bearing_deg)
    phi1, lam1 = math.radians(lat), math.radians(lon)
    phi2 = math.asin(
        math.sin(phi1) * math.cos(delta) + math.cos(phi1) * math.sin(delta) * math.cos(theta)
    )
    lam2 = lam1 + math.atan2(
        math.sin(theta) * math.sin(delta) * math.cos(phi1),
        math.cos(delta) - math.sin(phi1) * math.sin(phi2),
    )
    return math.degrees(phi2), math.degrees(lam2)


# ---------------------------------------------------------------------------
# Synthetic reference layers
# ---------------------------------------------------------------------------


def _box(min_lon: float, min_lat: float, max_lon: float, max_lat: float) -> list[list[float]]:
    return [
        [min_lon, min_lat],
        [max_lon, min_lat],
        [max_lon, max_lat],
        [min_lon, max_lat],
        [min_lon, min_lat],
    ]


def _zone(zone_id: str, rank: int | None, role: str, ring: list[list[float]]) -> dict[str, Any]:
    return {
        "type": "Feature",
        "properties": {
            "zone_id": zone_id,
            "zone_name": f"Zone {zone_id}",
            "cfr_section": "33 CFR test",
            "zone_group": "test",
            "primary_rank": rank,
            "layer_role": role,
        },
        "geometry": {"type": "Polygon", "coordinates": [ring]},
    }


ANCHORAGES_DOC: dict[str, Any] = {
    "type": "FeatureCollection",
    "metadata": {"artifact": "synthetic_anchorages"},
    "features": [
        _zone("B", 1, "primary", _box(-118.10, 33.70, -118.08, 33.72)),
        _zone("D", 3, "primary", _box(-118.06, 33.70, -118.04, 33.72)),
        _zone(
            EXPLOSIVES_ANCHORAGE_ID,
            16,
            "explosives_overlay_fallback",
            _box(-118.05, 33.69, -118.02, 33.705),
        ),
        _zone("B-7", None, "deep_draft_subzone", _box(-118.095, 33.705, -118.09, 33.71)),
    ],
}
BERTH_POINT = (33.75, -118.30)
BERTHS_DOC: dict[str, Any] = {
    "type": "FeatureCollection",
    "features": [
        {
            "type": "Feature",
            "properties": {"feature_id": "point"},
            "geometry": {"type": "Point", "coordinates": [BERTH_POINT[1], BERTH_POINT[0]]},
        },
    ],
}
OPEN_WATER = (33.65, -118.15)  # outside every synthetic anchorage, far from berths and edges
IN_B = (33.715, -118.085)  # zone B only (outside the B-7 sub-zone)


@pytest.fixture(scope="module")
def anchorages() -> AnchorageLayer:
    return AnchorageLayer.from_geojson(ANCHORAGES_DOC)


@pytest.fixture(scope="module")
def berths() -> BerthExclusionLayer:
    return BerthExclusionLayer.from_geojson(BERTHS_DOC)


# ---------------------------------------------------------------------------
# Stay-point builder
# ---------------------------------------------------------------------------


def make_stay(
    stay_id: str,
    mmsi: str,
    classification: str,
    hours: float,
    *,
    lat: float = OPEN_WATER[0],
    lon: float = OPEN_WATER[1],
    vessel_type: int | None = 70,
    primary: str | None = None,
    deep: str | None = None,
    overlay: str | None = None,
    overlapping: str | None = None,
    truncated: bool = False,
    near_boundary: bool = False,
) -> StayPoint:
    start = T0
    return StayPoint(
        stay_id=stay_id,
        mmsi=mmsi,
        vessel_type=vessel_type,
        start_ts_utc=start,
        end_ts_utc=start + timedelta(hours=hours),
        duration_s=hours * 3600.0,
        max_internal_gap_s=600.0,
        num_points=5,
        centroid_lat=lat,
        centroid_lon=lon,
        max_anchor_displacement_m=10.0,
        near_study_boundary=near_boundary,
        is_day_truncated=truncated,
        first_source_row=1,
        last_source_row=5,
        classification=classification,  # type: ignore[arg-type]
        is_berthed=classification == "BERTHED",
        min_berth_distance_m=None,
        nearest_berth_id=None,
        primary_anchorage_zone=primary,
        special_anchorage_overlay=overlay,
        deep_draft_subzone=deep,
        all_matching_anchorages=tuple(z for z in (primary, deep, overlay) if z is not None),
        overlapping_anchorage_zone=overlapping,
        berth_buffer_m=75.0,
    )


def anchored(stay_id: str, mmsi: str, hours: float, zone: str, **kwargs: Any) -> StayPoint:
    return make_stay(stay_id, mmsi, "ANCHORED_DESIGNATED", hours, primary=zone, **kwargs)


def undesignated(
    stay_id: str, mmsi: str, lat: float, lon: float, hours: float = 1.0, **kwargs: Any
) -> StayPoint:
    return make_stay(stay_id, mmsi, "STATIONARY_UNDESIGNATED", hours, lat=lat, lon=lon, **kwargs)


# ---------------------------------------------------------------------------
# Configuration and helpers
# ---------------------------------------------------------------------------


class TestConfigAndHelpers:
    def test_defaults(self) -> None:
        cfg = AnchorageAnalyticsConfig()
        assert cfg.informal_eps_m == 500.0
        assert cfg.informal_min_stays == 3
        assert cfg.informal_min_unique_vessels == 2
        assert cfg.stay_point_config == StayPointConfig()
        data = cfg.to_dict()
        assert data["stay_point_config"]["max_gap_s"] == 900.0
        json.dumps(data)

    @pytest.mark.parametrize(
        "kwargs",
        [
            {"informal_eps_m": 0.0},
            {"informal_eps_m": -5.0},
            {"informal_eps_m": float("nan")},
            {"informal_eps_m": True},
            {"informal_min_stays": 1},
            {"informal_min_stays": 2.5},
            {"informal_min_stays": True},
            {"informal_min_unique_vessels": 0},
            {"stay_point_config": "not a config"},
        ],
    )
    def test_invalid_config(self, kwargs: dict[str, Any]) -> None:
        with pytest.raises(ValueError):
            AnchorageAnalyticsConfig(**kwargs)

    def test_frozen(self) -> None:
        cfg = AnchorageAnalyticsConfig()
        with pytest.raises(AttributeError):
            cfg.informal_eps_m = 1.0  # type: ignore[misc]

    @pytest.mark.parametrize(
        ("code", "category"),
        [
            (None, "unknown"),
            (0, "unknown"),
            (70, "cargo"),
            (79, "cargo"),
            (80, "tanker"),
            (89, "tanker"),
            (31, "tug_tow"),
            (32, "tug_tow"),
            (52, "tug_tow"),
            (30, "fishing"),
            (60, "passenger"),
            (69, "passenger"),
            (36, "pleasure_sailing"),
            (37, "pleasure_sailing"),
            (35, "other"),
            (99, "other"),
        ],
    )
    def test_vessel_type_category(self, code: int | None, category: str) -> None:
        assert vessel_type_category(code) == category
        assert category in VESSEL_TYPE_CATEGORIES

    def test_dwell_statistics(self) -> None:
        stats = dwell_statistics([2.0, 4.0, 3.0])
        assert stats["mean"] == pytest.approx(3.0)
        assert stats["median"] == pytest.approx(3.0)
        assert stats["min"] == 2.0 and stats["max"] == 4.0
        assert stats["p90"] == pytest.approx(3.8)  # linear interpolation
        assert stats["total"] == pytest.approx(9.0)
        empty = dwell_statistics([])
        assert set(empty) == {"mean", "median", "min", "max", "p90", "total"}
        assert all(v is None for v in empty.values())


# ---------------------------------------------------------------------------
# Designated anchorage metrics
# ---------------------------------------------------------------------------


@pytest.fixture()
def designated_stays() -> list[StayPoint]:
    return [
        # Vessel 1: two stays in B (split by a gap) -> one unique vessel, 6 h per-vessel dwell.
        anchored("111_0001", "111", 2.0, "B", vessel_type=80),
        anchored("111_0002", "111", 4.0, "B", vessel_type=80, truncated=True),
        # Vessel 2: one stay in B that is also inside the B-7 deep-draft sub-zone.
        anchored("222_0001", "222", 3.0, "B", deep="B-7", vessel_type=None, near_boundary=True),
        # Vessel 3: stay in D that also lies inside the explosives overlay.
        anchored("333_0001", "333", 1.0, "D", overlay=EXPLOSIVES_ANCHORAGE_ID, vessel_type=31),
        # Vessel 4: explosives anchorage as the fallback primary zone.
        anchored(
            "444_0001",
            "444",
            5.0,
            EXPLOSIVES_ANCHORAGE_ID,
            overlay=EXPLOSIVES_ANCHORAGE_ID,
            vessel_type=60,
        ),
        # Berthed stay whose centroid also lies in B: excluded from every anchorage metric.
        make_stay("555_0001", "555", "BERTHED", 9.0, overlapping="B"),
        make_stay("556_0001", "556", "BERTHED", 1.0),
        undesignated("666_0001", "666", *OPEN_WATER),
    ]


class TestDesignatedMetrics:
    def test_zone_metrics(
        self, designated_stays: list[StayPoint], anchorages: AnchorageLayer
    ) -> None:
        metrics = {
            m.zone_id: m for m in compute_designated_zone_metrics(designated_stays, anchorages)
        }
        # Deep-draft sub-zones are never a metrics zone; rank order is kept.
        assert list(metrics) == ["B", "D", EXPLOSIVES_ANCHORAGE_ID]
        b = metrics["B"]
        assert (b.stay_count, b.unique_vessel_count) == (3, 2)
        assert b.per_stay_dwell_hours["mean"] == pytest.approx(3.0)
        assert b.per_stay_dwell_hours["median"] == pytest.approx(3.0)
        assert b.per_stay_dwell_hours["p90"] == pytest.approx(3.8)
        assert b.per_stay_dwell_hours["total"] == pytest.approx(9.0)
        # Per vessel: 111 -> 2 + 4 = 6 h, 222 -> 3 h.
        assert b.per_vessel_dwell_hours["mean"] == pytest.approx(4.5)
        assert b.per_vessel_dwell_hours["median"] == pytest.approx(4.5)
        assert b.per_vessel_dwell_hours["min"] == pytest.approx(3.0)
        assert b.per_vessel_dwell_hours["max"] == pytest.approx(6.0)
        assert b.per_vessel_dwell_hours["p90"] == pytest.approx(5.7)
        assert b.per_vessel_dwell_hours["total"] == pytest.approx(9.0)
        assert b.day_truncated_stays == 1 and b.near_boundary_stays == 1
        assert (b.zone_name, b.cfr_section, b.zone_group, b.primary_rank) == (
            "Zone B",
            "33 CFR test",
            "test",
            1,
        )
        # The berthed stay whose centroid overlaps B (9 h, MMSI 555) is not counted in B.
        assert b.per_stay_dwell_hours["max"] == pytest.approx(4.0)
        assert metrics["D"].stay_count == 1
        # Explosives zone counts only the fallback-primary stay, not the D overlay stay.
        explosives = metrics[EXPLOSIVES_ANCHORAGE_ID]
        assert (explosives.stay_count, explosives.unique_vessel_count) == (1, 1)

    def test_vessel_type_mix_is_per_mmsi(
        self, designated_stays: list[StayPoint], anchorages: AnchorageLayer
    ) -> None:
        metrics = {
            m.zone_id: m for m in compute_designated_zone_metrics(designated_stays, anchorages)
        }
        mix = dict(metrics["B"].vessel_type_mix_by_mmsi)
        assert set(mix) == set(VESSEL_TYPE_CATEGORIES)
        # Vessel 111 has two tanker stays but counts once; vessel 222 has no type.
        assert mix["tanker"] == 1 and mix["unknown"] == 1
        assert sum(mix.values()) == metrics["B"].unique_vessel_count
        assert metrics["D"].vessel_type_mix_by_mmsi["tug_tow"] == 1

    def test_dominant_type_and_tie_break(self) -> None:
        stays = [
            anchored("1_0001", "1", 1.0, "B", vessel_type=80),
            anchored("1_0002", "1", 1.0, "B", vessel_type=80),
            anchored("1_0003", "1", 1.0, "B", vessel_type=70),
            anchored("2_0001", "2", 1.0, "B", vessel_type=80),
            anchored("2_0002", "2", 1.0, "B", vessel_type=70),  # tie -> smallest code (cargo)
            anchored("3_0001", "3", 1.0, "B", vessel_type=None),
            anchored("3_0002", "3", 1.0, "B", vessel_type=37),
        ]
        mix = vessel_type_mix_by_mmsi(stays)
        assert mix["tanker"] == 1 and mix["cargo"] == 1 and mix["pleasure_sailing"] == 1
        assert sum(mix.values()) == 3

    def test_no_double_counting(
        self, designated_stays: list[StayPoint], anchorages: AnchorageLayer
    ) -> None:
        metrics = compute_designated_zone_metrics(designated_stays, anchorages)
        summary = summarize_designated(designated_stays)
        assert summary["stay_count"] == 5
        assert sum(m.stay_count for m in metrics) == summary["stay_count"]
        assert summary["unique_vessel_count"] == 4
        assert summary["deep_draft_subzone_rollup"] == {
            "B-7": {"stay_count": 1, "unique_vessel_count": 1}
        }
        assert summary["special_anchorage_overlay_rollup"] == {
            EXPLOSIVES_ANCHORAGE_ID: {"stay_count": 2, "unique_vessel_count": 2}
        }
        assert summary["per_stay_dwell_hours"]["total"] == pytest.approx(15.0)

    def test_berth_exclusion_summary(self, designated_stays: list[StayPoint]) -> None:
        assert berth_exclusion_summary(designated_stays) == {
            "berthed_stays": 2,
            "berthed_unique_vessels": 2,
            "overlapping_anchorage_zone_counts": {"B": 1},
        }

    def test_empty_zones_reported(self, anchorages: AnchorageLayer) -> None:
        metrics = compute_designated_zone_metrics([], anchorages)
        assert [m.stay_count for m in metrics] == [0, 0, 0]
        assert all(m.per_vessel_dwell_hours["mean"] is None for m in metrics)
        assert all(sum(m.vessel_type_mix_by_mmsi.values()) == 0 for m in metrics)

    def test_inconsistent_stays_rejected(self, anchorages: AnchorageLayer) -> None:
        with pytest.raises(ValueError, match="missing from the layer"):
            compute_designated_zone_metrics([anchored("1_0001", "1", 1.0, "ZZ")], anchorages)
        bad = make_stay("1_0001", "1", "ANCHORED_DESIGNATED", 1.0, primary=None)
        with pytest.raises(ValueError, match="without a primary zone"):
            compute_designated_zone_metrics([bad], anchorages)


# ---------------------------------------------------------------------------
# Candidate informal waiting zones
# ---------------------------------------------------------------------------


def _around(center: tuple[float, float], count: int, radius_m: float) -> list[tuple[float, float]]:
    return [destination(*center, 360.0 * k / count, radius_m) for k in range(count)]


class TestInformalZones:
    def test_multi_vessel_cluster_forms_candidate(self) -> None:
        positions = _around(OPEN_WATER, 4, 80.0)
        stays = [
            undesignated(f"{m}_0001", m, lat, lon, hours=float(i + 1))
            for i, (m, (lat, lon)) in enumerate(
                zip(["10", "20", "30", "40"], positions, strict=True)
            )
        ]
        result = cluster_informal_waiting_zones(stays)
        assert len(result.zones) == 1
        zone = result.zones[0]
        assert zone.candidate_zone_id == "INFORMAL_WZ_01"
        assert zone.label == LABEL_CANDIDATE_INFORMAL_WAITING_ZONE
        assert (zone.stay_count, zone.unique_vessel_count) == (4, 4)
        assert zone.per_stay_dwell_hours["total"] == pytest.approx(10.0)
        assert zone.per_vessel_dwell_hours["median"] == pytest.approx(2.5)
        assert zone.vessel_type_mix_by_mmsi["cargo"] == 4
        assert zone.centroid_lat == pytest.approx(OPEN_WATER[0], abs=1e-6)
        assert zone.centroid_lon == pytest.approx(OPEN_WATER[1], abs=1e-6)
        assert zone.caveat == INFORMAL_ZONE_CAVEAT
        assert "unconfirmed" in zone.caveat and "independent verification" in zone.caveat
        geometry = zone.geometry
        assert geometry["type"] == "Polygon"
        ring = geometry["coordinates"][0]
        assert ring[0] == ring[-1] and len(ring) == 5
        signed_area = sum(
            a[0] * b[1] - b[0] * a[1] for a, b in zip(ring[:-1], ring[1:], strict=True)
        )
        assert signed_area > 0.0  # counter-clockwise exterior (RFC 7946)
        assert dict(result.assignments) == {s.stay_id: "INFORMAL_WZ_01" for s in stays}
        assert (result.clustered_stays, result.unclustered_stays) == (4, 0)
        json.dumps(zone.properties())

    def test_single_vessel_blocked_by_unique_vessel_threshold(self) -> None:
        # One vessel, three gap-split stays at the same spot: DBSCAN finds a cluster, but it
        # has only one MMSI, so it is rejected and the stays remain STATIONARY_UNDESIGNATED.
        stays = [undesignated(f"77_000{k}", "77", *OPEN_WATER) for k in range(1, 4)]
        result = cluster_informal_waiting_zones(stays)
        assert result.zones == ()
        assert dict(result.assignments) == {}
        assert (result.undesignated_stays, result.unclustered_stays) == (3, 3)
        assert result.dbscan_noise_stays == 0
        assert len(result.rejected_clusters) == 1
        assert result.rejected_clusters[0]["stay_count"] == 3
        assert result.rejected_clusters[0]["unique_vessel_count"] == 1
        relaxed = cluster_informal_waiting_zones(
            stays, AnchorageAnalyticsConfig(informal_min_unique_vessels=1)
        )
        assert len(relaxed.zones) == 1 and relaxed.zones[0].geometry["type"] == "Point"

    def test_isolated_stays_remain_unclustered(self) -> None:
        stays = [
            undesignated(f"{k}_0001", str(k), *destination(*OPEN_WATER, 90.0 * k, 3000.0))
            for k in range(4)
        ]
        result = cluster_informal_waiting_zones(stays)
        assert result.zones == ()
        assert result.dbscan_noise_stays == 4 and result.unclustered_stays == 4
        assert result.rejected_clusters == ()

    def test_too_few_stays_short_circuits(self) -> None:
        stays = [undesignated("1_0001", "1", *OPEN_WATER), undesignated("2_0001", "2", *OPEN_WATER)]
        result = cluster_informal_waiting_zones(stays)
        assert result.zones == () and result.unclustered_stays == 2
        assert result.summary_dict()["candidate_zone_count"] == 0

    def test_only_undesignated_stays_are_clustered(self) -> None:
        positions = _around(OPEN_WATER, 3, 50.0)
        stays = [
            make_stay(f"{k}_0001", str(k), "BERTHED", 1.0, lat=lat, lon=lon)
            for k, (lat, lon) in enumerate(positions)
        ] + [
            anchored(f"{k}_0002", str(k), 1.0, "B", lat=lat, lon=lon)
            for k, (lat, lon) in enumerate(positions)
        ]
        result = cluster_informal_waiting_zones(stays)
        assert result.undesignated_stays == 0 and result.zones == ()

    def test_deterministic_zone_ordering(self) -> None:
        far = destination(*OPEN_WATER, 0.0, 5000.0)  # north, higher latitude
        small = [
            undesignated(f"a{k}_0001", f"a{k}", lat, lon)
            for k, (lat, lon) in enumerate(_around(OPEN_WATER, 3, 40.0))
        ]
        large = [
            undesignated(f"b{k}_0001", f"b{k}", lat, lon)
            for k, (lat, lon) in enumerate(_around(far, 5, 40.0))
        ]
        result = cluster_informal_waiting_zones(small + large)
        assert [z.stay_count for z in result.zones] == [5, 3]
        assert [z.candidate_zone_id for z in result.zones] == ["INFORMAL_WZ_01", "INFORMAL_WZ_02"]
        reversed_result = cluster_informal_waiting_zones(list(reversed(small + large)))
        assert reversed_result.zones == result.zones

    def test_eps_controls_reach(self) -> None:
        # Along a meridian: exactly constant longitude, so the hull degenerates to a line.
        positions = [destination(*OPEN_WATER, 0.0, 300.0 * k) for k in range(3)]
        stays = [
            undesignated(f"{k}_0001", str(k), lat, lon) for k, (lat, lon) in enumerate(positions)
        ]
        assert cluster_informal_waiting_zones(stays).zones[0].geometry["type"] == "LineString"
        tight = cluster_informal_waiting_zones(
            stays, AnchorageAnalyticsConfig(informal_eps_m=100.0)
        )
        assert tight.zones == ()


class TestConvexHull:
    def test_point(self) -> None:
        assert convex_hull_geometry([(1.0, 2.0), (1.0, 2.0)]) == {
            "type": "Point",
            "coordinates": [1.0, 2.0],
        }

    def test_two_points_and_collinear(self) -> None:
        assert convex_hull_geometry([(0.0, 0.0), (1.0, 1.0)])["type"] == "LineString"
        collinear = convex_hull_geometry([(0.0, 0.0), (2.0, 2.0), (1.0, 1.0)])
        assert collinear == {"type": "LineString", "coordinates": [[0.0, 0.0], [2.0, 2.0]]}

    def test_polygon_drops_interior_points(self) -> None:
        square = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0), (0.5, 0.5), (0.5, 0.0)]
        geometry = convex_hull_geometry(square)
        assert geometry == {
            "type": "Polygon",
            "coordinates": [[[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0], [0.0, 0.0]]],
        }

    def test_empty_rejected(self) -> None:
        with pytest.raises(ValueError):
            convex_hull_geometry([])


# ---------------------------------------------------------------------------
# End-to-end: Parquet -> report -> files, and the CLI
# ---------------------------------------------------------------------------


def _write_canonical_parquet(path: Path, rows: list[dict[str, Any]]) -> None:
    schema = get_canonical_arrow_schema()
    rows = sorted(rows, key=lambda r: (r["mmsi"], r["timestamp_utc"], r["source_row"]))
    data: dict[str, list[Any]] = {name: [] for name in schema.names}
    for row in rows:
        for name in schema.names:
            data[name].append(row.get(name))
    pq.write_table(pa.Table.from_pydict(data, schema=schema), str(path))


def _stay_rows(
    first_row: int,
    mmsi: str,
    lat: float,
    lon: float,
    *,
    vessel_type: int = 70,
    start_s: float = 0.0,
) -> list[dict[str, Any]]:
    return [
        {
            "source_row": first_row + k,
            "mmsi": mmsi,
            "timestamp_utc": T0 + timedelta(seconds=start_s + 600.0 * k),
            "latitude": lat,
            "longitude": lon,
            "sog": 0.2,
            "vessel_type": vessel_type,
            "quality_flags": [],
        }
        for k in range(4)
    ]


@pytest.fixture()
def scenario_files(tmp_path: Path) -> dict[str, Path]:
    rows: list[dict[str, Any]] = []
    # Two vessels anchored in B; vessel 300000001 has two stays split by a moving ping.
    rows += _stay_rows(100, "300000001", *IN_B, vessel_type=80)
    rows.append(
        {
            "source_row": 110,
            "mmsi": "300000001",
            "timestamp_utc": T0 + timedelta(seconds=2400.0),
            "latitude": IN_B[0],
            "longitude": IN_B[1],
            "sog": 9.0,
            "vessel_type": 80,
            "quality_flags": [],
        }
    )
    rows += _stay_rows(120, "300000001", *IN_B, vessel_type=80, start_s=3000.0)
    rows += _stay_rows(200, "300000002", *destination(*IN_B, 45.0, 100.0))
    # Three vessels waiting together in open water -> one candidate informal zone.
    for k, (lat, lon) in enumerate(_around(OPEN_WATER, 3, 60.0)):
        rows += _stay_rows(300 + 10 * k, f"30000001{k}", lat, lon, vessel_type=36)
    # One berthed vessel.
    rows += _stay_rows(400, "300000020", *BERTH_POINT)
    parquet = tmp_path / "cleaned_ais.parquet"
    _write_canonical_parquet(parquet, rows)
    anch = tmp_path / "anchorages.geojson"
    anch.write_text(json.dumps(ANCHORAGES_DOC), encoding="utf-8")
    berth = tmp_path / "berths.geojson"
    berth.write_text(json.dumps(BERTHS_DOC), encoding="utf-8")
    return {"parquet": parquet, "anchorages": anch, "berths": berth, "out": tmp_path / "out"}


def _load(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


class TestEndToEnd:
    def test_run_and_write_outputs(self, scenario_files: dict[str, Path]) -> None:
        parquet = scenario_files["parquet"]
        sha_before = compute_file_sha256(parquet)
        report = run_anchorage_analytics(
            parquet, scenario_files["anchorages"], scenario_files["berths"]
        )
        assert compute_file_sha256(parquet) == sha_before
        assert report.provenance["input_parquet_sha256"] == sha_before
        assert report.provenance["anchorages_geojson_sha256"] == compute_file_sha256(
            scenario_files["anchorages"]
        )
        b = next(z for z in report.designated_zones if z.zone_id == "B")
        assert (b.stay_count, b.unique_vessel_count) == (3, 2)
        assert report.berth_exclusion["berthed_stays"] == 1
        assert len(report.informal.zones) == 1
        assert report.informal.zones[0].vessel_type_mix_by_mmsi["pleasure_sailing"] == 3

        paths = write_anchorage_outputs(report, scenario_files["out"])
        assert sorted(p.name for p in paths.values()) == sorted(OUTPUT_FILES)

        metrics = _load(paths["anchorage_metrics.json"])
        assert metrics["analytics_version"] == "anchorage-analytics-v1.0"
        assert metrics["config"]["informal_eps_m"] == 500.0
        assert metrics["designated_anchorages"]["summary"]["unique_vessel_count"] == 2
        assert metrics["extraction_summary"]["stay_point_count"] == 7
        assert metrics["candidate_informal_waiting_zones"]["candidate_zone_count"] == 1

        designated = _load(paths["designated_anchorages.geojson"])
        assert designated["type"] == "FeatureCollection"
        assert designated["metadata"]["provenance"]["input_parquet_sha256"] == sha_before
        by_id = {f["properties"]["zone_id"]: f for f in designated["features"]}
        assert set(by_id) == {"B", "D", EXPLOSIVES_ANCHORAGE_ID, "B-7"}
        assert by_id["B"]["properties"]["stay_count"] == 3
        assert by_id["B"]["properties"]["unique_vessel_count"] == 2
        assert by_id["B"]["properties"]["per_vessel_dwell_hours"]["total"] == pytest.approx(1.5)
        assert by_id["B"]["geometry"] == ANCHORAGES_DOC["features"][0]["geometry"]
        assert by_id["B-7"]["properties"]["metrics_role"] == "flag_only_not_additive"
        assert by_id["B-7"]["properties"]["stay_count"] is None

        informal = _load(paths["candidate_informal_zones.geojson"])
        (zone,) = informal["features"]
        assert zone["properties"]["label"] == LABEL_CANDIDATE_INFORMAL_WAITING_ZONE
        assert zone["geometry"]["type"] == "Polygon"
        assert informal["metadata"]["caveat"] == INFORMAL_ZONE_CAVEAT

        stays = _load(paths["stay_points.geojson"])
        assert len(stays["features"]) == 7
        labels = sorted(f["properties"]["analytics_label"] for f in stays["features"])
        assert labels == sorted(
            ["ANCHORED_DESIGNATED"] * 3 + [LABEL_CANDIDATE_INFORMAL_WAITING_ZONE] * 3 + ["BERTHED"]
        )
        for feature in stays["features"]:
            assert feature["geometry"]["type"] == "Point"
            props = feature["properties"]
            assert props["classification"] in {
                "ANCHORED_DESIGNATED",
                "BERTHED",
                "STATIONARY_UNDESIGNATED",
            }
            assert feature["geometry"]["coordinates"] == [
                props["centroid_lon"],
                props["centroid_lat"],
            ]

    def test_overwrite_guard(self, scenario_files: dict[str, Path]) -> None:
        report = run_anchorage_analytics(
            scenario_files["parquet"],
            scenario_files["anchorages"],
            scenario_files["berths"],
            compute_fingerprint=False,
        )
        out = scenario_files["out"]
        out.mkdir()
        sentinel = out / "anchorage_metrics.json"
        sentinel.write_text("sentinel", encoding="utf-8")
        with pytest.raises(FileExistsError):
            write_anchorage_outputs(report, out)
        # Refused before writing anything.
        assert sentinel.read_text(encoding="utf-8") == "sentinel"
        assert sorted(p.name for p in out.iterdir()) == ["anchorage_metrics.json"]
        write_anchorage_outputs(report, out, overwrite=True)
        assert _load(sentinel)["artifact"] == "w4_02_anchorage_metrics"

    def test_build_report_in_memory(
        self, berths: BerthExclusionLayer, anchorages: AnchorageLayer
    ) -> None:
        extraction = extract_stay_points([], berths, anchorages)
        report = build_anchorage_report(extraction, anchorages, ANCHORAGES_DOC)
        assert report.designated_summary["stay_count"] == 0
        json.dumps(report.metrics_dict(), allow_nan=False)
        with pytest.raises(ValueError, match="FeatureCollection"):
            build_anchorage_report(extraction, anchorages, {"type": "FeatureCollection"})

    def test_missing_reference_file(self, scenario_files: dict[str, Path], tmp_path: Path) -> None:
        with pytest.raises(FileNotFoundError):
            run_anchorage_analytics(
                scenario_files["parquet"], tmp_path / "nope.geojson", scenario_files["berths"]
            )


class TestCli:
    def test_parser_defaults(self) -> None:
        args = build_parser().parse_args(["anchorages"])
        assert args.input == DEFAULT_ANCHORAGES_INPUT
        assert args.anchorages == DEFAULT_ANCHORAGES_GEOJSON
        assert args.berths == DEFAULT_BERTHS_GEOJSON
        assert args.output == DEFAULT_ANCHORAGES_OUTPUT
        assert DEFAULT_ANCHORAGES_OUTPUT == "experiments/outputs/w4_02_anchorages"
        assert (args.max_gap_s, args.berth_buffer_m) == (900.0, 75.0)
        assert (args.informal_eps_m, args.informal_min_stays) == (500.0, 3)
        assert args.informal_min_unique_vessels == 2
        assert args.overwrite is False

    def _argv(self, files: dict[str, Path], *extra: str) -> list[str]:
        return [
            "anchorages",
            "-i",
            str(files["parquet"]),
            "--anchorages",
            str(files["anchorages"]),
            "--berths",
            str(files["berths"]),
            "-o",
            str(files["out"]),
            *extra,
        ]

    def test_cli_end_to_end_and_overwrite(
        self, scenario_files: dict[str, Path], capsys: pytest.CaptureFixture[str]
    ) -> None:
        assert main(self._argv(scenario_files)) == 0
        out = capsys.readouterr().out
        assert "Anchorage Analytics Completed Successfully!" in out
        assert "Candidate informal zones: 1" in out
        for name in OUTPUT_FILES:
            _load(scenario_files["out"] / name)

        assert main(self._argv(scenario_files)) == 1
        err = capsys.readouterr().err
        assert "Output artifact exists" in err and "--overwrite" in err

        assert (
            main(self._argv(scenario_files, "--overwrite", "--informal-min-unique-vessels", "4"))
            == 0
        )
        metrics = _load(scenario_files["out"] / "anchorage_metrics.json")
        assert metrics["config"]["informal_min_unique_vessels"] == 4
        assert metrics["candidate_informal_waiting_zones"]["candidate_zone_count"] == 0

    def test_cli_errors(
        self, scenario_files: dict[str, Path], tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        files = dict(scenario_files, parquet=tmp_path / "missing.parquet")
        assert main(self._argv(files)) == 1
        assert "Input file not found" in capsys.readouterr().err
        assert main(self._argv(scenario_files, "--informal-min-stays", "1")) == 1
        assert "Invalid anchorage analytics" in capsys.readouterr().err
        assert not (scenario_files["out"] / "anchorage_metrics.json").exists()
