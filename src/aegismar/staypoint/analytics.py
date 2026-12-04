"""Anchorage dwell metrics and candidate informal waiting zones (ADR-012, Milestone W4-02).

Consumes W4-01 stay-points (:mod:`aegismar.staypoint.extractor`) and aggregates them without
re-classifying any stay:

* **Designated anchorages.** ``ANCHORED_DESIGNATED`` stays are grouped by
  ``primary_anchorage_zone`` only. ``deep_draft_subzone`` and ``special_anchorage_overlay`` are
  reported as separate flag rollups and are never added to a primary zone's totals
  (ADR-012 Decision 1.2: a stay counts in exactly one anchorage).
* **Unique-vessel metrics.** Every zone reports stay counts *and* ``count(distinct mmsi)``.
  Dwell hours are reported per stay and per vessel (the sum of one MMSI's stay durations in the
  zone), so a vessel whose stay is split by a reception gap is not counted as several vessels
  (system-architecture.md §3.6).
* **Candidate informal waiting zones (ADR-012 Decision 3.5, deferred to W4-02).**
  ``STATIONARY_UNDESIGNATED`` stay centroids are clustered with haversine DBSCAN. A cluster is
  emitted as ``CANDIDATE_INFORMAL_WAITING_ZONE`` only if it holds at least
  ``informal_min_unique_vessels`` distinct MMSIs. Candidates are unconfirmed hypotheses, never
  designated anchorages; stays outside a qualifying cluster stay ``STATIONARY_UNDESIGNATED``.

Statistics: ``median`` and ``p90`` use NumPy's default linear interpolation. Durations are
``StayPoint.duration_s / 3600`` (elapsed time including bridged gaps, ADR-012 §3.3); day-truncated
and near-boundary stays are counted, never dropped, so their dwell is a lower bound.

Pure Python/NumPy plus ``sklearn.cluster.DBSCAN`` (no ``shapely``/``pyproj``). Every parameter is
an initial hypothesis recorded in provenance; AIS output must never be used to tune it
(ADR-012 Decision 1.4).
"""

from __future__ import annotations

import hashlib
import json
import math
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Final

import numpy as np
from sklearn.cluster import DBSCAN

from aegismar.clustering.config import QualityFilterPolicy
from aegismar.spatial.haversine import EARTH_RADIUS_METERS
from aegismar.staypoint.berth import (
    CLASS_ANCHORED_DESIGNATED,
    CLASS_BERTHED,
    CLASS_STATIONARY_UNDESIGNATED,
    ROLE_DEEP_DRAFT_SUBZONE,
    AnchorageLayer,
    BerthExclusionLayer,
)
from aegismar.staypoint.extractor import (
    EXTRACTOR_VERSION,
    StayPoint,
    StayPointConfig,
    StayPointExtractionResult,
    extract_stay_points_from_parquet,
    spherical_centroid,
)

ANALYTICS_VERSION: Final[str] = "anchorage-analytics-v1.0"
LABEL_CANDIDATE_INFORMAL_WAITING_ZONE: Final[str] = "CANDIDATE_INFORMAL_WAITING_ZONE"

#: Coarse ITU-R M.1371 ship-type buckets used for the MMSI-level vessel-type mix.
VESSEL_TYPE_CATEGORIES: Final[tuple[str, ...]] = (
    "cargo",
    "tanker",
    "tug_tow",
    "fishing",
    "passenger",
    "pleasure_sailing",
    "other",
    "unknown",
)
DWELL_STAT_KEYS: Final[tuple[str, ...]] = ("mean", "median", "min", "max", "p90", "total")

INFORMAL_ZONE_CAVEAT: Final[str] = (
    "Candidate informal waiting zones are unconfirmed hypotheses derived from clustering "
    "STATIONARY_UNDESIGNATED stay-point centroids. They are not designated anchorages and may "
    "include recreational marinas, moorings, or berths missing from the berth-infrastructure "
    "layer (berth-coverage gaps, ADR-012 §1.3). Each candidate requires independent "
    "verification before any operational or regulatory interpretation."
)

OUTPUT_METRICS: Final[str] = "anchorage_metrics.json"
OUTPUT_DESIGNATED: Final[str] = "designated_anchorages.geojson"
OUTPUT_INFORMAL: Final[str] = "candidate_informal_zones.geojson"
OUTPUT_STAY_POINTS: Final[str] = "stay_points.geojson"
OUTPUT_FILES: Final[tuple[str, ...]] = (
    OUTPUT_METRICS,
    OUTPUT_DESIGNATED,
    OUTPUT_INFORMAL,
    OUTPUT_STAY_POINTS,
)


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------


