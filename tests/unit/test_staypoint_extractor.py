"""Synthetic unit tests for the W4-01 per-vessel stay-point extractor (ADR-012 Decision 3).

Offline and AIS-free: every ping is synthetic. Spatial offsets use an independent spherical
destination-point formula so displacement and boundary assertions do not reuse the extractor.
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

from aegismar.clustering.config import QualityFilterPolicy
from aegismar.common.constants import FLAG_MISSING_COG, FLAG_TIMESTAMP_POSITION_CONFLICT
from aegismar.ingestion.provenance import compute_content_fingerprint, compute_file_sha256
from aegismar.ingestion.schema import get_canonical_arrow_schema
from aegismar.spatial.haversine import EARTH_RADIUS_METERS, haversine_distance_meters
from aegismar.staypoint import (
    BERTH_BUFFER_SENSITIVITY_M,
    EXPLOSIVES_ANCHORAGE_ID,
    MAX_GAP_SENSITIVITY_S,
    AnchorageLayer,
    BerthExclusionLayer,
    StayPointConfig,
    StayPointExtractionResult,
    StayPointObservation,
    distance_to_bbox_edges_m,
    extract_stay_points,
    extract_stay_points_from_parquet,
    is_day_truncated,
    is_stationary_eligible,
    spherical_centroid,
)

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
# Synthetic reference layers (inside the study bbox, > 500 m from its edges)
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
            "zone_name": zone_id,
            "cfr_section": "33 CFR test",
            "zone_group": "test",
            "primary_rank": rank,
            "layer_role": role,
        },
        "geometry": {"type": "Polygon", "coordinates": [ring]},
    }


ANCHORAGES_DOC: dict[str, Any] = {
    "type": "FeatureCollection",
    "features": [
        _zone("B", 1, "primary", _box(-118.10, 33.70, -118.08, 33.72)),
        _zone("D", 3, "primary", _box(-118.06, 33.70, -118.04, 33.72)),
        _zone("Q", 9, "primary", _box(-118.045, 33.70, -118.03, 33.72)),
        _zone("N", 7, "primary", _box(-118.26, 33.69, -118.24, 33.73)),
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
            "properties": {"feature_id": "line"},
            "geometry": {"type": "LineString", "coordinates": [[-118.25, 33.70], [-118.25, 33.72]]},
        },
        {
            "type": "Feature",
            "properties": {"feature_id": "point"},
            "geometry": {"type": "Point", "coordinates": [BERTH_POINT[1], BERTH_POINT[0]]},
        },
        {
            "type": "Feature",
            "properties": {"feature_id": "poly"},
            "geometry": {"type": "Polygon", "coordinates": [_box(-118.32, 33.78, -118.31, 33.79)]},
        },
    ],
}


@pytest.fixture(scope="module")
def anchorages() -> AnchorageLayer:
    return AnchorageLayer.from_geojson(ANCHORAGES_DOC)


@pytest.fixture(scope="module")
def berths() -> BerthExclusionLayer:
    return BerthExclusionLayer.from_geojson(BERTHS_DOC)


# ---------------------------------------------------------------------------
# Observation builders
# ---------------------------------------------------------------------------

_ROW = iter(range(1, 10_000_000))


def ping(
    mmsi: str,
    t_s: float,
    lat: float,
    lon: float,
    *,
    sog: float | None = 0.1,
    implied: float | None = None,
    vessel_type: int | None = 70,
    flags: tuple[str, ...] = (),
    start: datetime = T0,
) -> StayPointObservation:
    return StayPointObservation(
        source_row=next(_ROW),
        mmsi=mmsi,
        timestamp_utc=start + timedelta(seconds=t_s),
        latitude=lat,
        longitude=lon,
        sog_knots=sog,
        implied_speed_knots=implied,
        vessel_type=vessel_type,
        quality_flags=flags,
    )


def series(
    mmsi: str,
    times_s: list[float],
    lat: float,
    lon: float,
    **kwargs: Any,
) -> list[StayPointObservation]:
    return [ping(mmsi, t, lat, lon, **kwargs) for t in times_s]


def run(
    obs: list[StayPointObservation],
    berths: BerthExclusionLayer,
    anchorages: AnchorageLayer,
    **config: Any,
) -> StayPointExtractionResult:
    return extract_stay_points(obs, berths, anchorages, StayPointConfig(**config))


OPEN_WATER = (33.65, -118.15)  # outside every synthetic anchorage, far from berths and edges


# ---------------------------------------------------------------------------
# Basic emission
# ---------------------------------------------------------------------------


class TestBasicEmission:
    def test_valid_stay_point_fields(
        self, berths: BerthExclusionLayer, anchorages: AnchorageLayer
    ) -> None:
        lat0, lon0 = OPEN_WATER
        offsets = [(0.0, 0.0), (0.0, 20.0), (90.0, 20.0), (180.0, 20.0), (270.0, 20.0)]
        types = [70, 70, 80, 80, None]
        obs = []
        for k, ((bearing, dist), vt) in enumerate(zip(offsets, types, strict=True)):
            la, lo = destination(lat0, lon0, bearing, dist) if dist else (lat0, lon0)
            obs.append(ping("111", 600.0 * k, la, lo, vessel_type=vt))
        result = run(obs, berths, anchorages)
        assert len(result.stay_points) == 1
        stay = result.stay_points[0]
        assert stay.stay_id == "111_0001"
        assert stay.num_points == 5
        assert stay.duration_s == 2400.0
        assert stay.max_internal_gap_s == 600.0
        assert stay.vessel_type == 70  # tie 70 vs 80 -> smallest code
        assert stay.start_ts_utc == T0 and stay.end_ts_utc == T0 + timedelta(seconds=2400)
        assert stay.first_source_row == obs[0].source_row
        assert stay.last_source_row == obs[-1].source_row
        assert haversine_distance_meters(stay.centroid_lat, stay.centroid_lon, lat0, lon0) < 0.01
        assert stay.max_anchor_displacement_m == pytest.approx(20.0, abs=1e-6)
        assert stay.classification == "STATIONARY_UNDESIGNATED"
        assert not stay.near_study_boundary and not stay.is_day_truncated
        assert result.unique_vessels_with_stays == 1

    def test_stay_ids_are_sequential_and_deterministic(
        self, berths: BerthExclusionLayer, anchorages: AnchorageLayer
    ) -> None:
        lat, lon = OPEN_WATER
        obs = series("222", [0, 600, 1200, 1800], lat, lon)
        obs += [ping("222", 2400, lat, lon, sog=5.0)]  # moving ping ends stay 1
        obs += series("222", [3000, 3600, 4200, 4800], lat, lon)
        first = run(obs, berths, anchorages)
        second = run(list(obs), berths, anchorages)
        assert [s.stay_id for s in first.stay_points] == ["222_0001", "222_0002"]
        assert first.stay_points == second.stay_points

    def test_vessel_type_all_null(
        self, berths: BerthExclusionLayer, anchorages: AnchorageLayer
    ) -> None:
        obs = series("333", [0, 600, 1200, 1800], *OPEN_WATER, vessel_type=None)
        assert run(obs, berths, anchorages).stay_points[0].vessel_type is None


# ---------------------------------------------------------------------------
# Rejection boundaries
# ---------------------------------------------------------------------------


class TestBoundaries:
    @pytest.mark.parametrize(("end_s", "emitted"), [(1799.0, False), (1800.0, True)])
    def test_min_duration(
        self, berths: BerthExclusionLayer, anchorages: AnchorageLayer, end_s: float, emitted: bool
    ) -> None:
        obs = series("1", [0.0, 900.0, end_s], *OPEN_WATER)
        stays = run(obs, berths, anchorages).stay_points
        assert (len(stays) == 1) is emitted
        if emitted:
            assert stays[0].duration_s == 1800.0

    @pytest.mark.parametrize(
        ("times", "emitted"), [([0.0, 1800.0], False), ([0.0, 900.0, 1800.0], True)]
    )
    def test_min_points(
        self,
        berths: BerthExclusionLayer,
        anchorages: AnchorageLayer,
        times: list[float],
        emitted: bool,
    ) -> None:
        obs = series("1", times, *OPEN_WATER)
        stays = run(obs, berths, anchorages, max_gap_s=1800.0).stay_points
        assert (len(stays) == 1) is emitted

    @pytest.mark.parametrize(("sog", "emitted"), [(1.0, True), (1.01, False)])
    def test_max_sog(
        self, berths: BerthExclusionLayer, anchorages: AnchorageLayer, sog: float, emitted: bool
    ) -> None:
        obs = series("1", [0, 600, 1200, 1800], *OPEN_WATER, sog=sog)
        assert (len(run(obs, berths, anchorages).stay_points) == 1) is emitted

    def test_moving_ping_splits_episode(
        self, berths: BerthExclusionLayer, anchorages: AnchorageLayer
    ) -> None:
        lat, lon = OPEN_WATER
        obs = series("1", [0, 600], lat, lon)
        obs += [ping("1", 1200, lat, lon, sog=1.01)]
        obs += series("1", [1800, 2400], lat, lon)
        assert run(obs, berths, anchorages).stay_points == ()

    def test_displacement_within_limit(
        self, berths: BerthExclusionLayer, anchorages: AnchorageLayer
    ) -> None:
        lat, lon = OPEN_WATER
        near = destination(lat, lon, 0.0, 499.9)
        obs = [
            ping("1", 0, lat, lon),
            ping("1", 600, *near),
            ping("1", 1200, lat, lon),
            ping("1", 1800, lat, lon),
        ]
        stays = run(obs, berths, anchorages).stay_points
        assert len(stays) == 1 and stays[0].num_points == 4
        assert stays[0].max_anchor_displacement_m == pytest.approx(499.9, abs=1e-6)

    def test_displacement_split_starts_new_stay(
        self, berths: BerthExclusionLayer, anchorages: AnchorageLayer
    ) -> None:
        lat, lon = OPEN_WATER
        far = destination(lat, lon, 0.0, 500.1)
        obs = series("1", [0, 600], lat, lon)  # 2-point episode -> dropped
        displaced = series("1", [1200, 1800, 2400, 3000], *far)
        stays = run(obs + displaced, berths, anchorages).stay_points
        assert len(stays) == 1
        stay = stays[0]
        assert stay.stay_id == "1_0001"
        assert stay.num_points == 4 and stay.duration_s == 1800.0
        assert stay.start_ts_utc == T0 + timedelta(seconds=1200)
        assert stay.first_source_row == displaced[0].source_row
        assert stay.max_anchor_displacement_m == 0.0


class TestEligibility:
    @pytest.mark.parametrize(
        ("sog", "implied", "expected"),
        [
            (None, 0.4, True),
            (None, 1.5, False),
            (None, None, False),
            (math.nan, 0.4, True),
            (math.nan, math.nan, False),
            (0.5, 9.0, True),  # SOG takes precedence over implied speed
            (2.0, 0.1, False),
        ],
    )
    def test_is_stationary_eligible(
        self, sog: float | None, implied: float | None, expected: bool
    ) -> None:
        assert is_stationary_eligible(sog, implied, 1.0) is expected

    @pytest.mark.parametrize(("implied", "emitted"), [(0.4, True), (1.5, False), (None, False)])
    def test_null_sog_fallback_end_to_end(
        self,
        berths: BerthExclusionLayer,
        anchorages: AnchorageLayer,
        implied: float | None,
        emitted: bool,
    ) -> None:
        obs = series("1", [0, 600, 1200, 1800], *OPEN_WATER, sog=None, implied=implied)
        assert (len(run(obs, berths, anchorages).stay_points) == 1) is emitted

    def test_null_ping_fails_closed_and_ends_episode(
        self, berths: BerthExclusionLayer, anchorages: AnchorageLayer
    ) -> None:
        lat, lon = OPEN_WATER
        obs = series("1", [0, 600, 1200], lat, lon)
        obs += [ping("1", 1500, lat, lon, sog=None, implied=None)]
        obs += series("1", [1800, 2400], lat, lon)
        assert run(obs, berths, anchorages).stay_points == ()


# ---------------------------------------------------------------------------
# Gaps, boundary and day-truncation flags
# ---------------------------------------------------------------------------


class TestGapsAndFlags:
    def test_silence_gap_split_vs_merge(
        self, berths: BerthExclusionLayer, anchorages: AnchorageLayer
    ) -> None:
        assert MAX_GAP_SENSITIVITY_S == (900.0, 1200.0, 1800.0)
        lat, lon = OPEN_WATER
        before = [0.0, 600.0, 1200.0, 1800.0]
        after = [1800.0 + 948.0 + 600.0 * k for k in range(4)]
        obs = series("1", before + after, lat, lon)
        split = run(obs, berths, anchorages, max_gap_s=900.0).stay_points
        assert [s.num_points for s in split] == [4, 4]
        assert [s.max_internal_gap_s for s in split] == [600.0, 600.0]
        merged = run(obs, berths, anchorages, max_gap_s=1200.0).stay_points
        assert len(merged) == 1
        assert merged[0].num_points == 8
        assert merged[0].max_internal_gap_s == 948.0
        assert merged[0].duration_s == 1800.0 + 948.0 + 1800.0

    @pytest.mark.parametrize(("offset_m", "expected"), [(400.0, True), (1000.0, False)])
    def test_near_study_boundary(
        self,
        berths: BerthExclusionLayer,
        anchorages: AnchorageLayer,
        offset_m: float,
        expected: bool,
    ) -> None:
        lat, lon = destination(33.7, -118.4, 90.0, offset_m)
        assert distance_to_bbox_edges_m(lat, lon, (33.5, -118.4, 33.9, -118.0)) == pytest.approx(
            offset_m, abs=1e-6
        )
        obs = series("1", [0, 600, 1200, 1800], lat, lon)
        assert run(obs, berths, anchorages).stay_points[0].near_study_boundary is expected

    def test_boundary_any_member_and_outside(
        self, berths: BerthExclusionLayer, anchorages: AnchorageLayer
    ) -> None:
        bbox = (33.5, -118.4, 33.9, -118.0)
        assert distance_to_bbox_edges_m(33.95, -118.2, bbox) == 0.0
        north_edge = destination(33.9, -118.2, 180.0, 300.0)
        assert distance_to_bbox_edges_m(*north_edge, bbox) == pytest.approx(300.0, abs=1e-6)
        lat, lon = destination(33.7, -118.4, 90.0, 900.0)
        member = destination(lat, lon, 270.0, 450.0)  # one member 450 m from the edge
        obs = series("1", [0, 600, 1200], lat, lon) + [ping("1", 1800, *member)]
        assert run(obs, berths, anchorages).stay_points[0].near_study_boundary is True

    @pytest.mark.parametrize(
        ("start", "end", "expected"),
        [
            (datetime(2025, 1, 1, 0, 5, tzinfo=UTC), datetime(2025, 1, 1, 0, 45, tzinfo=UTC), True),
            (
                datetime(2025, 1, 1, 23, 10, tzinfo=UTC),
                datetime(2025, 1, 1, 23, 52, tzinfo=UTC),
                True,
            ),
            (
                datetime(2025, 1, 1, 10, 0, tzinfo=UTC),
                datetime(2025, 1, 1, 12, 0, tzinfo=UTC),
                False,
            ),
        ],
    )
    def test_day_truncation(
        self,
        berths: BerthExclusionLayer,
        anchorages: AnchorageLayer,
        start: datetime,
        end: datetime,
        expected: bool,
    ) -> None:
        span = (end - start).total_seconds()
        times = [0.0]
        while times[-1] + 600.0 < span:
            times.append(times[-1] + 600.0)
        times.append(span)
        obs = [ping("1", t, *OPEN_WATER, start=start) for t in times]
        stays = run(obs, berths, anchorages).stay_points
        assert len(stays) == 1
        assert stays[0].is_day_truncated is expected

    def test_day_truncation_rule_edges(self) -> None:
        midnight = 1_735_689_600 * 1_000_000  # 2025-01-01T00:00:00Z
        assert is_day_truncated(midnight + 900_000_000, midnight + 7_200_000_000, 900.0)
        assert not is_day_truncated(midnight + 901_000_000, midnight + 7_200_000_000, 900.0)
        day_end = midnight + 86_400_000_000
        assert is_day_truncated(midnight + 36_000_000_000, day_end - 900_000_000, 900.0)
        assert not is_day_truncated(midnight + 36_000_000_000, day_end - 901_000_000, 900.0)


# ---------------------------------------------------------------------------
# Vessel isolation, ordering and quality filtering
# ---------------------------------------------------------------------------


class TestVesselsAndOrdering:
    def test_interleaved_vessels_never_mix(
        self, berths: BerthExclusionLayer, anchorages: AnchorageLayer
    ) -> None:
        lat, lon = OPEN_WATER
        other = (33.60, -118.20)
        obs: list[StayPointObservation] = []
        for k in range(4):
            obs.append(ping("B", 600.0 * k, *other))
            obs.append(ping("A", 600.0 * k, lat, lon))
            obs.append(ping("C", 600.0 * k + 300.0, lat, lon, sog=9.0))  # moving vessel
        result = run(obs, berths, anchorages)
        assert [s.stay_id for s in result.stay_points] == ["A_0001", "B_0001"]
        assert all(s.num_points == 4 for s in result.stay_points)
        a, b = result.stay_points
        assert haversine_distance_meters(a.centroid_lat, a.centroid_lon, lat, lon) < 0.01
        assert haversine_distance_meters(b.centroid_lat, b.centroid_lon, *other) < 0.01
        assert result.unique_vessels_input == 3
        assert result.unique_vessels_with_stays == 2

    def test_backward_timestamp_rejected(
        self, berths: BerthExclusionLayer, anchorages: AnchorageLayer
    ) -> None:
        obs = series("1", [0, 600, 300, 1200], *OPEN_WATER)
        with pytest.raises(ValueError, match="backwards"):
            run(obs, berths, anchorages)

    def test_equal_timestamps_need_increasing_source_row(
        self, berths: BerthExclusionLayer, anchorages: AnchorageLayer
    ) -> None:
        lat, lon = OPEN_WATER
        a = ping("1", 600, lat, lon)
        b = ping("1", 600, lat, lon)
        ok = [ping("1", 0, lat, lon), a, b, ping("1", 1200, lat, lon), ping("1", 1800, lat, lon)]
        assert len(run(ok, berths, anchorages).stay_points) == 1
        with pytest.raises(ValueError, match="canonical"):
            run([ok[0], b, a, ok[3], ok[4]], berths, anchorages)

    def test_quality_filter_excludes_conflicts(
        self, berths: BerthExclusionLayer, anchorages: AnchorageLayer
    ) -> None:
        lat, lon = OPEN_WATER
        far = destination(lat, lon, 45.0, 5000.0)
        obs = series("1", [0, 600], lat, lon)
        obs.append(ping("1", 600, *far, flags=(FLAG_TIMESTAMP_POSITION_CONFLICT,)))
        obs.append(ping("1", 900, lat, lon, flags=(FLAG_MISSING_COG,)))
        obs += series("1", [1200, 1800], lat, lon)
        result = run(obs, berths, anchorages)
        assert result.total_rows == 6 and result.filtered_rows == 5 and result.excluded_rows == 1
        assert dict(result.excluded_breakdown) == {FLAG_TIMESTAMP_POSITION_CONFLICT: 1}
        assert len(result.stay_points) == 1 and result.stay_points[0].num_points == 5
        unfiltered = extract_stay_points(
            obs,
            berths,
            anchorages,
            policy=QualityFilterPolicy(exclude_timestamp_conflicts=False),
        )
        assert unfiltered.excluded_rows == 0
        assert len(unfiltered.stay_points) == 0  # the 5 km jump breaks the episode

    def test_non_finite_coordinates_rejected(
        self, berths: BerthExclusionLayer, anchorages: AnchorageLayer
    ) -> None:
        with pytest.raises(ValueError, match="non-finite"):
            run([ping("1", 0, math.nan, -118.2)], berths, anchorages)

    def test_empty_input(self, berths: BerthExclusionLayer, anchorages: AnchorageLayer) -> None:
        result = run([], berths, anchorages)
        assert result.stay_points == () and result.total_rows == 0
        assert dict(result.class_counts) == {
            "BERTHED": 0,
            "ANCHORED_DESIGNATED": 0,
            "STATIONARY_UNDESIGNATED": 0,
        }


# ---------------------------------------------------------------------------
# End-to-end classification
# ---------------------------------------------------------------------------

SCENARIOS: dict[str, tuple[float, float]] = {
    "B_normal": (33.715, -118.085),
    "QxD": (33.715, -118.0425),
    "B_deep": (33.7075, -118.0925),
    "D_explosives": (33.702, -118.048),
    "explosives_outer": (33.695, -118.035),
    "undesignated": OPEN_WATER,
    "berth_line_in_N": (33.71, -118.25),
    "berth_point_30m": destination(*BERTH_POINT, 45.0, 30.0),
    "berth_polygon": (33.785, -118.315),
}


@pytest.fixture(scope="module")
def scenario_result(
    berths: BerthExclusionLayer, anchorages: AnchorageLayer
) -> StayPointExtractionResult:
    obs: list[StayPointObservation] = []
    for name, (lat, lon) in SCENARIOS.items():
        obs += series(name, [0, 600, 1200, 1800], lat, lon)
    return extract_stay_points(obs, berths, anchorages)


class TestClassificationIntegration:
    def stay(self, result: StayPointExtractionResult, mmsi: str) -> Any:
        return next(s for s in result.stay_points if s.mmsi == mmsi)

    def test_berthed_stays_fully_excluded(self, scenario_result: StayPointExtractionResult) -> None:
        for mmsi, berth_id in [
            ("berth_line_in_N", "line"),
            ("berth_point_30m", "point"),
            ("berth_polygon", "poly"),
        ]:
            stay = self.stay(scenario_result, mmsi)
            assert stay.classification == "BERTHED" and stay.is_berthed
            assert stay.nearest_berth_id == berth_id
            assert stay.primary_anchorage_zone is None
            assert stay.special_anchorage_overlay is None and stay.deep_draft_subzone is None
            assert stay.all_matching_anchorages == ()
        assert self.stay(scenario_result, "berth_polygon").min_berth_distance_m == 0.0
        assert self.stay(scenario_result, "berth_point_30m").min_berth_distance_m == pytest.approx(
            30.0, abs=1e-3
        )
        # 100% deterministic exclusion: no BERTHED stay carries an anchorage assignment.
        for stay in scenario_result.stay_points:
            if stay.is_berthed:
                assert stay.primary_anchorage_zone is None

    def test_berthed_precedence_records_overlap(
        self, scenario_result: StayPointExtractionResult
    ) -> None:
        stay = self.stay(scenario_result, "berth_line_in_N")
        assert stay.overlapping_anchorage_zone == "N"
        assert dict(scenario_result.overlapping_anchorage_berth_counts) == {"N": 1}

    def test_designated_anchorages(self, scenario_result: StayPointExtractionResult) -> None:
        expected = {
            "B_normal": ("B", None, None, ("B",)),
            "QxD": ("D", None, None, ("D", "Q")),
            "B_deep": ("B", None, "B-7", ("B", "B-7")),
            "D_explosives": ("D", EXPLOSIVES_ANCHORAGE_ID, None, ("D", EXPLOSIVES_ANCHORAGE_ID)),
            "explosives_outer": (
                EXPLOSIVES_ANCHORAGE_ID,
                EXPLOSIVES_ANCHORAGE_ID,
                None,
                (EXPLOSIVES_ANCHORAGE_ID,),
            ),
        }
        for mmsi, (primary, overlay, deep, matches) in expected.items():
            stay = self.stay(scenario_result, mmsi)
            assert stay.classification == "ANCHORED_DESIGNATED", mmsi
            assert (
                stay.primary_anchorage_zone,
                stay.special_anchorage_overlay,
                stay.deep_draft_subzone,
                stay.all_matching_anchorages,
            ) == (primary, overlay, deep, matches), mmsi
            assert stay.overlapping_anchorage_zone is None

    def test_undesignated(self, scenario_result: StayPointExtractionResult) -> None:
        stay = self.stay(scenario_result, "undesignated")
        assert stay.classification == "STATIONARY_UNDESIGNATED"
        assert stay.primary_anchorage_zone is None

    def test_summary_counts(self, scenario_result: StayPointExtractionResult) -> None:
        r = scenario_result
        assert dict(r.class_counts) == {
            "BERTHED": 3,
            "ANCHORED_DESIGNATED": 5,
            "STATIONARY_UNDESIGNATED": 1,
        }
        assert dict(r.unique_vessels_by_class) == dict(r.class_counts)
        assert dict(r.primary_zone_counts) == {"B": 2, "D": 2, EXPLOSIVES_ANCHORAGE_ID: 1}
        assert dict(r.unique_vessels_by_primary_zone) == {
            "B": 2,
            "D": 2,
            EXPLOSIVES_ANCHORAGE_ID: 1,
        }
        assert dict(r.deep_draft_subzone_counts) == {"B-7": 1}
        assert r.explosives_overlay_count == 2
        assert r.near_boundary_count == 0 and r.day_truncated_count == 0
        assert r.unique_vessels_input == 9 and r.unique_vessels_with_stays == 9
        json.dumps(r.summary_dict())
        json.dumps([s.to_dict() for s in r.stay_points])

    @pytest.mark.parametrize(("buffer_m", "expected"), [(25.0, False), (50.0, True), (75.0, True)])
    def test_berth_buffer_sensitivity(
        self,
        berths: BerthExclusionLayer,
        anchorages: AnchorageLayer,
        buffer_m: float,
        expected: bool,
    ) -> None:
        assert buffer_m in BERTH_BUFFER_SENSITIVITY_M
        lat, lon = destination(*BERTH_POINT, 200.0, 40.0)
        obs = series("1", [0, 600, 1200, 1800], lat, lon)
        stay = run(obs, berths, anchorages, berth_buffer_m=buffer_m).stay_points[0]
        assert stay.is_berthed is expected
        assert stay.berth_buffer_m == buffer_m


# ---------------------------------------------------------------------------
# Config, helpers and serialization
# ---------------------------------------------------------------------------


class TestConfigAndHelpers:
    def test_defaults_match_adr(self) -> None:
        cfg = StayPointConfig()
        assert (cfg.max_displacement_m, cfg.min_duration_s, cfg.max_sog_knots) == (
            500.0,
            1800.0,
            1.0,
        )
        assert (cfg.min_points, cfg.max_gap_s, cfg.berth_buffer_m) == (3, 900.0, 75.0)
        assert cfg.study_bbox == (33.5, -118.4, 33.9, -118.0)
        assert cfg.boundary_margin_m == 500.0
        data = cfg.to_dict()
        assert data["study_bbox"] == [33.5, -118.4, 33.9, -118.0]
        assert "extractor_version" in data

    @pytest.mark.parametrize(
        "kwargs",
        [
            {"max_displacement_m": 0.0},
            {"min_duration_s": 0.0},
            {"max_sog_knots": -0.1},
            {"min_points": 1},
            {"min_points": 2.5},
            {"min_points": True},
            {"max_gap_s": 0.0},
            {"berth_buffer_m": -1.0},
            {"boundary_margin_m": -1.0},
            {"max_gap_s": math.inf},
            {"max_gap_s": math.nan},
            {"max_displacement_m": True},
            {"study_bbox": (33.9, -118.4, 33.5, -118.0)},
            {"study_bbox": (33.5, -118.4, 33.9)},
            {"study_bbox": (33.5, -118.4, 33.9, math.nan)},
        ],
    )
    def test_invalid_config(self, kwargs: dict[str, Any]) -> None:
        with pytest.raises(ValueError):
            StayPointConfig(**kwargs)

    def test_spherical_centroid(self) -> None:
        lat, lon = spherical_centroid([10.0, 10.0], [179.9, -179.9])  # antimeridian
        assert lat == pytest.approx(10.0, abs=1e-3)
        assert abs(abs(lon) - 180.0) < 1e-9
        lats = [33.70, 33.7004, 33.7002]
        lons = [-118.20, -118.2003, -118.2001]
        c_lat, c_lon = spherical_centroid(lats, lons)
        assert c_lat == pytest.approx(sum(lats) / 3, abs=1e-8)
        assert c_lon == pytest.approx(sum(lons) / 3, abs=1e-8)
        assert spherical_centroid([0.0, 0.0], [0.0, 180.0]) == (0.0, 0.0)  # degenerate fallback


# ---------------------------------------------------------------------------
# Parquet round trip
# ---------------------------------------------------------------------------


def _write_canonical_parquet(path: Path, rows: list[dict[str, Any]]) -> None:
    schema = get_canonical_arrow_schema()
    rows = sorted(rows, key=lambda r: (r["mmsi"], r["timestamp_utc"], r["source_row"]))
    data: dict[str, list[Any]] = {name: [] for name in schema.names}
    for row in rows:
        for name in schema.names:
            data[name].append(row.get(name))
    pq.write_table(pa.Table.from_pydict(data, schema=schema), str(path))


def _row(
    source_row: int, mmsi: str, t_s: float, lat: float, lon: float, **extra: Any
) -> dict[str, Any]:
    row: dict[str, Any] = {
        "source_row": source_row,
        "mmsi": mmsi,
        "timestamp_utc": T0 + timedelta(seconds=t_s),
        "latitude": lat,
        "longitude": lon,
        "sog": 0.2,
        "vessel_type": 70,
        "quality_flags": [],
    }
    row.update(extra)
    return row


class TestParquetRoundTrip:
    def test_round_trip(self, tmp_path: Path) -> None:
        anch_path = tmp_path / "anch.geojson"
        anch_path.write_text(json.dumps(ANCHORAGES_DOC), encoding="utf-8")
        berth_path = tmp_path / "berth.geojson"
        berth_path.write_text(json.dumps(BERTHS_DOC), encoding="utf-8")
        anchorages = AnchorageLayer.load(anch_path)
        berths = BerthExclusionLayer.load(berth_path)

        b_lat, b_lon = SCENARIOS["B_normal"]
        far = destination(b_lat, b_lon, 90.0, 3000.0)
        line_lat, line_lon = SCENARIOS["berth_line_in_N"]
        rows = [_row(10 + k, "200000001", 600.0 * k, b_lat, b_lon) for k in range(4)]
        rows.append(
            _row(
                20,
                "200000001",
                600.0,
                *far,
                quality_flags=[FLAG_TIMESTAMP_POSITION_CONFLICT],
            )
        )
        rows += [
            _row(
                30 + k,
                "200000002",
                600.0 * k,
                line_lat,
                line_lon,
                sog=None,
                implied_speed_knots=0.3,
            )
            for k in range(4)
        ]
        rows += [_row(40 + k, "200000003", 600.0 * k, *OPEN_WATER, sog=8.0) for k in range(4)]
        path = tmp_path / "cleaned_ais.parquet"
        _write_canonical_parquet(path, rows)
        sha_before = compute_file_sha256(path)

        result = extract_stay_points_from_parquet(path, berths, anchorages)

        assert compute_file_sha256(path) == sha_before
        assert result.input_parquet_sha256 == sha_before
        assert (
            result.input_content_fingerprint_sha256
            == compute_content_fingerprint(path).content_fingerprint_sha256
        )
        assert result.anchorages_geojson_sha256 == compute_file_sha256(anch_path)
        assert result.berth_geojson_sha256 == compute_file_sha256(berth_path)
        assert result.extra_provenance["canonical_order_verified"] is True
        assert result.total_rows == 13 and result.filtered_rows == 12 and result.excluded_rows == 1
        assert dict(result.excluded_breakdown) == {FLAG_TIMESTAMP_POSITION_CONFLICT: 1}
        assert result.unique_vessels_input == 3 and result.unique_vessels_with_stays == 2
        assert dict(result.class_counts) == {
            "BERTHED": 1,
            "ANCHORED_DESIGNATED": 1,
            "STATIONARY_UNDESIGNATED": 0,
        }
        b_stay, berthed = result.stay_points
        assert b_stay.stay_id == "200000001_0001" and b_stay.num_points == 4
        assert b_stay.primary_anchorage_zone == "B"
        assert berthed.overlapping_anchorage_zone == "N"
        summary = result.summary_dict()
        assert summary["provenance"]["input_parquet_sha256"] == sha_before
        json.dumps(summary)

        fast = extract_stay_points_from_parquet(path, berths, anchorages, compute_fingerprint=False)
        assert fast.input_content_fingerprint_sha256 is None
        assert fast.stay_points == result.stay_points

    def test_missing_file(self, tmp_path: Path) -> None:
        layer_a = AnchorageLayer.from_geojson(ANCHORAGES_DOC)
        layer_b = BerthExclusionLayer.from_geojson(BERTHS_DOC)
        with pytest.raises(FileNotFoundError):
            extract_stay_points_from_parquet(tmp_path / "missing.parquet", layer_b, layer_a)
