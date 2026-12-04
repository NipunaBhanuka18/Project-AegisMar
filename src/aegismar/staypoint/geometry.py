"""Pure Python/NumPy geometry engine for stay-point classification (ADR-012 Decision 2.1).

This module has no ``shapely`` or ``pyproj`` dependency. It provides:

* **Point-in-polygon** for GeoJSON ``Polygon`` and ``MultiPolygon`` geometries using exact
  even-odd ray casting in longitude/latitude coordinate space, honouring interior rings
  (holes), with a per-ring ``(min_lon, min_lat, max_lon, max_lat)`` bounding-box precheck.
  Sets are **closed**: a point on an edge or vertex of any ring (outer ring or hole
  boundary) counts as inside the polygon.
* **Spherical distances** on a sphere of radius
  :data:`aegismar.spatial.haversine.EARTH_RADIUS_METERS`: point-to-point (the project's
  haversine), point-to-segment (great-circle cross-track / along-track distance with an
  endpoint fallback), and the minimum distance to ``LineString`` / ``MultiLineString``.

Spherical-Earth error bound
---------------------------
All distances use a spherical Earth model. Against the WGS84 ellipsoid the relative error
is at most about **0.5%** (:data:`SPHERICAL_MODEL_MAX_RELATIVE_ERROR`), i.e. **<= ~0.4 m at a
75 m threshold**. This is far below the positional accuracy of every pinned reference source
(metres to tens of metres) and is documented in ADR-012 Decision 2.1.

Containment semantics
---------------------
GeoJSON ring edges are evaluated as straight lines in longitude/latitude space (the
conventional GeoJSON interpretation). Vertex hits, horizontal edges and vertical edges are
detected exactly in IEEE-754 arithmetic. Points lying on a *diagonal* edge are detected when
the floating-point cross product is exactly zero; otherwise such a point (a set of measure
zero) falls to the even-odd rule. At harbour scale, the difference between a straight
lon/lat edge and a great-circle edge is well under a metre for multi-kilometre edges.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

import numpy as np
from numpy.typing import NDArray

from aegismar.spatial.haversine import EARTH_RADIUS_METERS, haversine_distance_meters

FloatArray = NDArray[np.float64]
BoolArray = NDArray[np.bool_]
IntArray = NDArray[np.intp]
BBox = tuple[float, float, float, float]

#: Maximum relative error of the spherical model versus WGS84 (about 0.5%; <= ~0.4 m at 75 m).
SPHERICAL_MODEL_MAX_RELATIVE_ERROR: Final[float] = 0.005

#: Ring location codes returned by :meth:`PreparedRing.locate`.
LOCATION_OUTSIDE: Final[int] = -1
LOCATION_BOUNDARY: Final[int] = 0
LOCATION_INSIDE: Final[int] = 1

# |a x b| below this (radians, ~6 micrometres on Earth) marks a zero-length segment.
_DEGENERATE_SEGMENT_SIN: Final[float] = 1e-12


def validate_lat_lon(lat: float, lon: float) -> None:
    """Raise ``ValueError`` unless ``(lat, lon)`` are finite WGS84 decimal degrees."""
    if not (math.isfinite(lat) and math.isfinite(lon)):
        raise ValueError(f"Coordinates must be finite, got lat={lat!r}, lon={lon!r}")
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
        raise ValueError(f"Coordinates out of WGS84 range: lat={lat!r}, lon={lon!r}")


def coordinate_array(coordinates: Sequence[Sequence[float]], *, what: str) -> FloatArray:
    """Convert a GeoJSON position sequence ``[[lon, lat], ...]`` into an ``(N, 2)`` array."""
    try:
        array = np.asarray(
            [[float(pos[0]), float(pos[1])] for pos in coordinates], dtype=np.float64
        )
    except (TypeError, IndexError, ValueError) as exc:
        raise ValueError(f"Invalid GeoJSON positions for {what}") from exc
    if array.ndim != 2 or array.shape[0] == 0:
        raise ValueError(f"{what} must contain at least one position")
    if not np.all(np.isfinite(array)):
        raise ValueError(f"{what} contains non-finite coordinates")
    return array


# ---------------------------------------------------------------------------
# Point-in-polygon (even-odd ray casting, closed sets)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PreparedRing:
    """A closed linear ring prepared for repeated even-odd containment queries.

    ``lons`` and ``lats`` are closed (first position == last position). ``bbox`` is
    ``(min_lon, min_lat, max_lon, max_lat)`` and is used as a rejection precheck.
    """

    lons: FloatArray
    lats: FloatArray
    bbox: BBox

    @classmethod
    def from_coordinates(cls, coordinates: Sequence[Sequence[float]]) -> PreparedRing:
        """Build a ring from GeoJSON positions, closing it if the last position is missing."""
        array = coordinate_array(coordinates, what="ring")
        if not np.array_equal(array[0], array[-1]):
            array = np.vstack([array, array[:1]])
        if array.shape[0] < 4:
            raise ValueError("A linear ring needs at least 3 distinct positions (4 when closed)")
        lons = np.ascontiguousarray(array[:, 0])
        lats = np.ascontiguousarray(array[:, 1])
        bbox = (float(lons.min()), float(lats.min()), float(lons.max()), float(lats.max()))
        return cls(lons=lons, lats=lats, bbox=bbox)

    def bbox_contains(self, lat: float, lon: float) -> bool:
        """Return ``True`` when the point lies in the closed ring bounding box."""
        min_lon, min_lat, max_lon, max_lat = self.bbox
        return min_lon <= lon <= max_lon and min_lat <= lat <= max_lat

    def locate(self, lat: float, lon: float) -> int:
        """Locate a point relative to this ring.

        Returns :data:`LOCATION_INSIDE`, :data:`LOCATION_BOUNDARY` (on an edge or vertex) or
        :data:`LOCATION_OUTSIDE`. Vectorized over the ring's edges.
        """
        if not self.bbox_contains(lat, lon):
            return LOCATION_OUTSIDE
        x1 = self.lons[:-1]
        x2 = self.lons[1:]
        y1 = self.lats[:-1]
        y2 = self.lats[1:]

        cross = (x2 - x1) * (lat - y1) - (y2 - y1) * (lon - x1)
        on_edge = (
            (cross == 0.0)
            & (np.minimum(x1, x2) <= lon)
            & (lon <= np.maximum(x1, x2))
            & (np.minimum(y1, y2) <= lat)
            & (lat <= np.maximum(y1, y2))
        )
        if bool(on_edge.any()):
            return LOCATION_BOUNDARY

        straddles = (y1 > lat) != (y2 > lat)
        safe_dy = np.where(straddles, y2 - y1, 1.0)
        x_intersect = x1 + (lat - y1) * (x2 - x1) / safe_dy
        crossings = int(np.count_nonzero(straddles & (lon < x_intersect)))
        return LOCATION_INSIDE if crossings % 2 == 1 else LOCATION_OUTSIDE

    def locate_many(self, lats: FloatArray, lons: FloatArray) -> NDArray[np.int8]:
        """Batch version of :meth:`locate`, vectorized over points (loops over edges)."""
        lat_arr = np.asarray(lats, dtype=np.float64)
        lon_arr = np.asarray(lons, dtype=np.float64)
        min_lon, min_lat, max_lon, max_lat = self.bbox
        in_bbox = (lon_arr >= min_lon) & (lon_arr <= max_lon) & (lat_arr >= min_lat)
        in_bbox &= lat_arr <= max_lat

        boundary = np.zeros(lat_arr.shape, dtype=np.bool_)
        parity = np.zeros(lat_arr.shape, dtype=np.bool_)
        for i in range(self.lons.shape[0] - 1):
            x1 = float(self.lons[i])
            x2 = float(self.lons[i + 1])
            y1 = float(self.lats[i])
            y2 = float(self.lats[i + 1])
            cross = (x2 - x1) * (lat_arr - y1) - (y2 - y1) * (lon_arr - x1)
            boundary |= (
                (cross == 0.0)
                & (min(x1, x2) <= lon_arr)
                & (lon_arr <= max(x1, x2))
                & (min(y1, y2) <= lat_arr)
                & (lat_arr <= max(y1, y2))
            )
            if y1 == y2:
                continue  # a horizontal edge never straddles the ray
            straddles = (y1 > lat_arr) != (y2 > lat_arr)
            x_intersect = x1 + (lat_arr - y1) * (x2 - x1) / (y2 - y1)
            parity ^= straddles & (lon_arr < x_intersect)

        result = np.where(parity, LOCATION_INSIDE, LOCATION_OUTSIDE).astype(np.int8)
        result[boundary] = LOCATION_BOUNDARY
        result[~in_bbox] = LOCATION_OUTSIDE
        return result


@dataclass(frozen=True)
class PreparedPolygon:
    """One GeoJSON polygon: an outer ring plus zero or more interior rings (holes)."""

    exterior: PreparedRing
    holes: tuple[PreparedRing, ...]

    @classmethod
    def from_coordinates(cls, rings: Sequence[Sequence[Sequence[float]]]) -> PreparedPolygon:
        """Build from GeoJSON ``Polygon`` coordinates (``[exterior, hole, hole, ...]``)."""
        if len(rings) == 0:
            raise ValueError("A polygon needs an exterior ring")
        exterior = PreparedRing.from_coordinates(rings[0])
        holes = tuple(PreparedRing.from_coordinates(ring) for ring in rings[1:])
        return cls(exterior=exterior, holes=holes)

    @property
    def rings(self) -> tuple[PreparedRing, ...]:
        """All rings, exterior first."""
        return (self.exterior, *self.holes)

    def contains(self, lat: float, lon: float) -> bool:
        """Closed-set containment: boundary points (including hole boundaries) are inside."""
        location = self.exterior.locate(lat, lon)
        if location == LOCATION_OUTSIDE:
            return False
        if location == LOCATION_BOUNDARY:
            return True
        for hole in self.holes:
            hole_location = hole.locate(lat, lon)
            if hole_location == LOCATION_BOUNDARY:
                return True
            if hole_location == LOCATION_INSIDE:
                return False
        return True

    def contains_many(self, lats: FloatArray, lons: FloatArray) -> BoolArray:
        """Batch closed-set containment, vectorized over points."""
        exterior = self.exterior.locate_many(lats, lons)
        inside = exterior != LOCATION_OUTSIDE
        on_boundary = exterior == LOCATION_BOUNDARY
        for hole in self.holes:
            hole_location = hole.locate_many(lats, lons)
            on_boundary |= hole_location == LOCATION_BOUNDARY
            inside &= hole_location != LOCATION_INSIDE
        return np.asarray((inside | on_boundary) & (exterior != LOCATION_OUTSIDE), dtype=np.bool_)


@dataclass(frozen=True)
class PolygonalGeometry:
    """A prepared GeoJSON ``Polygon`` or ``MultiPolygon`` (a union of polygons)."""

    polygons: tuple[PreparedPolygon, ...]
    bbox: BBox

    @classmethod
    def from_polygons(cls, polygons: Sequence[PreparedPolygon]) -> PolygonalGeometry:
        if len(polygons) == 0:
            raise ValueError("A polygonal geometry needs at least one polygon")
        boxes = [p.exterior.bbox for p in polygons]
        bbox = (
            min(b[0] for b in boxes),
            min(b[1] for b in boxes),
            max(b[2] for b in boxes),
            max(b[3] for b in boxes),
        )
        return cls(polygons=tuple(polygons), bbox=bbox)

    def contains(self, lat: float, lon: float) -> bool:
        """Closed-set containment of ``(lat, lon)`` in any member polygon."""
        min_lon, min_lat, max_lon, max_lat = self.bbox
        if not (min_lon <= lon <= max_lon and min_lat <= lat <= max_lat):
            return False
        return any(polygon.contains(lat, lon) for polygon in self.polygons)

    def contains_many(self, lats: FloatArray, lons: FloatArray) -> BoolArray:
        """Batch closed-set containment, vectorized over points."""
        lat_arr = np.asarray(lats, dtype=np.float64)
        lon_arr = np.asarray(lons, dtype=np.float64)
        result = np.zeros(lat_arr.shape, dtype=np.bool_)
        for polygon in self.polygons:
            result |= polygon.contains_many(lat_arr, lon_arr)
        return result

    def boundary_lines(self) -> tuple[FloatArray, ...]:
        """Every ring as an ``(N, 2)`` ``[lon, lat]`` polyline (for distance-to-boundary)."""
        return tuple(
            np.column_stack([ring.lons, ring.lats])
            for polygon in self.polygons
            for ring in polygon.rings
        )


def polygonal_from_geojson(geometry: Mapping[str, Any]) -> PolygonalGeometry:
    """Prepare a GeoJSON ``Polygon`` or ``MultiPolygon`` geometry object."""
    geom_type = geometry.get("type")
    coordinates = geometry.get("coordinates")
    if not isinstance(coordinates, list):
        raise ValueError("GeoJSON geometry is missing 'coordinates'")
    if geom_type == "Polygon":
        return PolygonalGeometry.from_polygons([PreparedPolygon.from_coordinates(coordinates)])
    if geom_type == "MultiPolygon":
        return PolygonalGeometry.from_polygons(
            [PreparedPolygon.from_coordinates(part) for part in coordinates]
        )
    raise ValueError(f"Expected Polygon or MultiPolygon, got {geom_type!r}")


def point_in_polygon(lat: float, lon: float, geometry: Mapping[str, Any]) -> bool:
    """Convenience closed-set containment test against a raw GeoJSON polygonal geometry."""
    validate_lat_lon(lat, lon)
    return polygonal_from_geojson(geometry).contains(lat, lon)


# ---------------------------------------------------------------------------
# Spherical distances
# ---------------------------------------------------------------------------


def _unit_vectors(lats_deg: FloatArray, lons_deg: FloatArray) -> FloatArray:
    lat = np.radians(np.asarray(lats_deg, dtype=np.float64))
    lon = np.radians(np.asarray(lons_deg, dtype=np.float64))
    cos_lat = np.cos(lat)
    return np.stack([cos_lat * np.cos(lon), cos_lat * np.sin(lon), np.sin(lat)], axis=-1)


def haversine_distances_m(lat: float, lon: float, lats: FloatArray, lons: FloatArray) -> FloatArray:
    """Vectorized haversine distance (metres) from one point to many points.

    Uses the same formula and :data:`EARTH_RADIUS_METERS` as
    :func:`aegismar.spatial.haversine.haversine_distance_meters`. Spherical-model error versus
    WGS84 is <= ~0.5% (<= ~0.4 m at 75 m).
    """
    phi1 = math.radians(lat)
    phi2 = np.radians(np.asarray(lats, dtype=np.float64))
    sin_half_dphi = np.sin((phi2 - phi1) / 2.0)
    sin_half_dlambda = np.sin(np.radians(np.asarray(lons, dtype=np.float64) - lon) / 2.0)
    a = sin_half_dphi * sin_half_dphi + math.cos(phi1) * np.cos(phi2) * (
        sin_half_dlambda * sin_half_dlambda
    )
    a = np.clip(a, 0.0, 1.0)
    distances: FloatArray = EARTH_RADIUS_METERS * 2.0 * np.arctan2(np.sqrt(a), np.sqrt(1.0 - a))
    return distances


def point_to_point_distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Spherical great-circle distance in metres (the project's haversine).

    Spherical-model error versus WGS84 is <= ~0.5% (<= ~0.4 m at 75 m).
    """
    return haversine_distance_meters(lat1, lon1, lat2, lon2)