def _require_int(name: str, value: object, minimum: int) -> None:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} must be an integer, got {value!r}")
    if value < minimum:
        raise ValueError(f"{name} must be >= {minimum}, got {value}")


@dataclass(frozen=True, slots=True)
class AnchorageAnalyticsConfig:
    """Validated W4-02 parameters (initial hypotheses, never AIS-tuned)."""

    stay_point_config: StayPointConfig = field(default_factory=StayPointConfig)
    informal_eps_m: float = 500.0
    informal_min_stays: int = 3
    informal_min_unique_vessels: int = 2

    def __post_init__(self) -> None:
        if not isinstance(self.stay_point_config, StayPointConfig):
            raise ValueError("stay_point_config must be a StayPointConfig")
        eps = self.informal_eps_m
        if (
            isinstance(eps, bool)
            or not isinstance(eps, int | float)
            or not math.isfinite(eps)
            or eps <= 0.0
        ):
            raise ValueError(f"informal_eps_m must be a finite number > 0, got {eps!r}")
        _require_int("informal_min_stays", self.informal_min_stays, 2)
        _require_int("informal_min_unique_vessels", self.informal_min_unique_vessels, 1)

    def to_dict(self) -> dict[str, Any]:
        """Serialize for run provenance."""
        return {
            "analytics_version": ANALYTICS_VERSION,
            "stay_point_config": self.stay_point_config.to_dict(),
            "informal_eps_m": float(self.informal_eps_m),
            "informal_min_stays": self.informal_min_stays,
            "informal_min_unique_vessels": self.informal_min_unique_vessels,
        }


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def vessel_type_category(code: int | None) -> str:
    """Map an AIS ship-type code (ITU-R M.1371) to a coarse category."""
    if code is None or code == 0:
        return "unknown"
    if 70 <= code <= 79:
        return "cargo"
    if 80 <= code <= 89:
        return "tanker"
    if code in (31, 32, 52):
        return "tug_tow"
    if code == 30:
        return "fishing"
    if 60 <= code <= 69:
        return "passenger"
    if code in (36, 37):
        return "pleasure_sailing"
    return "other"


def dwell_statistics(hours: Sequence[float]) -> dict[str, float | None]:
    """Mean, median, min, max, p90 and total of dwell hours (all ``None`` when empty)."""
    if len(hours) == 0:
        return dict.fromkeys(DWELL_STAT_KEYS)
    values = np.asarray(hours, dtype=np.float64)
    return {
        "mean": float(np.mean(values)),
        "median": float(np.median(values)),
        "min": float(np.min(values)),
        "max": float(np.max(values)),
        "p90": float(np.percentile(values, 90.0)),
        "total": float(np.sum(values)),
    }


def _stay_hours(stay: StayPoint) -> float:
    return stay.duration_s / 3600.0


def _per_vessel_hours(stays: Sequence[StayPoint]) -> list[float]:
    totals: dict[str, float] = {}
    for stay in stays:
        totals[stay.mmsi] = totals.get(stay.mmsi, 0.0) + _stay_hours(stay)
    return [totals[mmsi] for mmsi in sorted(totals)]


def _dominant_vessel_type(stays: Sequence[StayPoint]) -> int | None:
    """Most frequent non-null ``vessel_type`` across stays; ties go to the smallest code."""
    counts = Counter(s.vessel_type for s in stays if s.vessel_type is not None)
    if not counts:
        return None
    best = max(counts.values())
    return min(code for code, count in counts.items() if count == best)


def vessel_type_mix_by_mmsi(stays: Sequence[StayPoint]) -> dict[str, int]:
    """Unique MMSIs per category; each MMSI counts once, by its dominant type in ``stays``."""
    by_vessel: dict[str, list[StayPoint]] = {}
    for stay in stays:
        by_vessel.setdefault(stay.mmsi, []).append(stay)
    mix = dict.fromkeys(VESSEL_TYPE_CATEGORIES, 0)
    for vessel_stays in by_vessel.values():
        mix[vessel_type_category(_dominant_vessel_type(vessel_stays))] += 1
    return mix


