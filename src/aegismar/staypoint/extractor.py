"""Per-vessel stay-point extraction and classification (ADR-012 Decision 3, Milestone W4-01).

Stay-points are extracted **independently per vessel** from canonical cleaned AIS after
:class:`~aegismar.clustering.config.QualityFilterPolicy` filtering. Extraction runs in
parallel to ST-DBSCAN and never consumes clustering labels (Decision 3.1).

Algorithm (deterministic, O(N) per vessel)
------------------------------------------
Pings of one MMSI are processed in canonical order ``(timestamp_utc, source_row)``; a
timestamp that goes backwards fails closed with ``ValueError``.

* **Eligibility (Decision 3.2).** A ping is stationary-eligible iff its ``sog`` is finite and
  ``<= max_sog_knots``; when ``sog`` is null/NaN, iff ``implied_speed_knots`` is finite and
  ``<= max_sog_knots``; when both are null/NaN the ping **fails closed** (not eligible).
* **Episodes (anchor-point containment).** An eligible ping with no active episode starts one
  anchored at that ping. Each following ping either ends the episode (not eligible), ends it and
  starts a new one at this ping (gap ``> max_gap_s`` from the previous member, or haversine
  distance from the anchor ``> max_displacement_m``), or is appended. Open episodes are
  finalized at the end of the vessel's pings.
* **Emission.** An episode becomes a :class:`StayPoint` iff ``num_points >= min_points`` and
  ``duration_s = end_ts - start_ts >= min_duration_s`` (elapsed time, including bridged gaps).

Every parameter is a locked ADR-012 hypothesis. Per Decision 1.4, AIS output must never be used
to tune a threshold, buffer or geometry; sensitivity grids are reported, never selected from.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Final

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from aegismar.clustering.config import QualityFilterPolicy
from aegismar.clustering.types import datetime_to_epoch_us, epoch_us_to_datetime
from aegismar.ingestion.provenance import compute_content_fingerprint, compute_file_sha256
from aegismar.spatial.haversine import EARTH_RADIUS_METERS, haversine_distance_meters
from aegismar.staypoint.berth import (
    CLASS_ANCHORED_DESIGNATED,
    CLASS_BERTHED,
    CLASS_STATIONARY_UNDESIGNATED,
    DEFAULT_BERTH_BUFFER_M,
    AnchorageLayer,
    BerthExclusionLayer,
    Classification,
    classify_point,
)

#: Dataset slicing bbox ``(min_lat, min_lon, max_lat, max_lon)`` (ADR-012 §3.3, datasets.md §2).
DEFAULT_STUDY_BBOX: Final[tuple[float, float, float, float]] = (33.5, -118.4, 33.9, -118.0)
#: Locked ``max_gap_s`` sensitivity grid (ADR-012 Decision 3.2); never used to select a default.
MAX_GAP_SENSITIVITY_S: Final[tuple[float, ...]] = (900.0, 1200.0, 1800.0)
CLASSIFICATIONS: Final[tuple[Classification, ...]] = (
    CLASS_BERTHED,
    CLASS_ANCHORED_DESIGNATED,
    CLASS_STATIONARY_UNDESIGNATED,
)
EXTRACTOR_VERSION: Final[str] = "staypoint-anchor-containment-v1.0"

_US_PER_S: Final[int] = 1_000_000
_US_PER_DAY: Final[int] = 86_400 * _US_PER_S
_PARQUET_COLUMNS: Final[tuple[str, ...]] = (
    "source_row",
    "mmsi",
    "timestamp_utc",
    "latitude",
    "longitude",
    "sog",
    "implied_speed_knots",
    "vessel_type",
    "quality_flags",
)


def _require_finite(name: str, value: float) -> None:
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        raise ValueError(f"{name} must be a finite number, got {value!r}")


@dataclass(frozen=True, slots=True)
class StayPointConfig:
    """Validated ADR-012 Decision 3.2 / 2.2 parameters (initial hypotheses, never AIS-tuned)."""

    max_displacement_m: float = 500.0
    min_duration_s: float = 1800.0
    max_sog_knots: float = 1.0
    min_points: int = 3
    max_gap_s: float = 900.0
    berth_buffer_m: float = DEFAULT_BERTH_BUFFER_M
    study_bbox: tuple[float, float, float, float] = DEFAULT_STUDY_BBOX
    boundary_margin_m: float = 500.0

    def __post_init__(self) -> None:
        for name in (
            "max_displacement_m",
            "min_duration_s",
            "max_sog_knots",
            "max_gap_s",
            "berth_buffer_m",
            "boundary_margin_m",
        ):
            _require_finite(name, getattr(self, name))
        if self.max_displacement_m <= 0.0:
            raise ValueError("max_displacement_m must be > 0")
        if self.min_duration_s <= 0.0:
            raise ValueError("min_duration_s must be > 0")
        if self.max_sog_knots < 0.0:
            raise ValueError("max_sog_knots must be >= 0")
        if self.max_gap_s <= 0.0:
            raise ValueError("max_gap_s must be > 0")
        if self.berth_buffer_m < 0.0:
            raise ValueError("berth_buffer_m must be >= 0")
        if self.boundary_margin_m < 0.0:
            raise ValueError("boundary_margin_m must be >= 0")
        if isinstance(self.min_points, bool) or not isinstance(self.min_points, int):
            raise ValueError(f"min_points must be an integer, got {self.min_points!r}")
        if self.min_points < 2:
            raise ValueError("min_points must be >= 2")
        if len(self.study_bbox) != 4:
            raise ValueError("study_bbox must be (min_lat, min_lon, max_lat, max_lon)")
        for value in self.study_bbox:
            _require_finite("study_bbox", value)
        min_lat, min_lon, max_lat, max_lon = self.study_bbox
        if not (-90.0 <= min_lat < max_lat <= 90.0 and -180.0 <= min_lon < max_lon <= 180.0):
            raise ValueError(
                f"study_bbox must be (min_lat, min_lon, max_lat, max_lon), got {self.study_bbox}"
            )

    def to_dict(self) -> dict[str, Any]:
        """Serialize for run provenance."""
        data = asdict(self)
        data["study_bbox"] = list(self.study_bbox)
        data["extractor_version"] = EXTRACTOR_VERSION
        return data


@dataclass(frozen=True, slots=True)
class StayPointObservation:
    """One canonical AIS ping for in-memory (synthetic or programmatic) extraction."""

    source_row: int
    mmsi: str
    timestamp_utc: datetime
    latitude: float
    longitude: float
    sog_knots: float | None = None
    implied_speed_knots: float | None = None
    vessel_type: int | None = None
    quality_flags: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class StayPoint:
    """One extracted, classified stay-point (ADR-012 §3.3 fields + Decision 1.2 fields)."""

    stay_id: str
    mmsi: str
    vessel_type: int | None
    start_ts_utc: datetime
    end_ts_utc: datetime
    duration_s: float
    max_internal_gap_s: float
    num_points: int
    centroid_lat: float
    centroid_lon: float
    max_anchor_displacement_m: float
    near_study_boundary: bool
    is_day_truncated: bool
    first_source_row: int
    last_source_row: int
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

    def to_dict(self) -> dict[str, Any]:
        """JSON-serializable representation (ISO-8601 UTC timestamps, lists for tuples)."""
        data = asdict(self)
        data["start_ts_utc"] = self.start_ts_utc.isoformat()
        data["end_ts_utc"] = self.end_ts_utc.isoformat()
        data["all_matching_anchorages"] = list(self.all_matching_anchorages)
        return data


@dataclass(frozen=True)
class StayPointExtractionResult:
    """Stay-points plus row/vessel accounting and provenance for one extraction run."""

    stay_points: tuple[StayPoint, ...]
    config: StayPointConfig
    quality_filter: QualityFilterPolicy
    total_rows: int
    filtered_rows: int
    excluded_rows: int
    excluded_breakdown: Mapping[str, int]
    unique_vessels_input: int
    unique_vessels_with_stays: int
    class_counts: Mapping[str, int]
    unique_vessels_by_class: Mapping[str, int]
    primary_zone_counts: Mapping[str, int]
    unique_vessels_by_primary_zone: Mapping[str, int]
    deep_draft_subzone_counts: Mapping[str, int]
    explosives_overlay_count: int
    overlapping_anchorage_berth_counts: Mapping[str, int]
    near_boundary_count: int
    day_truncated_count: int
    input_parquet_sha256: str | None = None
    input_content_fingerprint_sha256: str | None = None
    anchorages_geojson_sha256: str | None = None
    berth_geojson_sha256: str | None = None
    extra_provenance: Mapping[str, Any] = field(default_factory=dict)

    def summary_dict(self) -> dict[str, Any]:
        """JSON-serializable summary (no per-stay records)."""
        return {
            "extractor_version": EXTRACTOR_VERSION,
            "config": self.config.to_dict(),
            "quality_filter": self.quality_filter.to_dict(),
            "total_rows": self.total_rows,
            "filtered_rows": self.filtered_rows,
            "excluded_rows": self.excluded_rows,
            "excluded_breakdown": dict(sorted(self.excluded_breakdown.items())),
            "unique_vessels_input": self.unique_vessels_input,
            "unique_vessels_with_stays": self.unique_vessels_with_stays,
            "stay_point_count": len(self.stay_points),
            "class_counts": dict(self.class_counts),
            "unique_vessels_by_class": dict(self.unique_vessels_by_class),
            "primary_zone_counts": dict(self.primary_zone_counts),
            "unique_vessels_by_primary_zone": dict(self.unique_vessels_by_primary_zone),
            "deep_draft_subzone_counts": dict(self.deep_draft_subzone_counts),
            "explosives_overlay_count": self.explosives_overlay_count,
            "overlapping_anchorage_berth_counts": dict(self.overlapping_anchorage_berth_counts),
            "near_boundary_count": self.near_boundary_count,
            "day_truncated_count": self.day_truncated_count,
            "provenance": {
                "input_parquet_sha256": self.input_parquet_sha256,
                "input_content_fingerprint_sha256": self.input_content_fingerprint_sha256,
                "anchorages_geojson_sha256": self.anchorages_geojson_sha256,
                "berth_geojson_sha256": self.berth_geojson_sha256,
                **dict(self.extra_provenance),
            },
        }


# ---------------------------------------------------------------------------
# Column store (filtered pings)
# ---------------------------------------------------------------------------


@dataclass
class _Pings:
    source_rows: list[int] = field(default_factory=list)
    mmsis: list[str] = field(default_factory=list)
    timestamps_us: list[int] = field(default_factory=list)
    latitudes: list[float] = field(default_factory=list)
    longitudes: list[float] = field(default_factory=list)
    sogs: list[float | None] = field(default_factory=list)
    implied_speeds: list[float | None] = field(default_factory=list)
    vessel_types: list[int | None] = field(default_factory=list)
    total_rows: int = 0
    excluded_rows: int = 0
    excluded_breakdown: Counter[str] = field(default_factory=Counter)

    def add(
        self,
        source_row: int,
        mmsi: str,
        timestamp_us: int,
        latitude: float,
        longitude: float,
        sog: float | None,
        implied_speed: float | None,
        vessel_type: int | None,
        flags: Sequence[str] | None,
        excluded_flags: frozenset[str],
    ) -> None:
        self.total_rows += 1
        matched = [flag for flag in (flags or ()) if flag in excluded_flags]
        if matched:
            self.excluded_rows += 1
            self.excluded_breakdown.update(matched)
            return
        if not (math.isfinite(latitude) and math.isfinite(longitude)):
            raise ValueError(f"source_row {source_row}: non-finite coordinates")
        self.source_rows.append(int(source_row))
        self.mmsis.append(mmsi)
        self.timestamps_us.append(int(timestamp_us))
        self.latitudes.append(float(latitude))
        self.longitudes.append(float(longitude))
        self.sogs.append(None if sog is None else float(sog))
        self.implied_speeds.append(None if implied_speed is None else float(implied_speed))
        self.vessel_types.append(None if vessel_type is None else int(vessel_type))


# ---------------------------------------------------------------------------
# Per-ping / per-episode helpers
# ---------------------------------------------------------------------------


def is_stationary_eligible(
    sog_knots: float | None, implied_speed_knots: float | None, max_sog_knots: float
) -> bool:
    """ADR-012 Decision 3.2 eligibility: SOG first, implied speed fallback, else fail closed."""
    if sog_knots is not None and math.isfinite(sog_knots):
        return sog_knots <= max_sog_knots
    if implied_speed_knots is not None and math.isfinite(implied_speed_knots):
        return implied_speed_knots <= max_sog_knots
    return False


def spherical_centroid(
    latitudes: Sequence[float], longitudes: Sequence[float]
) -> tuple[float, float]:
    """Mean of 3D unit vectors, projected back to the sphere ``(lat, lon)``.

    Handles the antimeridian; agrees with the arithmetic mean to well under a millimetre for
    sub-kilometre clusters at LA/LB. A degenerate (zero) mean falls back to the first point.
    """
    lat = np.radians(np.asarray(latitudes, dtype=np.float64))
    lon = np.radians(np.asarray(longitudes, dtype=np.float64))
    cos_lat = np.cos(lat)
    x = float(np.mean(cos_lat * np.cos(lon)))
    y = float(np.mean(cos_lat * np.sin(lon)))
    z = float(np.mean(np.sin(lat)))
    norm = math.sqrt(x * x + y * y + z * z)
    if norm < 1e-12:
        return float(latitudes[0]), float(longitudes[0])
    return math.degrees(math.asin(max(-1.0, min(1.0, z / norm)))), math.degrees(math.atan2(y, x))


def distance_to_bbox_edges_m(
    lat: float, lon: float, bbox: tuple[float, float, float, float]
) -> float:
    """Spherical distance (m) from an inside point to the nearest bbox edge; ``0.0`` if outside.

    Constant-latitude edges: ``R * |dlat|`` (the shortest path to a parallel runs along the
    meridian). Constant-longitude edges are meridian great circles: cross-track
    ``R * asin(cos(lat) * sin(|dlon|))``.
    """
    min_lat, min_lon, max_lat, max_lon = bbox
    if not (min_lat <= lat <= max_lat and min_lon <= lon <= max_lon):
        return 0.0
    to_parallel = EARTH_RADIUS_METERS * math.radians(min(lat - min_lat, max_lat - lat))
    cos_lat = math.cos(math.radians(lat))
    to_meridian = min(
        EARTH_RADIUS_METERS * math.asin(min(1.0, cos_lat * math.sin(math.radians(lon - min_lon)))),
        EARTH_RADIUS_METERS * math.asin(min(1.0, cos_lat * math.sin(math.radians(max_lon - lon)))),
    )
    return min(to_parallel, to_meridian)


def is_day_truncated(start_us: int, end_us: int, max_gap_s: float) -> bool:
    """Day-truncation flag (ADR-012 §3.3).

    ``True`` iff ``start_ts - 00:00:00 UTC of start_ts's UTC date <= max_gap_s`` **or**
    ``00:00:00 UTC of the day after end_ts's UTC date - end_ts <= max_gap_s``, i.e. the stay
    begins or ends within one ``max_gap_s`` of a UTC day boundary, so observation of the vessel
    may have been cut by the single-day dataset rather than by the vessel leaving.
    """
    since_midnight_s = (start_us - (start_us // _US_PER_DAY) * _US_PER_DAY) / _US_PER_S
    next_midnight_us = (end_us // _US_PER_DAY + 1) * _US_PER_DAY
    until_midnight_s = (next_midnight_us - end_us) / _US_PER_S
    return since_midnight_s <= max_gap_s or until_midnight_s <= max_gap_s


def _vessel_type_mode(values: Sequence[int | None]) -> int | None:
    counts = Counter(v for v in values if v is not None)
    if not counts:
        return None
    best = max(counts.values())
    return min(code for code, count in counts.items() if count == best)


# ---------------------------------------------------------------------------
# Extraction core
# ---------------------------------------------------------------------------


def _vessel_order(pings: _Pings) -> dict[str, list[int]]:
    """Group ping indices by MMSI (sorted MMSIs) and verify canonical in-vessel order."""
    groups: dict[str, list[int]] = {}
    for index, mmsi in enumerate(pings.mmsis):
        groups.setdefault(mmsi, []).append(index)
    for mmsi, indices in groups.items():
        for prev, curr in zip(indices[:-1], indices[1:], strict=True):
            prev_key = (pings.timestamps_us[prev], pings.source_rows[prev])
            curr_key = (pings.timestamps_us[curr], pings.source_rows[curr])
            if pings.timestamps_us[curr] < pings.timestamps_us[prev]:
                raise ValueError(
                    f"MMSI {mmsi}: timestamp goes backwards at source_row "
                    f"{pings.source_rows[curr]} (fail-closed; canonical order required)"
                )
            if not prev_key < curr_key:
                raise ValueError(
                    f"MMSI {mmsi}: rows not in canonical (timestamp_utc, source_row) order at "
                    f"source_row {pings.source_rows[curr]}"
                )
    return {mmsi: groups[mmsi] for mmsi in sorted(groups)}


def _vessel_episodes(
    indices: Sequence[int], pings: _Pings, config: StayPointConfig
) -> list[list[int]]:
    """Return candidate episodes (lists of ping indices) for one vessel."""
    max_gap_us = config.max_gap_s * _US_PER_S
    episodes: list[list[int]] = []
    current: list[int] = []
    anchor_lat = anchor_lon = 0.0
    for index in indices:
        eligible = is_stationary_eligible(
            pings.sogs[index], pings.implied_speeds[index], config.max_sog_knots
        )
        if not eligible:
            if current:
                episodes.append(current)
                current = []
            continue
        if current:
            gap_us = pings.timestamps_us[index] - pings.timestamps_us[current[-1]]
            displacement = haversine_distance_meters(
                anchor_lat, anchor_lon, pings.latitudes[index], pings.longitudes[index]
            )
            if gap_us <= max_gap_us and displacement <= config.max_displacement_m:
                current.append(index)
                continue
            episodes.append(current)
        current = [index]
        anchor_lat, anchor_lon = pings.latitudes[index], pings.longitudes[index]
    if current:
        episodes.append(current)
    return episodes


def _build_stay_point(
    seq: int,
    members: Sequence[int],
    pings: _Pings,
    config: StayPointConfig,
    berth_layer: BerthExclusionLayer,
    anchorage_layer: AnchorageLayer,
) -> StayPoint:
    first, last = members[0], members[-1]
    mmsi = pings.mmsis[first]
    start_us, end_us = pings.timestamps_us[first], pings.timestamps_us[last]
    lats = [pings.latitudes[i] for i in members]
    lons = [pings.longitudes[i] for i in members]
    anchor_lat, anchor_lon = lats[0], lons[0]
    times = [pings.timestamps_us[i] for i in members]
    max_gap_us = max((b - a for a, b in zip(times[:-1], times[1:], strict=True)), default=0)
    max_displacement = max(
        haversine_distance_meters(anchor_lat, anchor_lon, la, lo)
        for la, lo in zip(lats, lons, strict=True)
    )
    near_boundary = any(
        distance_to_bbox_edges_m(la, lo, config.study_bbox) <= config.boundary_margin_m
        for la, lo in zip(lats, lons, strict=True)
    )
    centroid_lat, centroid_lon = spherical_centroid(lats, lons)
    result = classify_point(
        centroid_lat,
        centroid_lon,
        berth_layer,
        anchorage_layer,
        berth_buffer_m=config.berth_buffer_m,
    )
    return StayPoint(
        stay_id=f"{mmsi}_{seq:04d}",
        mmsi=mmsi,
        vessel_type=_vessel_type_mode([pings.vessel_types[i] for i in members]),
        start_ts_utc=epoch_us_to_datetime(start_us),
        end_ts_utc=epoch_us_to_datetime(end_us),
        duration_s=(end_us - start_us) / _US_PER_S,
        max_internal_gap_s=max_gap_us / _US_PER_S,
        num_points=len(members),
        centroid_lat=centroid_lat,
        centroid_lon=centroid_lon,
        max_anchor_displacement_m=max_displacement,
        near_study_boundary=near_boundary,
        is_day_truncated=is_day_truncated(start_us, end_us, config.max_gap_s),
        first_source_row=pings.source_rows[first],
        last_source_row=pings.source_rows[last],
        classification=result.classification,
        is_berthed=result.is_berthed,
        min_berth_distance_m=result.min_berth_distance_m,
        nearest_berth_id=result.nearest_berth_id,
        primary_anchorage_zone=result.primary_anchorage_zone,
        special_anchorage_overlay=result.special_anchorage_overlay,
        deep_draft_subzone=result.deep_draft_subzone,
        all_matching_anchorages=result.all_matching_anchorages,
        overlapping_anchorage_zone=result.overlapping_anchorage_zone,
        berth_buffer_m=result.berth_buffer_m,
    )


def _sorted_counts(counter: Counter[str]) -> dict[str, int]:
    return dict(sorted(counter.items()))


def _run(
    pings: _Pings,
    berth_layer: BerthExclusionLayer,
    anchorage_layer: AnchorageLayer,
    config: StayPointConfig,
    policy: QualityFilterPolicy,
    provenance: Mapping[str, Any] | None = None,
) -> StayPointExtractionResult:
    stays: list[StayPoint] = []
    vessels = _vessel_order(pings)
    duration_us = config.min_duration_s * _US_PER_S
    for indices in vessels.values():
        seq = 0
        for members in _vessel_episodes(indices, pings, config):
            if len(members) < config.min_points:
                continue
            if pings.timestamps_us[members[-1]] - pings.timestamps_us[members[0]] < duration_us:
                continue
            seq += 1
            stays.append(
                _build_stay_point(seq, members, pings, config, berth_layer, anchorage_layer)
            )

    class_counts: Counter[str] = Counter(dict.fromkeys(CLASSIFICATIONS, 0))
    vessels_by_class: dict[str, set[str]] = {name: set() for name in CLASSIFICATIONS}
    zone_counts: Counter[str] = Counter()
    vessels_by_zone: dict[str, set[str]] = {}
    deep_counts: Counter[str] = Counter()
    overlap_counts: Counter[str] = Counter()
    for stay in stays:
        class_counts[stay.classification] += 1
        vessels_by_class[stay.classification].add(stay.mmsi)
        if stay.primary_anchorage_zone is not None:
            zone_counts[stay.primary_anchorage_zone] += 1
            vessels_by_zone.setdefault(stay.primary_anchorage_zone, set()).add(stay.mmsi)
        if stay.deep_draft_subzone is not None:
            deep_counts[stay.deep_draft_subzone] += 1
        if stay.overlapping_anchorage_zone is not None:
            overlap_counts[stay.overlapping_anchorage_zone] += 1

    prov = dict(provenance or {})
    return StayPointExtractionResult(
        stay_points=tuple(stays),
        config=config,
        quality_filter=policy,
        total_rows=pings.total_rows,
        filtered_rows=len(pings.source_rows),
        excluded_rows=pings.excluded_rows,
        excluded_breakdown=_sorted_counts(pings.excluded_breakdown),
        unique_vessels_input=len(vessels),
        unique_vessels_with_stays=len({stay.mmsi for stay in stays}),
        class_counts={name: class_counts[name] for name in CLASSIFICATIONS},
        unique_vessels_by_class={name: len(vessels_by_class[name]) for name in CLASSIFICATIONS},
        primary_zone_counts=_sorted_counts(zone_counts),
        unique_vessels_by_primary_zone={k: len(v) for k, v in sorted(vessels_by_zone.items())},
        deep_draft_subzone_counts=_sorted_counts(deep_counts),
        explosives_overlay_count=sum(1 for s in stays if s.special_anchorage_overlay is not None),
        overlapping_anchorage_berth_counts=_sorted_counts(overlap_counts),
        near_boundary_count=sum(1 for s in stays if s.near_study_boundary),
        day_truncated_count=sum(1 for s in stays if s.is_day_truncated),
        input_parquet_sha256=prov.pop("input_parquet_sha256", None),
        input_content_fingerprint_sha256=prov.pop("input_content_fingerprint_sha256", None),
        anchorages_geojson_sha256=anchorage_layer.source_sha256,
        berth_geojson_sha256=berth_layer.source_sha256,
        extra_provenance=prov,
    )


def extract_stay_points(
    observations: Sequence[StayPointObservation],
    berth_layer: BerthExclusionLayer,
    anchorage_layer: AnchorageLayer,
    config: StayPointConfig | None = None,
    policy: QualityFilterPolicy | None = None,
) -> StayPointExtractionResult:
    """Extract and classify stay-points from in-memory observations.

    Observations may interleave MMSIs; within one MMSI they must already be in canonical
    ``(timestamp_utc, source_row)`` order (a backwards timestamp raises ``ValueError``).
    Naive datetimes are interpreted as UTC.
    """
    cfg = config if config is not None else StayPointConfig()
    pol = policy if policy is not None else QualityFilterPolicy()
    excluded = pol.effective_excluded_flags()
    pings = _Pings()
    for obs in observations:
        pings.add(
            obs.source_row,
            obs.mmsi,
            datetime_to_epoch_us(obs.timestamp_utc),
            obs.latitude,
            obs.longitude,
            obs.sog_knots,
            obs.implied_speed_knots,
            obs.vessel_type,
            obs.quality_flags,
            excluded,
        )
    return _run(pings, berth_layer, anchorage_layer, cfg, pol)


def extract_stay_points_from_parquet(
    parquet_path: Path | str,
    berth_layer: BerthExclusionLayer,
    anchorage_layer: AnchorageLayer,
    config: StayPointConfig | None = None,
    policy: QualityFilterPolicy | None = None,
    *,
    compute_fingerprint: bool = True,
) -> StayPointExtractionResult:
    """Extract stay-points from a canonical cleaned AIS Parquet file, read-only.

    Computes the streamed file SHA-256 (verified unchanged after reading, fail-closed) and, by
    default, the ``aegismar-logical-v1`` content fingerprint (ADR-011), then applies
    ``QualityFilterPolicy`` (default: exclude timestamp conflicts) and runs extraction.
    """
    path = Path(parquet_path)
    if not path.is_file():
        raise FileNotFoundError(f"Canonical AIS Parquet file does not exist: {path}")
    cfg = config if config is not None else StayPointConfig()
    pol = policy if policy is not None else QualityFilterPolicy()

    sha_before = compute_file_sha256(path)
    fingerprint = compute_content_fingerprint(path) if compute_fingerprint else None
    table = pq.read_table(str(path), columns=list(_PARQUET_COLUMNS))
    columns = {
        name: (
            table.column(name).cast(pa.int64()).to_pylist()
            if name == "timestamp_utc"
            else table.column(name).to_pylist()
        )
        for name in _PARQUET_COLUMNS
    }
    sha_after = compute_file_sha256(path)
    if sha_after != sha_before:
        raise RuntimeError(f"Input Parquet changed while reading: {sha_before} -> {sha_after}")

    excluded = pol.effective_excluded_flags()
    pings = _Pings()
    for i in range(int(table.num_rows)):
        pings.add(
            columns["source_row"][i],
            columns["mmsi"][i],
            columns["timestamp_utc"][i],
            columns["latitude"][i],
            columns["longitude"][i],
            columns["sog"][i],
            columns["implied_speed_knots"][i],
            columns["vessel_type"][i],
            columns["quality_flags"][i],
            excluded,
        )
    provenance: dict[str, Any] = {
        "input_parquet_sha256": sha_before,
        "input_content_fingerprint_sha256": (
            fingerprint.content_fingerprint_sha256 if fingerprint is not None else None
        ),
        "input_path": path.as_posix(),
    }
    if fingerprint is not None:
        provenance["content_fingerprint_version"] = fingerprint.content_fingerprint_version
        provenance["canonical_order_verified"] = fingerprint.canonical_order_verified
    return _run(pings, berth_layer, anchorage_layer, cfg, pol, provenance)


__all__ = [
    "CLASSIFICATIONS",
    "DEFAULT_STUDY_BBOX",
    "EXTRACTOR_VERSION",
    "MAX_GAP_SENSITIVITY_S",
    "StayPoint",
    "StayPointConfig",
    "StayPointExtractionResult",
    "StayPointObservation",
    "distance_to_bbox_edges_m",
    "extract_stay_points",
    "extract_stay_points_from_parquet",
    "is_day_truncated",
    "is_stationary_eligible",
    "spherical_centroid",
]