@dataclass(frozen=True)
class PreparedSegments:
    """A stack of great-circle segments prepared for vectorized point-to-segment distance.

    ``owners[i]`` is the index of the line/feature that segment ``i`` belongs to.
    """

    lat1: FloatArray
    lon1: FloatArray
    lat2: FloatArray
    lon2: FloatArray
    start: FloatArray
    end: FloatArray
    normal: FloatArray
    degenerate: BoolArray
    owners: IntArray

    @property
    def size(self) -> int:
        return int(self.lat1.shape[0])

    @classmethod
    def from_lines(
        cls,
        lines: Sequence[FloatArray | Sequence[Sequence[float]]],
        owners: Sequence[int] | None = None,
    ) -> PreparedSegments:
        """Build from ``[lon, lat]`` polylines. A single-position line becomes one zero-length
        (degenerate) segment so its distance is still defined."""
        if owners is not None and len(owners) != len(lines):
            raise ValueError("owners must align with lines")
        lat1: list[FloatArray] = []
        lon1: list[FloatArray] = []
        lat2: list[FloatArray] = []
        lon2: list[FloatArray] = []
        owner_ids: list[IntArray] = []
        for index, line in enumerate(lines):
            array = (
                np.asarray(line, dtype=np.float64)
                if isinstance(line, np.ndarray)
                else coordinate_array(line, what="line")
            )
            if array.ndim != 2 or array.shape[0] == 0 or array.shape[1] < 2:
                raise ValueError("Each line must be a non-empty sequence of [lon, lat] positions")
            if array.shape[0] == 1:
                array = np.vstack([array, array])
            lon1.append(array[:-1, 0])
            lat1.append(array[:-1, 1])
            lon2.append(array[1:, 0])
            lat2.append(array[1:, 1])
            owner = index if owners is None else owners[index]
            owner_ids.append(np.full(array.shape[0] - 1, owner, dtype=np.intp))

        if not lat1:
            empty = np.zeros(0, dtype=np.float64)
            empty3 = np.zeros((0, 3), dtype=np.float64)
            return cls(
                lat1=empty,
                lon1=empty,
                lat2=empty,
                lon2=empty,
                start=empty3,
                end=empty3,
                normal=empty3,
                degenerate=np.zeros(0, dtype=np.bool_),
                owners=np.zeros(0, dtype=np.intp),
            )

        a_lat = np.concatenate(lat1)
        a_lon = np.concatenate(lon1)
        b_lat = np.concatenate(lat2)
        b_lon = np.concatenate(lon2)
        start = _unit_vectors(a_lat, a_lon)
        end = _unit_vectors(b_lat, b_lon)
        # (a + b) x (b - a) == 2 (a x b), but b - a is computed (near-)exactly for nearby unit
        # vectors, so the normal direction keeps full relative precision even for very short
        # segments. A plain a x b loses ~eps / |a x b| of direction (micrometres at 800 m,
        # decimetres at 1 cm), which would bias the cross-track distance.
        raw_normal = np.cross(start + end, end - start)
        norm = np.linalg.norm(raw_normal, axis=1)
        degenerate = norm < 2.0 * _DEGENERATE_SEGMENT_SIN
        safe_norm = np.where(degenerate, 1.0, norm)
        normal = np.where(degenerate[:, None], 0.0, raw_normal / safe_norm[:, None])
        return cls(
            lat1=a_lat,
            lon1=a_lon,
            lat2=b_lat,
            lon2=b_lon,
            start=start,
            end=end,
            normal=normal,
            degenerate=np.asarray(degenerate, dtype=np.bool_),
            owners=np.concatenate(owner_ids),
        )

    def distances_m(self, lat: float, lon: float) -> FloatArray:
        """Spherical distance (metres) from ``(lat, lon)`` to every segment.

        For each great-circle segment A->B the point P is projected onto the segment's great
        circle. When the projection falls within the minor arc A->B (along-track test) the
        cross-track distance ``R * atan2(|P.n|, |P - (P.n)n|)`` is used; otherwise the distance
        falls back to the nearer endpoint (haversine). Zero-length segments use the endpoint
        distance. Spherical-model error versus WGS84 is <= ~0.5% (<= ~0.4 m at 75 m).
        """
        if self.size == 0:
            return np.zeros(0, dtype=np.float64)
        point = _unit_vectors(np.array([lat]), np.array([lon]))[0]
        endpoint = np.minimum(
            haversine_distances_m(lat, lon, self.lat1, self.lon1),
            haversine_distances_m(lat, lon, self.lat2, self.lon2),
        )
        sin_cross = self.normal @ point
        projection = point[None, :] - sin_cross[:, None] * self.normal
        projection_norm = np.linalg.norm(projection, axis=1)
        after_start = np.einsum("ij,ij->i", np.cross(self.start, projection), self.normal) >= 0.0
        before_end = np.einsum("ij,ij->i", np.cross(projection, self.end), self.normal) >= 0.0
        within = (~self.degenerate) & (projection_norm > 0.0) & after_start & before_end
        cross_track = EARTH_RADIUS_METERS * np.arctan2(np.abs(sin_cross), projection_norm)
        result: FloatArray = np.where(within, np.minimum(cross_track, endpoint), endpoint)
        return result

    def min_distance_m(self, lat: float, lon: float) -> tuple[float, int] | None:
        """Return ``(minimum distance, owner index)`` or ``None`` when there are no segments."""
        if self.size == 0:
            return None
        distances = self.distances_m(lat, lon)
        index = int(np.argmin(distances))
        return float(distances[index]), int(self.owners[index])