def _flag_rollup(stays: Sequence[StayPoint], key: str) -> dict[str, dict[str, int]]:
    groups: dict[str, list[StayPoint]] = {}
    for stay in stays:
        value = getattr(stay, key)
        if value is not None:
            groups.setdefault(value, []).append(stay)
    return {
        name: {
            "stay_count": len(members),
            "unique_vessel_count": len({s.mmsi for s in members}),
        }
        for name, members in sorted(groups.items())
    }


# ---------------------------------------------------------------------------
# Designated anchorages
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DesignatedZoneMetrics:
    """Utilization of one zone that can be a ``primary_anchorage_zone``."""

    zone_id: str
    zone_name: str
    cfr_section: str
    zone_group: str
    primary_rank: int | None
    layer_role: str
    stay_count: int
    unique_vessel_count: int
    per_stay_dwell_hours: Mapping[str, float | None]
    per_vessel_dwell_hours: Mapping[str, float | None]
    vessel_type_mix_by_mmsi: Mapping[str, int]
    day_truncated_stays: int
    near_boundary_stays: int

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["per_stay_dwell_hours"] = dict(self.per_stay_dwell_hours)
        data["per_vessel_dwell_hours"] = dict(self.per_vessel_dwell_hours)
        data["vessel_type_mix_by_mmsi"] = dict(self.vessel_type_mix_by_mmsi)
        return data


def compute_designated_zone_metrics(
    stays: Sequence[StayPoint], anchorage_layer: AnchorageLayer
) -> tuple[DesignatedZoneMetrics, ...]:
    """Metrics for every primary-capable zone (``primary`` and explosives fallback).

    Only ``ANCHORED_DESIGNATED`` stays are counted, each in its ``primary_anchorage_zone`` only.
    Zones with no stays are reported with zero counts. Ordered by ``(primary_rank, zone_id)``.
    """
    by_zone: dict[str, list[StayPoint]] = {}
    for stay in stays:
        if stay.classification == CLASS_ANCHORED_DESIGNATED:
            if stay.primary_anchorage_zone is None:
                raise ValueError(f"{stay.stay_id}: ANCHORED_DESIGNATED without a primary zone")
            by_zone.setdefault(stay.primary_anchorage_zone, []).append(stay)

    candidates = sorted(
        (z for z in anchorage_layer.zones if z.layer_role != ROLE_DEEP_DRAFT_SUBZONE),
        key=lambda z: z.sort_key,
    )
    known = {z.zone_id for z in candidates}
    unknown = sorted(set(by_zone) - known)
    if unknown:
        raise ValueError(f"Stays reference primary zones missing from the layer: {unknown}")

    metrics: list[DesignatedZoneMetrics] = []
    for zone in candidates:
        members = by_zone.get(zone.zone_id, [])
        metrics.append(
            DesignatedZoneMetrics(
                zone_id=zone.zone_id,
                zone_name=zone.zone_name,
                cfr_section=zone.cfr_section,
                zone_group=zone.zone_group,
                primary_rank=zone.primary_rank,
                layer_role=zone.layer_role,
                stay_count=len(members),
                unique_vessel_count=len({s.mmsi for s in members}),
                per_stay_dwell_hours=dwell_statistics([_stay_hours(s) for s in members]),
                per_vessel_dwell_hours=dwell_statistics(_per_vessel_hours(members)),
                vessel_type_mix_by_mmsi=vessel_type_mix_by_mmsi(members),
                day_truncated_stays=sum(1 for s in members if s.is_day_truncated),
                near_boundary_stays=sum(1 for s in members if s.near_study_boundary),
            )
        )
    return tuple(metrics)


def summarize_designated(stays: Sequence[StayPoint]) -> dict[str, Any]:
    """Non-double-counted totals across all designated anchorages plus flag rollups."""
    designated = [s for s in stays if s.classification == CLASS_ANCHORED_DESIGNATED]
    return {
        "stay_count": len(designated),
        "unique_vessel_count": len({s.mmsi for s in designated}),
        "per_stay_dwell_hours": dwell_statistics([_stay_hours(s) for s in designated]),
        "per_vessel_dwell_hours": dwell_statistics(_per_vessel_hours(designated)),
        "vessel_type_mix_by_mmsi": vessel_type_mix_by_mmsi(designated),
        "deep_draft_subzone_rollup": _flag_rollup(designated, "deep_draft_subzone"),
        "special_anchorage_overlay_rollup": _flag_rollup(designated, "special_anchorage_overlay"),
        "rollup_note": (
            "deep_draft_subzone and special_anchorage_overlay rollups are flags on stays already "
            "counted in their primary_anchorage_zone; never add them to zone totals."
        ),
    }


