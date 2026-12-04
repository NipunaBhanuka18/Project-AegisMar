"""Berth-exclusion and layered anchorage classification (ADR-012 Decisions 1.2, 2.2, 2.3, 3.5).

Classification of a single centroid ``(lat, lon)``:

1. **Berth exclusion (FR-ANC-02, Decision 2.2).** The centroid is ``BERTHED`` when it lies
   inside a berth polygon (distance ``0.0``) or within ``berth_buffer_m`` (inclusive, default
   ``75.0`` m, a configurable engineering margin) of any berth ``LineString``,
   ``MultiLineString`` or ``Point``. ``BERTHED`` wins over any anchorage (Decision 2.3, BRS §6
   Rule 3); the ranked anchorage the centroid also lies in is recorded in
   ``overlapping_anchorage_zone``.
2. **Layered anchorages (Decision 1.2).** For non-berthed centroids:

   * ``primary_anchorage_zone``: the matching ``primary`` zone with the lowest
     ``primary_rank`` (ties broken by lexicographic ``zone_id``). Only when no primary zone
     matches, the matching ``explosives_overlay_fallback`` zone (``EXPLOSIVES_ANCHORAGE``,
     rank 16) becomes the primary zone.
   * ``special_anchorage_overlay``: ``EXPLOSIVES_ANCHORAGE`` whenever the centroid lies in the
     § 110.214(b)(11) circle, else ``None``. The geometry is the *designated* area only; no
     claim is made that the anchorage was activated on any date.
   * ``deep_draft_subzone``: ``B-7``, ``B-9``, ``B-11``, ``D-5``, ``D-6`` or ``D-7``, recorded
     only as a flag and never counted as a separate anchorage.
   * ``all_matching_anchorages``: sorted ``zone_id`` audit list of every matching feature.

3. ``ANCHORED_DESIGNATED`` when ``primary_anchorage_zone`` is non-null, otherwise
   ``STATIONARY_UNDESIGNATED`` (Decision 3.5).

Distances are spherical (``EARTH_RADIUS_METERS``); the error versus WGS84 is <= ~0.5%
(<= ~0.4 m at a 75 m buffer). See :mod:`aegismar.staypoint.geometry`.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final, Literal

import numpy as np

from aegismar.staypoint.geometry import (
    FloatArray,
    PolygonalGeometry,
    PreparedSegments,
    coordinate_array,
    haversine_distances_m,
    polygonal_from_geojson,
    validate_lat_lon,
)

Classification = Literal["BERTHED", "ANCHORED_DESIGNATED", "STATIONARY_UNDESIGNATED"]
LayerRole = Literal["primary", "deep_draft_subzone", "explosives_overlay_fallback"]

CLASS_BERTHED: Final[Classification] = "BERTHED"
CLASS_ANCHORED_DESIGNATED: Final[Classification] = "ANCHORED_DESIGNATED"
CLASS_STATIONARY_UNDESIGNATED: Final[Classification] = "STATIONARY_UNDESIGNATED"

ROLE_PRIMARY: Final[LayerRole] = "primary"
ROLE_DEEP_DRAFT_SUBZONE: Final[LayerRole] = "deep_draft_subzone"
ROLE_EXPLOSIVES_OVERLAY_FALLBACK: Final[LayerRole] = "explosives_overlay_fallback"
LAYER_ROLES: Final[tuple[LayerRole, ...]] = (
    ROLE_PRIMARY,
    ROLE_DEEP_DRAFT_SUBZONE,
    ROLE_EXPLOSIVES_OVERLAY_FALLBACK,
)

#: Default berth exclusion margin (ADR-012 Decision 2.2): engineering margin, not a derived value.
DEFAULT_BERTH_BUFFER_M: Final[float] = 75.0
#: Sensitivity values reported alongside the default; never used to select it (Decision 1.4).
BERTH_BUFFER_SENSITIVITY_M: Final[tuple[float, ...]] = (25.0, 50.0, 75.0)

EXPLOSIVES_ANCHORAGE_ID: Final[str] = "EXPLOSIVES_ANCHORAGE"
_UNRANKED: Final[int] = 2**31
DEEP_DRAFT_SUBZONE_IDS: Final[tuple[str, ...]] = ("B-7", "B-9", "B-11", "D-5", "D-6", "D-7")

#: Top-level ``metadata`` fields every derived reference artifact must carry (Decision 1.5).
REQUIRED_METADATA_FIELDS: Final[tuple[str, ...]] = (
    "artifact",
    "schema_version",
    "adr",
    "sources",
    "regulatory_or_effective_date",
    "construction_rule",
    "confidence_level",
    "known_limitations",
    "coordinate_precision",
    "non_circular_validation_rule",
)
#: Fields each entry of ``metadata["sources"]`` must carry (Decision 1.5).
REQUIRED_SOURCE_FIELDS: Final[tuple[str, ...]] = (
    "source_name",
    "source_url_or_citation",
    "retrieval_timestamp_utc",
    "original_crs_datum",
    "raw_file",
    "raw_sha256",
    "access_and_use_terms",
    "stated_positional_accuracy",
)
#: Additional anchorage-artifact metadata (Decision 1.1/1.2).
REQUIRED_ANCHORAGE_METADATA_FIELDS: Final[tuple[str, ...]] = (
    "verification_oracle",
    "regulatory_caveat",
    "explosives_activation_caveat",
    "primary_rank_table",
)
#: Per-feature provenance properties (Decision 1.5).
REQUIRED_FEATURE_PROVENANCE_FIELDS: Final[tuple[str, ...]] = (
    "source_layer",
    "source_feature_id",
    "source_sha256",
)


def missing_metadata_fields(
    metadata: Mapping[str, Any], extra_fields: Sequence[str] = ()
) -> tuple[str, ...]:
    """Return the Decision 1.5 metadata fields that are missing or empty (``()`` when complete).

    Per-source gaps are reported as ``"sources[i].field"``.
    """
    missing: list[str] = []
    for name in (*REQUIRED_METADATA_FIELDS, *extra_fields):
        value = metadata.get(name)
        if value is None or value == "" or value == [] or value == {}:
            missing.append(name)
    sources = metadata.get("sources")
    if isinstance(sources, list):
        for index, source in enumerate(sources):
            if not isinstance(source, Mapping):
                missing.append(f"sources[{index}]")
                continue
            for name in REQUIRED_SOURCE_FIELDS:
                value = source.get(name)
                if value is None or value == "" or value == []:
                    missing.append(f"sources[{index}].{name}")
    elif "sources" not in missing:
        missing.append("sources")
    return tuple(missing)


def _feature_collection(
    document: Mapping[str, Any],
) -> tuple[list[Mapping[str, Any]], dict[str, Any]]:
    if document.get("type") != "FeatureCollection":
        raise ValueError("Reference geometry must be a GeoJSON FeatureCollection")
    features = document.get("features")
    if not isinstance(features, list):
        raise ValueError("FeatureCollection is missing a 'features' list")
    metadata = document.get("metadata", {})
    if not isinstance(metadata, Mapping):
        raise ValueError("'metadata' must be a JSON object")
    return features, dict(metadata)


def _read_json(path: str | Path) -> tuple[Mapping[str, Any], str]:
    """Read a JSON object and return it with the SHA-256 of the exact file bytes."""
    raw = Path(path).read_bytes()
    document = json.loads(raw.decode("utf-8"))
    if not isinstance(document, Mapping):
        raise ValueError(f"{path} does not contain a JSON object")
    return document, hashlib.sha256(raw).hexdigest()


def _required_str(properties: Mapping[str, Any], key: str, *, context: str) -> str:
    value = properties.get(key)
    if not isinstance(value, str) or not value:
        raise ValueError(f"{context}: property {key!r} must be a non-empty string")
    return value


# ---------------------------------------------------------------------------
# Anchorages
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class AnchorageZone:
    """One anchorage feature with its ADR-012 layer role and rank."""

    zone_id: str
    zone_name: str
    cfr_section: str
    zone_group: str
    primary_rank: int | None
    layer_role: LayerRole
    geometry: PolygonalGeometry = field(repr=False)
    properties: Mapping[str, Any] = field(default_factory=dict, repr=False, compare=False)

    def __post_init__(self) -> None:
        if self.layer_role not in LAYER_ROLES:
            raise ValueError(f"{self.zone_id}: unknown layer_role {self.layer_role!r}")
        if self.layer_role == ROLE_DEEP_DRAFT_SUBZONE:
            if self.primary_rank is not None:
                raise ValueError(f"{self.zone_id}: deep-draft sub-zones must have no primary_rank")
        elif (
            not isinstance(self.primary_rank, int)
            or isinstance(self.primary_rank, bool)
            or self.primary_rank < 1
        ):
            raise ValueError(f"{self.zone_id}: {self.layer_role} zones need an integer rank >= 1")

    @property
    def sort_key(self) -> tuple[int, str]:
        """Tie-break key: lowest rank first, then lexicographic ``zone_id``."""
        rank = self.primary_rank if self.primary_rank is not None else _UNRANKED
        return (rank, self.zone_id)

    def contains(self, lat: float, lon: float) -> bool:
        return self.geometry.contains(lat, lon)

    @classmethod
    def from_feature(cls, feature: Mapping[str, Any]) -> AnchorageZone:
        properties = feature.get("properties")
        geometry = feature.get("geometry")
        if not isinstance(properties, Mapping) or not isinstance(geometry, Mapping):
            raise ValueError("Anchorage feature needs 'properties' and 'geometry' objects")
        zone_id = _required_str(properties, "zone_id", context="anchorage feature")
        context = f"anchorage {zone_id!r}"
        layer_role = _required_str(properties, "layer_role", context=context)
        if layer_role not in LAYER_ROLES:
            raise ValueError(f"{context}: unknown layer_role {layer_role!r}")
        rank = properties.get("primary_rank")
        if rank is not None and (not isinstance(rank, int) or isinstance(rank, bool)):
            raise ValueError(f"{context}: primary_rank must be an integer or null")
        return cls(
            zone_id=zone_id,
            zone_name=_required_str(properties, "zone_name", context=context),
            cfr_section=_required_str(properties, "cfr_section", context=context),
            zone_group=_required_str(properties, "zone_group", context=context),
            primary_rank=rank,
            layer_role=layer_role,  # validated above
            geometry=polygonal_from_geojson(geometry),
            properties=dict(properties),
        )


@dataclass(frozen=True)
class AnchorageLayer:
    """All anchorage zones plus the artifact's top-level ``metadata``."""

    zones: tuple[AnchorageZone, ...]
    metadata: Mapping[str, Any] = field(default_factory=dict, repr=False)
    #: SHA-256 of the GeoJSON file bytes when loaded via :meth:`load` (else ``None``).
    source_sha256: str | None = field(default=None, compare=False)

    def __post_init__(self) -> None:
        ids = [zone.zone_id for zone in self.zones]
        duplicates = sorted({zone_id for zone_id in ids if ids.count(zone_id) > 1})
        if duplicates:
            raise ValueError(f"Duplicate anchorage zone_id values: {duplicates}")

    @classmethod
    def from_geojson(
        cls, document: Mapping[str, Any], source_sha256: str | None = None
    ) -> AnchorageLayer:
        features, metadata = _feature_collection(document)
        return cls(
            zones=tuple(AnchorageZone.from_feature(feature) for feature in features),
            metadata=metadata,
            source_sha256=source_sha256,
        )

    @classmethod
    def load(cls, path: str | Path) -> AnchorageLayer:
        document, digest = _read_json(path)
        return cls.from_geojson(document, source_sha256=digest)

    def zone(self, zone_id: str) -> AnchorageZone:
        for zone in self.zones:
            if zone.zone_id == zone_id:
                return zone
        raise KeyError(zone_id)

    def matching_zones(self, lat: float, lon: float) -> tuple[AnchorageZone, ...]:
        """Every zone containing the point (closed sets), sorted by ``zone_id``."""
        matches = [zone for zone in self.zones if zone.contains(lat, lon)]
        return tuple(sorted(matches, key=lambda zone: zone.zone_id))

    @staticmethod
    def ranked_primary(matches: Sequence[AnchorageZone]) -> AnchorageZone | None:
        """Lowest-ranked ``primary`` zone; the explosives fallback only if no primary matches."""
        primaries = sorted(
            (zone for zone in matches if zone.layer_role == ROLE_PRIMARY),
            key=lambda zone: zone.sort_key,
        )
        if primaries:
            return primaries[0]
        fallbacks = sorted(
            (zone for zone in matches if zone.layer_role == ROLE_EXPLOSIVES_OVERLAY_FALLBACK),
            key=lambda zone: zone.sort_key,
        )
        return fallbacks[0] if fallbacks else None