def point_to_segment_distance_m(
    lat: float,
    lon: float,
    lat1: float,
    lon1: float,
    lat2: float,
    lon2: float,
) -> float:
    """Spherical distance (metres) from a point to the great-circle segment (lat1,lon1)-(lat2,lon2).

    Uses cross-track distance when the along-track projection falls inside the segment and the
    nearer endpoint (haversine) otherwise; a zero-length segment reduces to point-to-point
    distance. Spherical-model error versus WGS84 is <= ~0.5% (<= ~0.4 m at 75 m).
    """
    validate_lat_lon(lat, lon)
    validate_lat_lon(lat1, lon1)
    validate_lat_lon(lat2, lon2)
    segments = PreparedSegments.from_lines([[[lon1, lat1], [lon2, lat2]]])
    return float(segments.distances_m(lat, lon)[0])


def point_to_linestring_distance_m(
    lat: float, lon: float, coordinates: Sequence[Sequence[float]]
) -> float:
    """Minimum spherical distance (metres) from a point to a GeoJSON ``LineString``.

    ``coordinates`` are GeoJSON ``[lon, lat]`` positions. Spherical-model error versus WGS84
    is <= ~0.5% (<= ~0.4 m at 75 m).
    """
    validate_lat_lon(lat, lon)
    found = PreparedSegments.from_lines([coordinates]).min_distance_m(lat, lon)
    if found is None:  # pragma: no cover - from_lines rejects empty lines
        raise ValueError("LineString has no segments")
    return found[0]