def berth_exclusion_summary(stays: Sequence[StayPoint]) -> dict[str, Any]:
    """``BERTHED`` stays (excluded from every anchorage metric) and their recorded overlaps."""
    berthed = [s for s in stays if s.classification == CLASS_BERTHED]
    overlaps = Counter(
        s.overlapping_anchorage_zone for s in berthed if s.overlapping_anchorage_zone is not None
    )
    return {
        "berthed_stays": len(berthed),
        "berthed_unique_vessels": len({s.mmsi for s in berthed}),
        "overlapping_anchorage_zone_counts": dict(sorted(overlaps.items())),
    }


# ---------------------------------------------------------------------------
# Candidate informal waiting zones
# ---------------------------------------------------------------------------


def _cross(o: tuple[float, float], a: tuple[float, float], b: tuple[float, float]) -> float:
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def convex_hull_geometry(points: Sequence[tuple[float, float]]) -> dict[str, Any]:
    """GeoJSON geometry for ``(lon, lat)`` points: planar convex hull (monotone chain).

    ``Point`` for one distinct position, ``LineString`` (between the two extreme points) for two
    distinct or collinear positions, else a closed counter-clockwise ``Polygon`` (RFC 7946).
    Planar lon/lat is adequate for the sub-kilometre clusters produced here.
    """
    unique = sorted({(float(lon), float(lat)) for lon, lat in points})
    if not unique:
        raise ValueError("convex_hull_geometry needs at least one point")
    if len(unique) == 1:
        return {"type": "Point", "coordinates": list(unique[0])}
    lower: list[tuple[float, float]] = []
    for p in unique:
        while len(lower) >= 2 and _cross(lower[-2], lower[-1], p) <= 0.0:
            lower.pop()
        lower.append(p)
    upper: list[tuple[float, float]] = []
    for p in reversed(unique):
        while len(upper) >= 2 and _cross(upper[-2], upper[-1], p) <= 0.0:
            upper.pop()
        upper.append(p)
    hull = lower[:-1] + upper[:-1]
    if len(hull) < 3:
        return {"type": "LineString", "coordinates": [list(unique[0]), list(unique[-1])]}
    ring = [list(p) for p in hull]
    ring.append(list(hull[0]))
    return {"type": "Polygon", "coordinates": [ring]}


@dataclass(frozen=True)
class CandidateInformalZone:
    """One qualifying DBSCAN cluster of ``STATIONARY_UNDESIGNATED`` stays (unconfirmed)."""

    candidate_zone_id: str
    label: str
    stay_ids: tuple[str, ...]
    stay_count: int
    unique_vessel_count: int
    per_stay_dwell_hours: Mapping[str, float | None]
    per_vessel_dwell_hours: Mapping[str, float | None]
    vessel_type_mix_by_mmsi: Mapping[str, int]
    centroid_lat: float
    centroid_lon: float
    day_truncated_stays: int
    near_boundary_stays: int
    geometry: Mapping[str, Any]
    caveat: str = INFORMAL_ZONE_CAVEAT

    def properties(self) -> dict[str, Any]:
        """GeoJSON ``properties`` (everything but the geometry)."""
        return {
            "candidate_zone_id": self.candidate_zone_id,
            "label": self.label,
            "stay_count": self.stay_count,
            "unique_vessel_count": self.unique_vessel_count,
            "per_stay_dwell_hours": dict(self.per_stay_dwell_hours),
            "per_vessel_dwell_hours": dict(self.per_vessel_dwell_hours),
            "vessel_type_mix_by_mmsi": dict(self.vessel_type_mix_by_mmsi),
            "centroid_lat": self.centroid_lat,
            "centroid_lon": self.centroid_lon,
            "day_truncated_stays": self.day_truncated_stays,
            "near_boundary_stays": self.near_boundary_stays,
            "stay_ids": list(self.stay_ids),
            "caveat": self.caveat,
        }


