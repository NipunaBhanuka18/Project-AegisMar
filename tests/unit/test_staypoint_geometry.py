"""Synthetic unit tests for the W4-01 geometry engine and berth/anchorage classifier (ADR-012).

Pure geometry: no AIS data and no reference files are read here. Offsets are generated with an
independent spherical destination-point formula so distance assertions do not reuse the code
under test.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pytest

from aegismar.spatial.haversine import EARTH_RADIUS_METERS, haversine_distance_meters
from aegismar.staypoint import (
    BERTH_BUFFER_SENSITIVITY_M,
    DEFAULT_BERTH_BUFFER_M,
    EXPLOSIVES_ANCHORAGE_ID,
    REQUIRED_METADATA_FIELDS,
    SPHERICAL_MODEL_MAX_RELATIVE_ERROR,
    AnchorageLayer,
    AnchorageZone,
    BerthExclusionLayer,
    BerthFeature,
    PolygonalGeometry,
    PreparedPolygon,
    PreparedRing,
    PreparedSegments,
    classify_point,
    haversine_distances_m,
    missing_metadata_fields,
    point_in_polygon,
    point_to_linestring_distance_m,
    point_to_multilinestring_distance_m,
    point_to_point_distance_m,
    point_to_segment_distance_m,
    polygonal_from_geojson,
)
from aegismar.staypoint.geometry import LOCATION_BOUNDARY, LOCATION_INSIDE, LOCATION_OUTSIDE

LAT0 = 33.70
LON0 = -118.20


def destination(
    lat: float, lon: float, bearing_deg: float, distance_m: float
) -> tuple[float, float]:
    """Independent spherical direct problem (great-circle destination point)."""
    delta = distance_m / EARTH_RADIUS_METERS
    theta = math.radians(bearing_deg)
    phi1 = math.radians(lat)
    lam1 = math.radians(lon)
    phi2 = math.asin(
        math.sin(phi1) * math.cos(delta) + math.cos(phi1) * math.sin(delta) * math.cos(theta)
    )
    lam2 = lam1 + math.atan2(
        math.sin(theta) * math.sin(delta) * math.cos(phi1),
        math.cos(delta) - math.sin(phi1) * math.sin(phi2),
    )
    return math.degrees(phi2), math.degrees(lam2)


def polygon(*rings: list[list[float]]) -> dict[str, Any]:
    return {"type": "Polygon", "coordinates": [list(ring) for ring in rings]}


def box(min_lon: float, min_lat: float, max_lon: float, max_lat: float) -> list[list[float]]:
    return [
        [min_lon, min_lat],
        [max_lon, min_lat],
        [max_lon, max_lat],
        [min_lon, max_lat],
        [min_lon, min_lat],
    ]


SQUARE = box(0.0, 0.0, 10.0, 10.0)
HOLE = box(3.0, 3.0, 6.0, 6.0)
L_SHAPE = [[0.0, 0.0], [10.0, 0.0], [10.0, 4.0], [4.0, 4.0], [4.0, 10.0], [0.0, 10.0], [0.0, 0.0]]


# ---------------------------------------------------------------------------
# Point-in-polygon
# ---------------------------------------------------------------------------


class TestRayCasting:
    def test_interior_and_exterior(self) -> None:
        geom = polygonal_from_geojson(polygon(SQUARE))
        assert geom.contains(5.0, 5.0)
        assert not geom.contains(5.0, 11.0)
        assert not geom.contains(-0.5, 5.0)

    def test_bbox_rejection(self) -> None:
        ring = PreparedRing.from_coordinates(SQUARE)
        assert ring.bbox == (0.0, 0.0, 10.0, 10.0)
        assert not ring.bbox_contains(50.0, 50.0)
        assert ring.locate(50.0, 50.0) == LOCATION_OUTSIDE
        geom = polygonal_from_geojson(polygon(SQUARE))
        assert not geom.contains(-80.0, 170.0)

    def test_polygon_with_hole(self) -> None:
        geom = polygonal_from_geojson(polygon(SQUARE, HOLE))
        assert geom.contains(1.0, 1.0)  # inside outer ring, outside hole
        assert not geom.contains(4.5, 4.5)  # inside hole => outside polygon
        assert geom.contains(4.5, 3.0)  # on hole edge => inside (closed set)
        assert geom.contains(3.0, 3.0)  # on hole vertex => inside (closed set)
        assert geom.contains(6.0, 4.5)  # on vertical hole edge

    def test_multipolygon(self) -> None:
        geom = polygonal_from_geojson(
            {
                "type": "MultiPolygon",
                "coordinates": [[SQUARE, HOLE], [box(20.0, 20.0, 30.0, 30.0)]],
            }
        )
        assert geom.contains(25.0, 25.0)
        assert geom.contains(1.0, 1.0)
        assert not geom.contains(15.0, 15.0)
        assert not geom.contains(4.5, 4.5)
        assert geom.bbox == (0.0, 0.0, 30.0, 30.0)

    @pytest.mark.parametrize("vertex", [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)])
    def test_exact_vertex_hit(self, vertex: tuple[float, float]) -> None:
        lon, lat = vertex
        ring = PreparedRing.from_coordinates(SQUARE)
        assert ring.locate(lat, lon) == LOCATION_BOUNDARY
        assert polygonal_from_geojson(polygon(SQUARE)).contains(lat, lon)

    def test_horizontal_and_vertical_edge_hits(self) -> None:
        geom = polygonal_from_geojson(polygon(SQUARE))
        assert geom.contains(0.0, 5.0)  # bottom horizontal edge
        assert geom.contains(10.0, 7.25)  # top horizontal edge
        assert geom.contains(3.3, 0.0)  # left vertical edge
        assert geom.contains(3.3, 10.0)  # right vertical edge

    def test_collinear_with_edge_but_outside_segment(self) -> None:
        geom = polygonal_from_geojson(polygon(SQUARE))
        assert not geom.contains(0.0, 15.0)  # on the bottom edge's line, beyond the vertex
        assert not geom.contains(0.0, -2.0)
        assert not geom.contains(15.0, 10.0)

    def test_diagonal_edge_exact_hit(self) -> None:
        triangle = [[0.0, 0.0], [10.0, 0.0], [10.0, 10.0], [0.0, 0.0]]
        geom = polygonal_from_geojson(polygon(triangle))
        assert geom.contains(5.0, 5.0)  # on hypotenuse
        assert geom.contains(2.0, 8.0)
        assert not geom.contains(8.0, 2.0)

    def test_ray_through_vertex_counts_once(self) -> None:
        diamond = [[5.0, 0.0], [10.0, 5.0], [5.0, 10.0], [0.0, 5.0], [5.0, 0.0]]
        geom = polygonal_from_geojson(polygon(diamond))
        assert geom.contains(5.0, 5.0)  # ray at y=5 passes through vertex (10, 5)
        assert not geom.contains(5.0, -1.0)  # ray through both side vertices, outside
        assert not geom.contains(5.0, 11.0)

    def test_concave_l_shape(self) -> None:
        geom = polygonal_from_geojson(polygon(L_SHAPE))
        assert geom.contains(8.0, 2.0)  # vertical arm (lat=8, lon=2)
        assert geom.contains(2.0, 8.0)  # horizontal arm (lat=2, lon=8)
        assert not geom.contains(7.0, 7.0)  # in the notch
        assert geom.contains(4.0, 7.0)  # reflex-corner horizontal edge
        assert geom.contains(4.0, 4.0)  # reflex vertex

    def test_unclosed_ring_is_closed(self) -> None:
        ring = PreparedRing.from_coordinates(SQUARE[:-1])
        assert ring.lons.shape[0] == 5
        assert ring.locate(5.0, 5.0) == LOCATION_INSIDE

    def test_batch_matches_scalar(self) -> None:
        rng = np.random.default_rng(1234)
        geom = polygonal_from_geojson(
            {"type": "MultiPolygon", "coordinates": [[SQUARE, HOLE], [L_SHAPE]]}
        )
        lats = np.concatenate([rng.uniform(-2.0, 12.0, 500), [0.0, 3.0, 4.5, 4.0, 10.0]])
        lons = np.concatenate([rng.uniform(-2.0, 12.0, 500), [5.0, 3.0, 3.0, 7.0, 10.0]])
        batch = geom.contains_many(lats, lons)
        scalar = np.array(
            [geom.contains(float(a), float(b)) for a, b in zip(lats, lons, strict=True)]
        )
        np.testing.assert_array_equal(batch, scalar)
        ring = PreparedRing.from_coordinates(L_SHAPE)
        locs = ring.locate_many(lats, lons)
        expected = [ring.locate(float(a), float(b)) for a, b in zip(lats, lons, strict=True)]
        np.testing.assert_array_equal(locs, expected)

    def test_point_in_polygon_convenience_and_validation(self) -> None:
        assert point_in_polygon(5.0, 5.0, polygon(SQUARE))
        with pytest.raises(ValueError):
            point_in_polygon(91.0, 5.0, polygon(SQUARE))
        with pytest.raises(ValueError):
            point_in_polygon(math.nan, 5.0, polygon(SQUARE))

    def test_invalid_geometries(self) -> None:
        with pytest.raises(ValueError):
            PreparedRing.from_coordinates([[0.0, 0.0], [1.0, 1.0], [0.0, 0.0]])
        with pytest.raises(ValueError):
            polygonal_from_geojson({"type": "LineString", "coordinates": [[0, 0], [1, 1]]})
        with pytest.raises(ValueError):
            polygonal_from_geojson({"type": "Polygon"})
        with pytest.raises(ValueError):
            PreparedPolygon.from_coordinates([])
        with pytest.raises(ValueError):
            PolygonalGeometry.from_polygons([])
        with pytest.raises(ValueError):
            PreparedRing.from_coordinates([[0.0, 0.0], [math.inf, 1.0], [1.0, 0.0], [0.0, 0.0]])


# ---------------------------------------------------------------------------
# Spherical distances
# ---------------------------------------------------------------------------


def _dense_great_circle_min(
    lat: float, lon: float, a: tuple[float, float], b: tuple[float, float]
) -> float:
    """Brute-force oracle: minimum haversine to 20,001 slerp samples of segment a->b."""

    def unit(la: float, lo: float) -> np.ndarray:
        p, q = math.radians(la), math.radians(lo)
        return np.array([math.cos(p) * math.cos(q), math.cos(p) * math.sin(q), math.sin(p)])

    ua, ub = unit(*a), unit(*b)
    omega = math.acos(max(-1.0, min(1.0, float(ua @ ub))))
    t = np.linspace(0.0, 1.0, 20001)
    if omega == 0.0:
        pts = np.repeat(ua[None, :], t.shape[0], axis=0)
    else:
        pts = (np.sin((1 - t) * omega)[:, None] * ua + np.sin(t * omega)[:, None] * ub) / math.sin(
            omega
        )
    lats = np.degrees(np.arcsin(np.clip(pts[:, 2], -1, 1)))
    lons = np.degrees(np.arctan2(pts[:, 1], pts[:, 0]))
    return min(
        haversine_distance_meters(lat, lon, float(x), float(y))
        for x, y in zip(lats, lons, strict=True)
    )


class TestSphericalDistances:
    def test_error_bound_constant(self) -> None:
        assert SPHERICAL_MODEL_MAX_RELATIVE_ERROR == 0.005
        assert DEFAULT_BERTH_BUFFER_M * SPHERICAL_MODEL_MAX_RELATIVE_ERROR <= 0.4

    def test_point_to_point_reuses_project_haversine(self) -> None:
        rng = np.random.default_rng(7)
        lats = rng.uniform(33.5, 33.9, 50)
        lons = rng.uniform(-118.4, -118.0, 50)
        vector = haversine_distances_m(LAT0, LON0, lats, lons)
        for la, lo, d in zip(lats, lons, vector, strict=True):
            expected = haversine_distance_meters(LAT0, LON0, float(la), float(lo))
            assert point_to_point_distance_m(LAT0, LON0, float(la), float(lo)) == expected
            assert d == pytest.approx(expected, rel=1e-12, abs=1e-9)

    def test_perpendicular_projection_onto_segment_interior(self) -> None:
        lat_a, lat_b = 33.70, 33.72  # meridian segment (a great circle)
        lat_p, lon_p = destination(33.71, LON0, 90.0, 100.0)
        distance = point_to_segment_distance_m(lat_p, lon_p, lat_a, LON0, lat_b, LON0)
        assert distance == pytest.approx(100.0, abs=1e-6)
        assert distance < haversine_distance_meters(lat_p, lon_p, lat_a, LON0)

    def test_projection_past_both_endpoints_uses_endpoint(self) -> None:
        lat_a, lat_b = 33.70, 33.72
        north = destination(lat_b, LON0, 30.0, 200.0)
        south = destination(lat_a, LON0, 200.0, 150.0)
        d_north = point_to_segment_distance_m(*north, lat_a, LON0, lat_b, LON0)
        d_south = point_to_segment_distance_m(*south, lat_a, LON0, lat_b, LON0)
        assert d_north == pytest.approx(200.0, abs=1e-6)
        assert d_south == pytest.approx(150.0, abs=1e-6)
        assert d_north == pytest.approx(haversine_distance_meters(*north, lat_b, LON0), abs=1e-9)

    def test_point_on_segment_is_zero(self) -> None:
        assert point_to_segment_distance_m(33.71, LON0, 33.70, LON0, 33.72, LON0) < 1e-6
        a = (LAT0, LON0)
        b = destination(LAT0, LON0, 63.0, 800.0)
        mid = destination(LAT0, LON0, 63.0, 400.0)
        assert point_to_segment_distance_m(*mid, *a, *b) < 1e-6
        assert point_to_segment_distance_m(*b, *a, *b) == 0.0

    @pytest.mark.parametrize("length_m", [0.01, 0.5, 5.0, 800.0])
    def test_short_segment_numerical_stability(self, length_m: float) -> None:
        # Regression: a plain a x b normal loses ~eps/|a x b| of direction, which would bias
        # cross-track distance by decimetres for centimetre-scale segments.
        a = (LAT0, LON0)
        b = destination(LAT0, LON0, 63.0, length_m)
        mid = destination(LAT0, LON0, 63.0, length_m / 2.0)
        assert point_to_segment_distance_m(*mid, *a, *b) < 1e-6
        side = destination(*mid, 153.0, 74.9)  # perpendicular offset from the midpoint
        assert point_to_segment_distance_m(*side, *a, *b) == pytest.approx(74.9, abs=1e-4)

    def test_zero_length_segment(self) -> None:
        p = destination(LAT0, LON0, 45.0, 60.0)
        distance = point_to_segment_distance_m(*p, LAT0, LON0, LAT0, LON0)
        assert distance == pytest.approx(haversine_distance_meters(*p, LAT0, LON0), abs=1e-9)
        assert distance == pytest.approx(60.0, abs=1e-6)

    def test_linestring_and_multilinestring_minimum(self) -> None:
        line1 = [[LON0, 33.70], [LON0, 33.71], [-118.19, 33.71]]
        line2 = [[-118.30, 33.80], [-118.29, 33.80]]
        p = destination(33.705, LON0, 270.0, 40.0)
        assert point_to_linestring_distance_m(*p, line1) == pytest.approx(40.0, abs=1e-6)
        assert point_to_multilinestring_distance_m(*p, [line2, line1]) == pytest.approx(
            40.0, abs=1e-6
        )
        assert point_to_multilinestring_distance_m(*p, [line2]) > 10_000.0
        with pytest.raises(ValueError):
            point_to_multilinestring_distance_m(*p, [])

    def test_against_dense_sampling_oracle(self) -> None:
        rng = np.random.default_rng(99)
        for _ in range(12):
            a = (float(rng.uniform(33.6, 33.8)), float(rng.uniform(-118.3, -118.1)))
            b = destination(*a, float(rng.uniform(0, 360)), float(rng.uniform(5, 2000)))
            p = destination(*a, float(rng.uniform(0, 360)), float(rng.uniform(0, 1500)))
            expected = _dense_great_circle_min(*p, a, b)
            assert point_to_segment_distance_m(*p, *a, *b) == pytest.approx(expected, abs=0.02)

    def test_prepared_segments_owners_and_empty(self) -> None:
        empty = PreparedSegments.from_lines([])
        assert empty.size == 0
        assert empty.min_distance_m(LAT0, LON0) is None
        assert empty.distances_m(LAT0, LON0).shape == (0,)
        segs = PreparedSegments.from_lines(
            [[[LON0, 33.70], [LON0, 33.71]], [[-118.1, 33.70], [-118.1, 33.71]]], owners=[7, 9]
        )
        found = segs.min_distance_m(33.705, -118.1001)
        assert found is not None and found[1] == 9
        single = PreparedSegments.from_lines([[[LON0, LAT0]]])
        assert bool(single.degenerate[0])
        with pytest.raises(ValueError):
            PreparedSegments.from_lines([[[0.0, 0.0], [1.0, 1.0]]], owners=[1, 2])


# ---------------------------------------------------------------------------
# Synthetic berth & anchorage classification
# ---------------------------------------------------------------------------

D = 0.01  # ~1.1 km of latitude


def zone_feature(
    zone_id: str, rank: int | None, role: str, ring: list[list[float]], group: str = "commercial"
) -> dict[str, Any]:
    return {
        "type": "Feature",
        "properties": {
            "zone_id": zone_id,
            "zone_name": f"Zone {zone_id}",
            "cfr_section": "33 CFR 110.214(test)",
            "zone_group": group,
            "primary_rank": rank,
            "layer_role": role,
        },
        "geometry": polygon(ring),
    }


def berth_feature(feature_id: str, geometry: dict[str, Any]) -> dict[str, Any]:
    return {"type": "Feature", "properties": {"feature_id": feature_id}, "geometry": geometry}


def fc(features: list[dict[str, Any]], metadata: dict[str, Any] | None = None) -> dict[str, Any]:
    doc: dict[str, Any] = {"type": "FeatureCollection", "features": features}
    if metadata is not None:
        doc["metadata"] = metadata
    return doc


# Anchorage layout (lon, lat), all well east of the berth infrastructure at LON0:
#   B  [-118.10,-118.08] x [33.70,33.72] rank 1, with deep-draft B-7 inside
#   D  [-118.06,-118.04] x [33.70,33.72] rank 3
#   Q  [-118.045,-118.03] x [33.70,33.72] rank 9 (overlaps D in a wedge)
#   EXPLOSIVES [-118.05,-118.02] x [33.69,33.705] rank 16 (overlaps D and Q, outer part alone)
#   N  around the berth line at LON0 (rank 7)
ANCHORAGES = fc(
    [
        zone_feature("B", 1, "primary", box(-118.10, 33.70, -118.08, 33.72)),
        zone_feature("D", 3, "primary", box(-118.06, 33.70, -118.04, 33.72)),
        zone_feature("Q", 9, "primary", box(-118.045, 33.70, -118.03, 33.72), "general"),
        zone_feature("N", 7, "primary", box(LON0 - D, 33.69, LON0 + D, 33.73), "general"),
        zone_feature(
            EXPLOSIVES_ANCHORAGE_ID,
            16,
            "explosives_overlay_fallback",
            box(-118.05, 33.69, -118.02, 33.705),
            "explosives",
        ),
        zone_feature(
            "B-7", None, "deep_draft_subzone", box(-118.095, 33.705, -118.09, 33.71), "deep_draft"
        ),
    ]
)

HOLE_POLY = polygon(box(-118.30, 33.80, -118.28, 33.82), box(-118.295, 33.805, -118.285, 33.815))
BERTHS = fc(
    [
        berth_feature(
            "line", {"type": "LineString", "coordinates": [[LON0, 33.70], [LON0, 33.72]]}
        ),
        berth_feature("point", {"type": "Point", "coordinates": [-118.25, 33.75]}),
        berth_feature("poly_with_hole", HOLE_POLY),
        berth_feature(
            "multipoly",
            {
                "type": "MultiPolygon",
                "coordinates": [
                    [box(-118.40, 33.60, -118.39, 33.61)],
                    [box(-118.38, 33.60, -118.37, 33.61)],
                ],
            },
        ),
        berth_feature(
            "multiline",
            {
                "type": "MultiLineString",
                "coordinates": [
                    [[-118.35, 33.85], [-118.34, 33.85]],
                    [[-118.33, 33.86], [-118.32, 33.86]],
                ],
            },
        ),
    ]
)


@pytest.fixture(scope="module")
def anchorages() -> AnchorageLayer:
    return AnchorageLayer.from_geojson(ANCHORAGES)


@pytest.fixture(scope="module")
def berths() -> BerthExclusionLayer:
    return BerthExclusionLayer.from_geojson(BERTHS)


class TestBerthExclusion:
    def test_inside_polygon_and_outside_hole(
        self, berths: BerthExclusionLayer, anchorages: AnchorageLayer
    ) -> None:
        inside = classify_point(33.802, -118.298, berths, anchorages)
        assert inside.classification == "BERTHED" and inside.is_berthed
        assert inside.min_berth_distance_m == 0.0 and inside.nearest_berth_id == "poly_with_hole"
        in_hole = classify_point(
            33.81, -118.29, berths, anchorages
        )  # hole centre, ~460 m from ring
        assert not in_hole.is_berthed
        assert in_hole.min_berth_distance_m is not None and in_hole.min_berth_distance_m > 400.0
        assert in_hole.classification == "STATIONARY_UNDESIGNATED"
        on_hole_edge = classify_point(33.805, -118.29, berths, anchorages)
        assert on_hole_edge.is_berthed and on_hole_edge.min_berth_distance_m == 0.0

    def test_multipolygon_parts(
        self, berths: BerthExclusionLayer, anchorages: AnchorageLayer
    ) -> None:
        for lat, lon in [(33.605, -118.395), (33.605, -118.375)]:
            result = classify_point(lat, lon, berths, anchorages)
            assert result.is_berthed and result.nearest_berth_id == "multipoly"
            assert result.min_berth_distance_m == 0.0
        between = classify_point(33.605, -118.385, berths, anchorages)
        assert not between.is_berthed
        assert between.min_berth_distance_m is not None and between.min_berth_distance_m > 400.0

    @pytest.mark.parametrize(("offset_m", "expected"), [(74.9, True), (75.0, True), (75.1, False)])
    def test_linestring_buffer_boundary(
        self,
        berths: BerthExclusionLayer,
        anchorages: AnchorageLayer,
        offset_m: float,
        expected: bool,
    ) -> None:
        lat, lon = destination(33.705, LON0, 270.0, offset_m)
        result = classify_point(lat, lon, berths, anchorages)
        assert result.is_berthed is expected
        assert result.nearest_berth_id == "line"
        assert result.min_berth_distance_m == pytest.approx(offset_m, abs=1e-6)

    @pytest.mark.parametrize(("offset_m", "expected"), [(74.9, True), (75.1, False)])
    def test_point_buffer_boundary(
        self,
        berths: BerthExclusionLayer,
        anchorages: AnchorageLayer,
        offset_m: float,
        expected: bool,
    ) -> None:
        lat, lon = destination(33.75, -118.25, 137.0, offset_m)
        result = classify_point(lat, lon, berths, anchorages)
        assert result.is_berthed is expected
        assert result.nearest_berth_id == "point"
        assert result.classification == ("BERTHED" if expected else "STATIONARY_UNDESIGNATED")

    def test_multilinestring_buffer(
        self, berths: BerthExclusionLayer, anchorages: AnchorageLayer
    ) -> None:
        lat, lon = destination(33.86, -118.325, 0.0, 30.0)
        result = classify_point(lat, lon, berths, anchorages)
        assert result.is_berthed and result.nearest_berth_id == "multiline"
        # The segment runs along a parallel; its great circle bulges ~11 mm poleward, so the
        # true spherical distance is slightly below 30 m. Compare with the dense-sampling oracle.
        expected = _dense_great_circle_min(lat, lon, (33.86, -118.33), (33.86, -118.32))
        assert result.min_berth_distance_m == pytest.approx(expected, abs=1e-3)
        assert 29.98 < expected < 30.0

    @pytest.mark.parametrize(
        ("offset_m", "expected"),
        [
            (20.0, (True, True, True)),
            (40.0, (False, True, True)),
            (60.0, (False, False, True)),
            (80.0, (False, False, False)),
        ],
    )
    def test_buffer_sensitivity(
        self,
        berths: BerthExclusionLayer,
        anchorages: AnchorageLayer,
        offset_m: float,
        expected: tuple[bool, bool, bool],
    ) -> None:
        assert BERTH_BUFFER_SENSITIVITY_M == (25.0, 50.0, 75.0)
        lat, lon = destination(33.71, LON0, 90.0, offset_m)
        flags = tuple(
            classify_point(lat, lon, berths, anchorages, berth_buffer_m=b).is_berthed
            for b in BERTH_BUFFER_SENSITIVITY_M
        )
        assert flags == expected

    def test_berthed_precedence_records_overlap(
        self, berths: BerthExclusionLayer, anchorages: AnchorageLayer
    ) -> None:
        result = classify_point(33.71, LON0, berths, anchorages)  # on the berth line, inside N
        assert result.classification == "BERTHED"
        assert result.min_berth_distance_m is not None and result.min_berth_distance_m < 1e-6
        assert result.overlapping_anchorage_zone == "N"
        assert result.primary_anchorage_zone is None
        assert result.special_anchorage_overlay is None
        assert result.deep_draft_subzone is None
        assert result.all_matching_anchorages == ()
        far = classify_point(*destination(33.71, LON0, 90.0, 200.0), berths, anchorages)
        assert far.classification == "ANCHORED_DESIGNATED" and far.primary_anchorage_zone == "N"
        assert far.overlapping_anchorage_zone is None

    def test_empty_berth_layer(self, anchorages: AnchorageLayer) -> None:
        empty = BerthExclusionLayer([])
        assert len(empty) == 0 and empty.nearest(LAT0, LON0) is None
        result = classify_point(33.71, -118.09, empty, anchorages)
        assert result.min_berth_distance_m is None and result.nearest_berth_id is None
        assert result.classification == "ANCHORED_DESIGNATED"


class TestLayeredAnchorages:
    def test_normal_commercial_zone(
        self, berths: BerthExclusionLayer, anchorages: AnchorageLayer
    ) -> None:
        result = classify_point(33.715, -118.085, berths, anchorages)
        assert result.classification == "ANCHORED_DESIGNATED"
        assert result.primary_anchorage_zone == "B"
        assert result.special_anchorage_overlay is None and result.deep_draft_subzone is None
        assert result.all_matching_anchorages == ("B",)

    def test_q_x_d_wedge_tie_break(
        self, berths: BerthExclusionLayer, anchorages: AnchorageLayer
    ) -> None:
        result = classify_point(33.715, -118.0425, berths, anchorages)
        assert result.primary_anchorage_zone == "D"  # rank 3 beats Q rank 9
        assert result.all_matching_anchorages == ("D", "Q")

    def test_deep_draft_subzone(
        self, berths: BerthExclusionLayer, anchorages: AnchorageLayer
    ) -> None:
        result = classify_point(33.7075, -118.0925, berths, anchorages)
        assert result.primary_anchorage_zone == "B"
        assert result.deep_draft_subzone == "B-7"
        assert result.all_matching_anchorages == ("B", "B-7")

    def test_explosives_overlap_with_d(
        self, berths: BerthExclusionLayer, anchorages: AnchorageLayer
    ) -> None:
        result = classify_point(33.702, -118.048, berths, anchorages)
        assert result.primary_anchorage_zone == "D"
        assert result.special_anchorage_overlay == EXPLOSIVES_ANCHORAGE_ID
        assert result.all_matching_anchorages == ("D", EXPLOSIVES_ANCHORAGE_ID)

    def test_explosives_outer_fallback(
        self, berths: BerthExclusionLayer, anchorages: AnchorageLayer
    ) -> None:
        result = classify_point(33.695, -118.035, berths, anchorages)
        assert result.classification == "ANCHORED_DESIGNATED"
        assert result.primary_anchorage_zone == EXPLOSIVES_ANCHORAGE_ID
        assert result.special_anchorage_overlay == EXPLOSIVES_ANCHORAGE_ID
        assert result.all_matching_anchorages == (EXPLOSIVES_ANCHORAGE_ID,)

    def test_stationary_undesignated(
        self, berths: BerthExclusionLayer, anchorages: AnchorageLayer
    ) -> None:
        result = classify_point(33.65, -117.95, berths, anchorages)
        assert result.classification == "STATIONARY_UNDESIGNATED"
        assert result.primary_anchorage_zone is None
        assert result.special_anchorage_overlay is None and result.deep_draft_subzone is None
        assert result.all_matching_anchorages == () and result.overlapping_anchorage_zone is None
        assert result.berth_buffer_m == DEFAULT_BERTH_BUFFER_M

    def test_zone_lookup_and_lexicographic_tie(self) -> None:
        layer = AnchorageLayer.from_geojson(
            fc(
                [
                    zone_feature("Y", 5, "primary", box(0, 0, 1, 1)),
                    zone_feature("X", 5, "primary", box(0, 0, 1, 1)),
                ]
            )
        )
        assert layer.zone("X").primary_rank == 5
        with pytest.raises(KeyError):
            layer.zone("missing")
        ranked = AnchorageLayer.ranked_primary(layer.matching_zones(0.5, 0.5))
        assert ranked is not None and ranked.zone_id == "X"


class TestValidation:
    def test_invalid_inputs(self, berths: BerthExclusionLayer, anchorages: AnchorageLayer) -> None:
        with pytest.raises(ValueError):
            classify_point(33.7, -118.2, berths, anchorages, berth_buffer_m=-1.0)
        with pytest.raises(ValueError):
            classify_point(33.7, -118.2, berths, anchorages, berth_buffer_m=math.inf)
        with pytest.raises(ValueError):
            classify_point(math.nan, -118.2, berths, anchorages)
        with pytest.raises(ValueError):
            classify_point(33.7, 181.0, berths, anchorages)

    @pytest.mark.parametrize(
        "feature",
        [
            zone_feature("Z", 1, "bogus_role", box(0, 0, 1, 1)),
            zone_feature("Z", 2, "deep_draft_subzone", box(0, 0, 1, 1)),
            zone_feature("Z", None, "primary", box(0, 0, 1, 1)),
            zone_feature("Z", 0, "primary", box(0, 0, 1, 1)),
            {
                "type": "Feature",
                "properties": {"zone_id": "Z"},
                "geometry": polygon(box(0, 0, 1, 1)),
            },
            {"type": "Feature", "properties": None, "geometry": None},
        ],
    )
    def test_bad_anchorage_features(self, feature: dict[str, Any]) -> None:
        with pytest.raises(ValueError):
            AnchorageLayer.from_geojson(fc([feature]))

    def test_bool_rank_and_duplicates_rejected(self) -> None:
        bad = zone_feature("Z", 1, "primary", box(0, 0, 1, 1))
        bad["properties"]["primary_rank"] = True
        with pytest.raises(ValueError):
            AnchorageLayer.from_geojson(fc([bad]))
        dup = zone_feature("Z", 1, "primary", box(0, 0, 1, 1))
        with pytest.raises(ValueError):
            AnchorageLayer.from_geojson(fc([dup, dup]))
        with pytest.raises(ValueError):
            AnchorageZone(
                zone_id="Z",
                zone_name="z",
                cfr_section="c",
                zone_group="g",
                primary_rank=1,
                layer_role="nope",  # type: ignore[arg-type]
                geometry=polygonal_from_geojson(polygon(box(0, 0, 1, 1))),
            )

    def test_bad_berth_features(self) -> None:
        with pytest.raises(ValueError):
            BerthFeature.from_feature(
                berth_feature("mp", {"type": "MultiPoint", "coordinates": [[0, 0]]})
            )
        with pytest.raises(ValueError):
            BerthFeature.from_feature(berth_feature("x", {"type": "Point"}))
        with pytest.raises(ValueError):
            BerthFeature.from_feature({"type": "Feature", "properties": {}, "geometry": {}})
        with pytest.raises(ValueError):
            BerthFeature.from_feature({"type": "Feature"})
        point = berth_feature("p", {"type": "Point", "coordinates": [0.0, 0.0]})
        with pytest.raises(ValueError):
            BerthExclusionLayer.from_geojson(fc([point, point]))
        with pytest.raises(ValueError):
            BerthExclusionLayer.from_geojson(
                fc([berth_feature("e", {"type": "MultiLineString", "coordinates": []})])
            )

    def test_bad_collections(self) -> None:
        with pytest.raises(ValueError):
            AnchorageLayer.from_geojson({"type": "Feature"})
        with pytest.raises(ValueError):
            AnchorageLayer.from_geojson({"type": "FeatureCollection"})
        with pytest.raises(ValueError):
            BerthExclusionLayer.from_geojson(
                {"type": "FeatureCollection", "features": [], "metadata": []}
            )

    def test_load_from_disk(self, tmp_path: Any) -> None:
        import json

        path = tmp_path / "anch.geojson"
        path.write_text(json.dumps(ANCHORAGES), encoding="utf-8")
        assert len(AnchorageLayer.load(path).zones) == 6
        bpath = tmp_path / "berth.geojson"
        bpath.write_text(json.dumps(BERTHS), encoding="utf-8")
        assert len(BerthExclusionLayer.load(bpath)) == 5
        bad = tmp_path / "bad.json"
        bad.write_text("[]", encoding="utf-8")
        with pytest.raises(ValueError):
            AnchorageLayer.load(bad)


class TestMetadataValidator:
    def test_missing_fields_reported(self) -> None:
        missing = missing_metadata_fields({})
        assert set(REQUIRED_METADATA_FIELDS) <= set(missing)
        missing_extra = missing_metadata_fields({"sources": "nope"}, extra_fields=("x",))
        assert "sources" in missing_extra and "x" in missing_extra

    def test_per_source_fields(self) -> None:
        metadata: dict[str, Any] = dict.fromkeys(REQUIRED_METADATA_FIELDS, "v")
        metadata["sources"] = [{"source_name": "s"}, "not-a-mapping"]
        missing = missing_metadata_fields(metadata)
        assert "sources[0].raw_sha256" in missing
        assert "sources[1]" in missing
        assert "sources[0].source_name" not in missing