def point_to_multilinestring_distance_m(
    lat: float, lon: float, lines: Sequence[Sequence[Sequence[float]]]
) -> float:
    """Minimum spherical distance (metres) from a point to a GeoJSON ``MultiLineString``.

    Spherical-model error versus WGS84 is <= ~0.5% (<= ~0.4 m at 75 m).
    """
    validate_lat_lon(lat, lon)
    if len(lines) == 0:
        raise ValueError("MultiLineString must contain at least one line")
    found = PreparedSegments.from_lines(list(lines)).min_distance_m(lat, lon)
    if found is None:  # pragma: no cover - from_lines rejects empty lines
        raise ValueError("MultiLineString has no segments")
    return found[0]


__all__ = [
    "LOCATION_BOUNDARY",
    "LOCATION_INSIDE",
    "LOCATION_OUTSIDE",
    "SPHERICAL_MODEL_MAX_RELATIVE_ERROR",
    "PolygonalGeometry",
    "PreparedPolygon",
    "PreparedRing",
    "PreparedSegments",
    "haversine_distances_m",
    "point_in_polygon",
    "point_to_linestring_distance_m",
    "point_to_multilinestring_distance_m",
    "point_to_point_distance_m",
    "point_to_segment_distance_m",
    "coordinate_array",
    "polygonal_from_geojson",
    "validate_lat_lon",
]