@dataclass(frozen=True)
class InformalClusteringResult:
    """Candidate zones plus the accounting of every undesignated stay."""

    zones: tuple[CandidateInformalZone, ...]
    #: ``stay_id -> candidate_zone_id`` for clustered stays only.
    assignments: Mapping[str, str]
    undesignated_stays: int
    clustered_stays: int
    unclustered_stays: int
    dbscan_noise_stays: int
    #: DBSCAN clusters rejected by ``informal_min_unique_vessels`` (stays remain unclustered).
    rejected_clusters: tuple[Mapping[str, Any], ...]

    def summary_dict(self) -> dict[str, Any]:
        return {
            "undesignated_stays": self.undesignated_stays,
            "candidate_zone_count": len(self.zones),
            "clustered_stays": self.clustered_stays,
            "unclustered_stays": self.unclustered_stays,
            "dbscan_noise_stays": self.dbscan_noise_stays,
            "rejected_clusters": [dict(c) for c in self.rejected_clusters],
        }


def cluster_informal_waiting_zones(
    stays: Sequence[StayPoint], config: AnchorageAnalyticsConfig | None = None
) -> InformalClusteringResult:
    """Cluster ``STATIONARY_UNDESIGNATED`` centroids into candidate informal waiting zones.

    Haversine DBSCAN (``eps = informal_eps_m / EARTH_RADIUS_METERS`` radians,
    ``min_samples = informal_min_stays``) on stays sorted by ``stay_id`` (deterministic). Clusters
    with fewer than ``informal_min_unique_vessels`` distinct MMSIs are rejected. Zone ids are
    assigned by descending stay count, then centroid latitude and longitude.
    """
    cfg = config if config is not None else AnchorageAnalyticsConfig()
    undesignated = sorted(
        (s for s in stays if s.classification == CLASS_STATIONARY_UNDESIGNATED),
        key=lambda s: s.stay_id,
    )
    n = len(undesignated)
    if n < cfg.informal_min_stays:
        return InformalClusteringResult((), {}, n, 0, n, n, ())

    coords = np.radians(
        np.array([[s.centroid_lat, s.centroid_lon] for s in undesignated], dtype=np.float64)
    )
    labels = (
        DBSCAN(
            eps=cfg.informal_eps_m / EARTH_RADIUS_METERS,
            min_samples=cfg.informal_min_stays,
            metric="haversine",
            algorithm="ball_tree",
        )
        .fit(coords)
        .labels_
    )
    clusters: dict[int, list[StayPoint]] = {}
    for stay, label in zip(undesignated, labels.tolist(), strict=True):
        if label != -1:
            clusters.setdefault(int(label), []).append(stay)
    noise = int(np.sum(labels == -1))

    qualifying: list[tuple[list[StayPoint], float, float]] = []
    rejected: list[dict[str, Any]] = []
    for label in sorted(clusters):
        members = clusters[label]
        lat, lon = spherical_centroid(
            [s.centroid_lat for s in members], [s.centroid_lon for s in members]
        )
        vessels = len({s.mmsi for s in members})
        if vessels >= cfg.informal_min_unique_vessels:
            qualifying.append((members, lat, lon))
        else:
            rejected.append(
                {
                    "stay_count": len(members),
                    "unique_vessel_count": vessels,
                    "centroid_lat": lat,
                    "centroid_lon": lon,
                    "reason": "unique_vessel_count < informal_min_unique_vessels",
                }
            )
    qualifying.sort(key=lambda item: (-len(item[0]), item[1], item[2]))
    rejected.sort(key=lambda c: (-c["stay_count"], c["centroid_lat"], c["centroid_lon"]))

    width = max(2, len(str(len(qualifying))))
    zones: list[CandidateInformalZone] = []
    assignments: dict[str, str] = {}
    for index, (members, lat, lon) in enumerate(qualifying, start=1):
        zone_id = f"INFORMAL_WZ_{index:0{width}d}"
        zones.append(
            CandidateInformalZone(
                candidate_zone_id=zone_id,
                label=LABEL_CANDIDATE_INFORMAL_WAITING_ZONE,
                stay_ids=tuple(s.stay_id for s in members),
                stay_count=len(members),
                unique_vessel_count=len({s.mmsi for s in members}),
                per_stay_dwell_hours=dwell_statistics([_stay_hours(s) for s in members]),
                per_vessel_dwell_hours=dwell_statistics(_per_vessel_hours(members)),
                vessel_type_mix_by_mmsi=vessel_type_mix_by_mmsi(members),
                centroid_lat=lat,
                centroid_lon=lon,
                day_truncated_stays=sum(1 for s in members if s.is_day_truncated),
                near_boundary_stays=sum(1 for s in members if s.near_study_boundary),
                geometry=convex_hull_geometry([(s.centroid_lon, s.centroid_lat) for s in members]),
            )
        )
        for stay in members:
            assignments[stay.stay_id] = zone_id
    clustered = len(assignments)
    return InformalClusteringResult(
        zones=tuple(zones),
        assignments=assignments,
        undesignated_stays=n,
        clustered_stays=clustered,
        unclustered_stays=n - clustered,
        dbscan_noise_stays=noise,
        rejected_clusters=tuple(rejected),
    )