# ---------------------------------------------------------------------------
# Berth infrastructure
# ---------------------------------------------------------------------------

BerthGeometryType = Literal["Polygon", "MultiPolygon", "LineString", "MultiLineString", "Point"]
_BERTH_GEOMETRY_TYPES: Final[tuple[str, ...]] = (
    "Polygon",
    "MultiPolygon",
    "LineString",
    "MultiLineString",
    "Point",
)


@dataclass(frozen=True)
class BerthFeature:
    """One berth-infrastructure feature (polygon, line(s) or point) with provenance."""

    feature_id: str
    geometry_type: BerthGeometryType
    geometry: Mapping[str, Any] = field(repr=False)
    properties: Mapping[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_feature(cls, feature: Mapping[str, Any]) -> BerthFeature:
        properties = feature.get("properties")
        geometry = feature.get("geometry")
        if not isinstance(properties, Mapping) or not isinstance(geometry, Mapping):
            raise ValueError("Berth feature needs 'properties' and 'geometry' objects")
        feature_id = _required_str(properties, "feature_id", context="berth feature")
        geometry_type = geometry.get("type")
        if geometry_type not in _BERTH_GEOMETRY_TYPES:
            raise ValueError(f"berth {feature_id!r}: unsupported geometry type {geometry_type!r}")
        if not isinstance(geometry.get("coordinates"), list):
            raise ValueError(f"berth {feature_id!r}: geometry is missing 'coordinates'")
        return cls(
            feature_id=feature_id,
            geometry_type=geometry_type,  # validated above
            geometry=dict(geometry),
            properties=dict(properties),
        )


@dataclass(frozen=True)
class BerthDistance:
    """Nearest berth-infrastructure result for one point."""

    distance_m: float
    feature_id: str


class BerthExclusionLayer:
    """Prepared berth infrastructure for FR-ANC-02 exclusion queries.

    Polygons use closed-set containment (distance ``0.0`` inside, else distance to the nearest
    ring edge); lines and points use spherical distance. All segments and points are stacked
    once so a query is a single vectorized pass.
    """

    def __init__(
        self,
        features: Sequence[BerthFeature],
        metadata: Mapping[str, Any] | None = None,
        source_sha256: str | None = None,
    ) -> None:
        ids = [feature.feature_id for feature in features]
        duplicates = sorted({feature_id for feature_id in ids if ids.count(feature_id) > 1})
        if duplicates:
            raise ValueError(f"Duplicate berth feature_id values: {duplicates}")
        self.features: tuple[BerthFeature, ...] = tuple(features)
        self.metadata: dict[str, Any] = dict(metadata or {})
        #: SHA-256 of the GeoJSON file bytes when loaded via :meth:`load` (else ``None``).
        self.source_sha256: str | None = source_sha256

        polygons: list[tuple[int, PolygonalGeometry]] = []
        lines: list[FloatArray] = []
        line_owners: list[int] = []
        point_coords: list[tuple[float, float]] = []
        point_owners: list[int] = []
        for index, feature in enumerate(self.features):
            coordinates = feature.geometry["coordinates"]
            if feature.geometry_type in ("Polygon", "MultiPolygon"):
                polygonal = polygonal_from_geojson(feature.geometry)
                polygons.append((index, polygonal))
                for ring in polygonal.boundary_lines():
                    lines.append(ring)
                    line_owners.append(index)
            elif feature.geometry_type == "LineString":
                lines.append(coordinate_array(coordinates, what=feature.feature_id))
                line_owners.append(index)
            elif feature.geometry_type == "MultiLineString":
                if len(coordinates) == 0:
                    raise ValueError(f"berth {feature.feature_id!r}: empty MultiLineString")
                for part in coordinates:
                    lines.append(coordinate_array(part, what=feature.feature_id))
                    line_owners.append(index)
            else:  # Point
                position = coordinate_array([coordinates], what=feature.feature_id)[0]
                point_coords.append((float(position[1]), float(position[0])))
                point_owners.append(index)

        self._polygons = tuple(polygons)
        self._segments = PreparedSegments.from_lines(lines, line_owners)
        self._point_lats = np.array([p[0] for p in point_coords], dtype=np.float64)
        self._point_lons = np.array([p[1] for p in point_coords], dtype=np.float64)
        self._point_owners = np.array(point_owners, dtype=np.intp)

    def __len__(self) -> int:
        return len(self.features)

    @classmethod
    def from_geojson(
        cls, document: Mapping[str, Any], source_sha256: str | None = None
    ) -> BerthExclusionLayer:
        features, metadata = _feature_collection(document)
        return cls(
            [BerthFeature.from_feature(feature) for feature in features], metadata, source_sha256
        )

    @classmethod
    def load(cls, path: str | Path) -> BerthExclusionLayer:
        document, digest = _read_json(path)
        return cls.from_geojson(document, source_sha256=digest)

    def nearest(self, lat: float, lon: float) -> BerthDistance | None:
        """Nearest berth feature to ``(lat, lon)``; ``None`` for an empty layer.

        Containment in a berth polygon gives distance ``0.0``. Ties resolve to the first
        feature in layer order. Spherical error versus WGS84 is <= ~0.5% (<= ~0.4 m at 75 m).
        """
        validate_lat_lon(lat, lon)
        for index, polygonal in self._polygons:
            if polygonal.contains(lat, lon):
                return BerthDistance(0.0, self.features[index].feature_id)

        best_distance = math.inf
        best_owner = -1
        found = self._segments.min_distance_m(lat, lon)
        if found is not None:
            best_distance, best_owner = found
        if self._point_lats.shape[0] > 0:
            distances = haversine_distances_m(lat, lon, self._point_lats, self._point_lons)
            index = int(np.argmin(distances))
            candidate = float(distances[index])
            owner = int(self._point_owners[index])
            if candidate < best_distance or (candidate == best_distance and owner < best_owner):
                best_distance, best_owner = candidate, owner
        if best_owner < 0:
            return None
        return BerthDistance(best_distance, self.features[best_owner].feature_id)


# ---------------------------------------------------------------------------
# Classification
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PointClassification:
    """Structured ADR-012 classification of one stay-point centroid."""

    classification: Classification
    is_berthed: bool
    min_berth_distance_m: float | None
    nearest_berth_id: str | None
    primary_anchorage_zone: str | None
    special_anchorage_overlay: str | None
    deep_draft_subzone: str | None
    all_matching_anchorages: tuple[str, ...]
    overlapping_anchorage_zone: str | None
    berth_buffer_m: float


def classify_point(
    lat: float,
    lon: float,
    berth_layer: BerthExclusionLayer,
    anchorage_layer: AnchorageLayer,
    berth_buffer_m: float = DEFAULT_BERTH_BUFFER_M,
) -> PointClassification:
    """Classify a centroid as ``BERTHED``, ``ANCHORED_DESIGNATED`` or ``STATIONARY_UNDESIGNATED``.

    ``BERTHED`` applies when the centroid is inside a berth polygon or within
    ``berth_buffer_m`` (inclusive) of any berth line or point, and takes precedence over any
    anchorage (ADR-012 Decision 2.3). For ``BERTHED`` points the four anchorage fields are
    ``None``/empty and ``overlapping_anchorage_zone`` records the ranked primary zone the
    centroid also lies in. Distances are spherical (<= ~0.5% vs WGS84, <= ~0.4 m at 75 m).
    """
    validate_lat_lon(lat, lon)
    if not math.isfinite(berth_buffer_m) or berth_buffer_m < 0.0:
        raise ValueError(f"berth_buffer_m must be finite and >= 0, got {berth_buffer_m!r}")

    nearest = berth_layer.nearest(lat, lon)
    min_distance = nearest.distance_m if nearest is not None else None
    nearest_id = nearest.feature_id if nearest is not None else None
    is_berthed = min_distance is not None and min_distance <= berth_buffer_m

    matches = anchorage_layer.matching_zones(lat, lon)
    primary = AnchorageLayer.ranked_primary(matches)

    if is_berthed:
        return PointClassification(
            classification=CLASS_BERTHED,
            is_berthed=True,
            min_berth_distance_m=min_distance,
            nearest_berth_id=nearest_id,
            primary_anchorage_zone=None,
            special_anchorage_overlay=None,
            deep_draft_subzone=None,
            all_matching_anchorages=(),
            overlapping_anchorage_zone=primary.zone_id if primary is not None else None,
            berth_buffer_m=berth_buffer_m,
        )

    overlay = next(
        (z.zone_id for z in matches if z.layer_role == ROLE_EXPLOSIVES_OVERLAY_FALLBACK), None
    )
    deep_draft = next((z.zone_id for z in matches if z.layer_role == ROLE_DEEP_DRAFT_SUBZONE), None)
    return PointClassification(
        classification=CLASS_ANCHORED_DESIGNATED
        if primary is not None
        else CLASS_STATIONARY_UNDESIGNATED,
        is_berthed=False,
        min_berth_distance_m=min_distance,
        nearest_berth_id=nearest_id,
        primary_anchorage_zone=primary.zone_id if primary is not None else None,
        special_anchorage_overlay=overlay,
        deep_draft_subzone=deep_draft,
        all_matching_anchorages=tuple(zone.zone_id for zone in matches),
        overlapping_anchorage_zone=None,
        berth_buffer_m=berth_buffer_m,
    )


__all__ = [
    "BERTH_BUFFER_SENSITIVITY_M",
    "CLASS_ANCHORED_DESIGNATED",
    "CLASS_BERTHED",
    "CLASS_STATIONARY_UNDESIGNATED",
    "DEEP_DRAFT_SUBZONE_IDS",
    "DEFAULT_BERTH_BUFFER_M",
    "EXPLOSIVES_ANCHORAGE_ID",
    "LAYER_ROLES",
    "REQUIRED_ANCHORAGE_METADATA_FIELDS",
    "REQUIRED_FEATURE_PROVENANCE_FIELDS",
    "REQUIRED_METADATA_FIELDS",
    "REQUIRED_SOURCE_FIELDS",
    "AnchorageLayer",
    "AnchorageZone",
    "BerthDistance",
    "BerthExclusionLayer",
    "BerthFeature",
    "Classification",
    "LayerRole",
    "PointClassification",
    "classify_point",
    "missing_metadata_fields",
]