# ---------------------------------------------------------------------------
# Report, orchestration and export
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class AnchorageAnalyticsReport:
    """W4-02 analytics for one extraction run, with full provenance."""

    extraction: StayPointExtractionResult
    config: AnchorageAnalyticsConfig
    designated_zones: tuple[DesignatedZoneMetrics, ...]
    designated_summary: Mapping[str, Any]
    berth_exclusion: Mapping[str, Any]
    informal: InformalClusteringResult
    anchorage_features: tuple[Mapping[str, Any], ...] = field(repr=False)
    anchorage_metadata: Mapping[str, Any] = field(default_factory=dict, repr=False)
    provenance: Mapping[str, Any] = field(default_factory=dict)

    def analytics_label(self, stay: StayPoint) -> str:
        """``CANDIDATE_INFORMAL_WAITING_ZONE`` for clustered stays, else the W4-01 class."""
        if stay.stay_id in self.informal.assignments:
            return LABEL_CANDIDATE_INFORMAL_WAITING_ZONE
        return stay.classification

    def metrics_dict(self) -> dict[str, Any]:
        """Content of ``anchorage_metrics.json``."""
        extraction = self.extraction.summary_dict()
        return {
            "artifact": "w4_02_anchorage_metrics",
            "analytics_version": ANALYTICS_VERSION,
            "extractor_version": EXTRACTOR_VERSION,
            "adr": "ADR-012",
            "config": self.config.to_dict(),
            "provenance": dict(self.provenance),
            "extraction_summary": extraction,
            "designated_anchorages": {
                "summary": dict(self.designated_summary),
                "zones": [z.to_dict() for z in self.designated_zones],
            },
            "berth_exclusion_summary": dict(self.berth_exclusion),
            "candidate_informal_waiting_zones": {
                **self.informal.summary_dict(),
                "zones": [z.properties() for z in self.informal.zones],
                "caveat": INFORMAL_ZONE_CAVEAT,
            },
            "statistics_note": (
                "Dwell hours = duration_s / 3600 (elapsed, incl. bridged gaps). per_vessel sums "
                "one MMSI's stays in the zone. median/p90 use linear interpolation. "
                "Day-truncated and near-boundary stays are included, so their dwell is a lower "
                "bound."
            ),
        }


def build_anchorage_report(
    extraction: StayPointExtractionResult,
    anchorage_layer: AnchorageLayer,
    anchorage_document: Mapping[str, Any],
    config: AnchorageAnalyticsConfig | None = None,
    provenance: Mapping[str, Any] | None = None,
) -> AnchorageAnalyticsReport:
    """Aggregate an existing extraction (pure; no file I/O)."""
    cfg = config if config is not None else AnchorageAnalyticsConfig()
    features = anchorage_document.get("features")
    if not isinstance(features, list):
        raise ValueError("anchorage_document must be a GeoJSON FeatureCollection")
    stays = extraction.stay_points
    prov: dict[str, Any] = {
        "analytics_version": ANALYTICS_VERSION,
        "extractor_version": EXTRACTOR_VERSION,
        "input_parquet_sha256": extraction.input_parquet_sha256,
        "input_content_fingerprint_sha256": extraction.input_content_fingerprint_sha256,
        "anchorages_geojson_sha256": extraction.anchorages_geojson_sha256,
        "berth_geojson_sha256": extraction.berth_geojson_sha256,
        **dict(extraction.extra_provenance),
        **dict(provenance or {}),
    }
    return AnchorageAnalyticsReport(
        extraction=extraction,
        config=cfg,
        designated_zones=compute_designated_zone_metrics(stays, anchorage_layer),
        designated_summary=summarize_designated(stays),
        berth_exclusion=berth_exclusion_summary(stays),
        informal=cluster_informal_waiting_zones(stays, cfg),
        anchorage_features=tuple(features),
        anchorage_metadata=dict(anchorage_layer.metadata),
        provenance=prov,
    )


def _load_document(path: Path) -> tuple[dict[str, Any], str]:
    raw = path.read_bytes()
    document = json.loads(raw.decode("utf-8"))
    if not isinstance(document, dict):
        raise ValueError(f"{path} does not contain a JSON object")
    return document, hashlib.sha256(raw).hexdigest()


def run_anchorage_analytics(
    parquet_path: Path | str,
    anchorages_path: Path | str,
    berths_path: Path | str,
    config: AnchorageAnalyticsConfig | None = None,
    policy: QualityFilterPolicy | None = None,
    *,
    compute_fingerprint: bool = True,
) -> AnchorageAnalyticsReport:
    """Extract stay-points from canonical Parquet (read-only) and aggregate them (W4-02)."""
    cfg = config if config is not None else AnchorageAnalyticsConfig()
    anch_path, berth_path = Path(anchorages_path), Path(berths_path)
    for path in (anch_path, berth_path):
        if not path.is_file():
            raise FileNotFoundError(f"Reference GeoJSON does not exist: {path}")
    anchorage_document, anchorage_sha = _load_document(anch_path)
    anchorage_layer = AnchorageLayer.from_geojson(anchorage_document, source_sha256=anchorage_sha)
    berth_layer = BerthExclusionLayer.load(berth_path)
    extraction = extract_stay_points_from_parquet(
        parquet_path,
        berth_layer,
        anchorage_layer,
        cfg.stay_point_config,
        policy,
        compute_fingerprint=compute_fingerprint,
    )
    return build_anchorage_report(
        extraction,
        anchorage_layer,
        anchorage_document,
        cfg,
        provenance={
            "anchorages_path": anch_path.as_posix(),
            "berths_path": berth_path.as_posix(),
        },
    )


def _metadata(report: AnchorageAnalyticsReport, artifact: str, **extra: Any) -> dict[str, Any]:
    return {
        "artifact": artifact,
        "analytics_version": ANALYTICS_VERSION,
        "adr": "ADR-012",
        "config": report.config.to_dict(),
        "provenance": dict(report.provenance),
        **extra,
    }


def designated_anchorages_geojson(report: AnchorageAnalyticsReport) -> dict[str, Any]:
    """Reference anchorage features enriched with live utilization metrics."""
    by_zone = {m.zone_id: m for m in report.designated_zones}
    subzones = report.designated_summary["deep_draft_subzone_rollup"]
    overlays = report.designated_summary["special_anchorage_overlay_rollup"]
    features: list[dict[str, Any]] = []
    for feature in report.anchorage_features:
        properties = dict(feature.get("properties") or {})
        zone_id = properties.get("zone_id")
        metric = by_zone.get(zone_id) if isinstance(zone_id, str) else None
        if metric is not None:
            properties.update(
                metrics_role="primary_zone_totals",
                stay_count=metric.stay_count,
                unique_vessel_count=metric.unique_vessel_count,
                per_stay_dwell_hours=dict(metric.per_stay_dwell_hours),
                per_vessel_dwell_hours=dict(metric.per_vessel_dwell_hours),
                vessel_type_mix_by_mmsi=dict(metric.vessel_type_mix_by_mmsi),
                day_truncated_stays=metric.day_truncated_stays,
                near_boundary_stays=metric.near_boundary_stays,
            )
        else:
            # Deep-draft sub-zones: flags only, already counted in their primary zone.
            properties.update(
                metrics_role="flag_only_not_additive",
                stay_count=None,
                unique_vessel_count=None,
                per_stay_dwell_hours=None,
                per_vessel_dwell_hours=None,
                vessel_type_mix_by_mmsi=None,
            )
        flagged = subzones.get(zone_id) or overlays.get(zone_id)
        properties["flagged_stay_count"] = flagged["stay_count"] if flagged else 0
        properties["flagged_unique_vessel_count"] = flagged["unique_vessel_count"] if flagged else 0
        features.append(
            {"type": "Feature", "properties": properties, "geometry": feature.get("geometry")}
        )
    return {
        "type": "FeatureCollection",
        "metadata": _metadata(
            report,
            "w4_02_designated_anchorages",
            reference_anchorage_metadata=dict(report.anchorage_metadata),
            note=(
                "stay_count/unique_vessel_count are additive only for metrics_role "
                "'primary_zone_totals'. flagged_* counts are overlay/sub-zone flags on stays "
                "already counted in a primary zone."
            ),
        ),
        "features": features,
    }


def candidate_informal_zones_geojson(report: AnchorageAnalyticsReport) -> dict[str, Any]:
    """Candidate informal waiting zones as a GeoJSON FeatureCollection."""
    return {
        "type": "FeatureCollection",
        "metadata": _metadata(
            report,
            "w4_02_candidate_informal_waiting_zones",
            caveat=INFORMAL_ZONE_CAVEAT,
            clustering=report.informal.summary_dict(),
        ),
        "features": [
            {
                "type": "Feature",
                "id": zone.candidate_zone_id,
                "properties": zone.properties(),
                "geometry": dict(zone.geometry),
            }
            for zone in report.informal.zones
        ],
    }


def stay_points_geojson(report: AnchorageAnalyticsReport) -> dict[str, Any]:
    """Every extracted stay-point as a ``Point`` feature with stay and classification fields."""
    features: list[dict[str, Any]] = []
    for stay in report.extraction.stay_points:
        properties = stay.to_dict()
        properties["analytics_label"] = report.analytics_label(stay)
        properties["candidate_zone_id"] = report.informal.assignments.get(stay.stay_id)
        properties["dwell_hours"] = _stay_hours(stay)
        properties["vessel_type_category"] = vessel_type_category(stay.vessel_type)
        features.append(
            {
                "type": "Feature",
                "id": stay.stay_id,
                "properties": properties,
                "geometry": {
                    "type": "Point",
                    "coordinates": [stay.centroid_lon, stay.centroid_lat],
                },
            }
        )
    return {
        "type": "FeatureCollection",
        "metadata": _metadata(report, "w4_02_stay_points"),
        "features": features,
    }


def write_anchorage_outputs(
    report: AnchorageAnalyticsReport, output_dir: Path | str, *, overwrite: bool = False
) -> dict[str, Path]:
    """Write the four W4-02 artifacts; refuse to replace any existing one unless ``overwrite``.

    The existence check covers all files before anything is written, so a refused run leaves the
    directory untouched. JSON is strict (``allow_nan=False``).
    """
    out = Path(output_dir)
    paths = {name: out / name for name in OUTPUT_FILES}
    existing = sorted(str(p) for p in paths.values() if p.exists())
    if existing and not overwrite:
        raise FileExistsError(f"Output files already exist (pass overwrite=True): {existing}")
    documents: dict[str, Any] = {
        OUTPUT_METRICS: report.metrics_dict(),
        OUTPUT_DESIGNATED: designated_anchorages_geojson(report),
        OUTPUT_INFORMAL: candidate_informal_zones_geojson(report),
        OUTPUT_STAY_POINTS: stay_points_geojson(report),
    }
    serialized = {
        name: json.dumps(doc, indent=2, allow_nan=False) + "\n" for name, doc in documents.items()
    }
    out.mkdir(parents=True, exist_ok=True)
    for name, text in serialized.items():
        paths[name].write_text(text, encoding="utf-8")
    return paths


__all__ = [
    "ANALYTICS_VERSION",
    "DWELL_STAT_KEYS",
    "INFORMAL_ZONE_CAVEAT",
    "LABEL_CANDIDATE_INFORMAL_WAITING_ZONE",
    "OUTPUT_FILES",
    "VESSEL_TYPE_CATEGORIES",
    "AnchorageAnalyticsConfig",
    "AnchorageAnalyticsReport",
    "CandidateInformalZone",
    "DesignatedZoneMetrics",
    "InformalClusteringResult",
    "berth_exclusion_summary",
    "build_anchorage_report",
    "candidate_informal_zones_geojson",
    "cluster_informal_waiting_zones",
    "compute_designated_zone_metrics",
    "convex_hull_geometry",
    "designated_anchorages_geojson",
    "dwell_statistics",
    "run_anchorage_analytics",
    "stay_points_geojson",
    "summarize_designated",
    "vessel_type_category",
    "vessel_type_mix_by_mmsi",
    "write_anchorage_outputs",
]
