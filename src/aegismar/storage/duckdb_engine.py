"""In-process DuckDB analytical storage over canonical Parquet and validated GeoJSON layers (W5-01).

One :class:`AegisMarDuckDB` wraps one DuckDB connection (in-memory or file-backed) and exposes the
platform's analytical relations:

* ``ais_observations``: a *view* over the canonical cleaned AIS Parquet (``read_parquet``; no bulk
  copy). ``mmsi`` stays ``VARCHAR``, ``source_row`` is ``BIGINT``, ``timestamp_utc`` is
  ``TIMESTAMPTZ``. Every file's schema is checked against the canonical PyArrow schema first.
* ``stay_points``, ``designated_anchorages``, ``candidate_informal_zones``: typed tables built from
  the W4-02 GeoJSON artifacts after strict validation in Python (no ``NaN``/``Infinity``, valid
  geometry, required properties with the right types).
* ``cluster_assignments`` (view over the W2/W3 assignment Parquet, or a table from an Arrow table)
  and ``clusters`` (per-cluster summary table, precomputed at registration, that excludes
  ``NOISE_CLUSTER_ID``).
* ``vessel_anomalies``: incidents of the provisional ``vessel_anomaly_v1`` contract (ADR-010),
  validated on the consumer side by :func:`validate_vessel_anomaly_v1`. The layer is optional: with
  no file it is an empty table with the fixed schema. ``vessel_anomaly_observations`` unnests
  ``observation_source_rows`` for joins against ``ais_observations`` on ``(mmsi, source_row)``.

The contract constants below are a pinned copy of the Track B producer
(``feat/ml-05-anomaly-export``, ``aegismar.anomaly.export``). Track A does not import Track B code
(ADR-010); a unit test compares the pinned factor groups with ``aegismar.anomaly.rules``.

Nothing here downloads or loads DuckDB extensions at runtime (``autoinstall_known_extensions`` and
``autoload_known_extensions`` are off); only built-in readers are used. The session time zone is
``UTC``.
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from types import TracebackType
from typing import Any, Final, NoReturn, Self

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

from aegismar.clustering.export import get_cluster_assignments_arrow_schema
from aegismar.clustering.types import (
    NOISE_CLUSTER_ID,
    POINT_ROLE_BORDER,
    POINT_ROLE_CORE,
    POINT_ROLE_NOISE,
)
from aegismar.ingestion.schema import get_canonical_arrow_schema
from aegismar.staypoint.analytics import (
    DWELL_STAT_KEYS,
    LABEL_CANDIDATE_INFORMAL_WAITING_ZONE,
    OUTPUT_DESIGNATED,
    OUTPUT_INFORMAL,
    OUTPUT_STAY_POINTS,
    convex_hull_geometry,
)
from aegismar.staypoint.berth import (
    CLASS_ANCHORED_DESIGNATED,
    CLASS_BERTHED,
    CLASS_STATIONARY_UNDESIGNATED,
)

PathLike = str | Path
JsonSource = str | Path | Mapping[str, Any]
Check = Callable[[Any], bool]

ENGINE_VERSION: Final[str] = "duckdb-engine-v1.0"

# Relation names.
AIS_OBSERVATIONS: Final[str] = "ais_observations"
STAY_POINTS: Final[str] = "stay_points"
DESIGNATED_ANCHORAGES: Final[str] = "designated_anchorages"
CANDIDATE_INFORMAL_ZONES: Final[str] = "candidate_informal_zones"
CLUSTER_ASSIGNMENTS: Final[str] = "cluster_assignments"
CLUSTERS: Final[str] = "clusters"
VESSEL_ANOMALIES: Final[str] = "vessel_anomalies"
VESSEL_ANOMALY_OBSERVATIONS: Final[str] = "vessel_anomaly_observations"
LAYER_REGISTRY: Final[str] = "aegismar_layers"

METRICS_ROLE_PRIMARY: Final[str] = "primary_zone_totals"
METRICS_ROLE_FLAG_ONLY: Final[str] = "flag_only_not_additive"

# ------------------------------------------------------------------ vessel_anomaly_v1 (pinned copy)
ANOMALY_SCHEMA_VERSION: Final[str] = "vessel_anomaly_v1"
ANOMALY_MODEL_ID: Final[str] = "aegismar_r1_rules"
ANOMALY_SCORE_SEMANTICS: Final[str] = "relative_anomaly_index_non_probabilistic"
ANOMALY_MOTION_STATES: Final[frozenset[str]] = frozenset(
    {"moving", "stationary", "unknown", "mixed"}
)
#: R1 factor groups and their window features (ML-03 section 4.3, ML-02 section 8.1).
ANOMALY_FACTOR_GROUPS: Final[tuple[tuple[str, tuple[str, ...]], ...]] = (
    ("SPEED_DISCONTINUITY", ("max_abs_delta_sog_kt", "max_abs_accel_ms2")),
    ("SPEED_POSITION_INCONSISTENCY", ("max_speed_disparity_kt", "max_dr_error_ratio")),
    ("COURSE_CHANGE", ("max_abs_rot_deg_s",)),
    ("LATERAL_DRIFT", ("p90_lateral_drift_deg",)),
    ("HEADING_REVERSAL", ("reversal_share",)),
    ("REPORTING_GAP", ("max_gap_ratio", "max_unexplained_gap_s")),
    ("TRAJECTORY_SHAPE", ("tortuosity",)),
    ("STATIONARY_DISPLACEMENT", ("stationary_net_displacement_m",)),
)
ANOMALY_FACTOR_NAMES: Final[tuple[str, ...]] = tuple(name for name, _ in ANOMALY_FACTOR_GROUPS)
ANOMALY_FACTOR_SCORE_KEYS: Final[tuple[str, ...]] = tuple(
    f"{name.lower()}_score" for name in ANOMALY_FACTOR_NAMES
)
ANOMALY_OBSERVED_KEYS: Final[tuple[str, ...]] = tuple(
    f"observed_{col}" for _, cols in ANOMALY_FACTOR_GROUPS for col in cols
)
ANOMALY_PROPERTY_KEYS: Final[tuple[str, ...]] = (
    "schema_version",
    "incident_id",
    "mmsi",
    "vessel_name",
    "vessel_type",
    "transceiver_class",
    "start_timestamp_utc",
    "end_timestamp_utc",
    "observation_source_rows",
    "model_id",
    "model_version",
    "anomaly_score",
    "score_semantics",
    "primary_factor",
    "factor_contributions",
    "motion_state",
    "data_quality_context",
)
ANOMALY_QUALITY_KEYS: Final[tuple[str, ...]] = (
    "quality_flags_present",
    "missing_heading_count",
    "average_reporting_interval_s",
    "n_observations",
    "n_windows",
)
ANOMALY_METADATA_KEYS: Final[tuple[str, ...]] = (
    "experiment_id",
    "generated_utc",
    "day",
    "input",
    "model_id",
    "model_version",
    "freeze_commit",
    "incident_rule",
    "feature_spec",
    "git",
    "note",
)
_ISO_Z = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
_INCIDENT_ID = re.compile(r"^INC-\d{8}-\d{9}-\d{3,}$")
_MMSI = re.compile(r"^\d{9}$")

_STAY_CLASSES: Final[frozenset[str]] = frozenset(
    {CLASS_BERTHED, CLASS_ANCHORED_DESIGNATED, CLASS_STATIONARY_UNDESIGNATED}
)
_STAY_LABELS: Final[frozenset[str]] = _STAY_CLASSES | {LABEL_CANDIDATE_INFORMAL_WAITING_ZONE}
_POINT_ROLES: Final[tuple[str, ...]] = (POINT_ROLE_CORE, POINT_ROLE_BORDER, POINT_ROLE_NOISE)
_MAX_REPORTED_ERRORS: Final[int] = 20

# --------------------------------------------------------------------------------- Arrow schemas
_TS = pa.timestamp("us", tz="UTC")
_DWELL = pa.struct([(key, pa.float64()) for key in DWELL_STAT_KEYS])
_TYPE_MIX = pa.map_(pa.string(), pa.int64())

STAY_POINTS_SCHEMA: Final[Any] = pa.schema(
    [
        ("stay_id", pa.string()),
        ("mmsi", pa.string()),
        ("vessel_type", pa.int32()),
        ("vessel_type_category", pa.string()),
        ("start_ts_utc", _TS),
        ("end_ts_utc", _TS),
        ("duration_s", pa.float64()),
        ("dwell_hours", pa.float64()),
        ("max_internal_gap_s", pa.float64()),
        ("num_points", pa.int64()),
        ("centroid_lat", pa.float64()),
        ("centroid_lon", pa.float64()),
        ("max_anchor_displacement_m", pa.float64()),
        ("near_study_boundary", pa.bool_()),
        ("is_day_truncated", pa.bool_()),
        ("first_source_row", pa.int64()),
        ("last_source_row", pa.int64()),
        ("classification", pa.string()),
        ("analytics_label", pa.string()),
        ("candidate_zone_id", pa.string()),
        ("is_berthed", pa.bool_()),
        ("min_berth_distance_m", pa.float64()),
        ("nearest_berth_id", pa.string()),
        ("primary_anchorage_zone", pa.string()),
        ("special_anchorage_overlay", pa.string()),
        ("deep_draft_subzone", pa.string()),
        ("overlapping_anchorage_zone", pa.string()),
        ("all_matching_anchorages", pa.list_(pa.string())),
        ("berth_buffer_m", pa.float64()),
        ("properties_json", pa.string()),
        ("geometry_json", pa.string()),
    ]
)
DESIGNATED_ANCHORAGES_SCHEMA: Final[Any] = pa.schema(
    [
        ("zone_id", pa.string()),
        ("zone_name", pa.string()),
        ("cfr_section", pa.string()),
        ("zone_group", pa.string()),
        ("layer_role", pa.string()),
        ("primary_rank", pa.int32()),
        ("metrics_role", pa.string()),
        ("stay_count", pa.int64()),
        ("unique_vessel_count", pa.int64()),
        ("day_truncated_stays", pa.int64()),
        ("near_boundary_stays", pa.int64()),
        ("flagged_stay_count", pa.int64()),
        ("flagged_unique_vessel_count", pa.int64()),
        ("per_stay_dwell_hours", _DWELL),
        ("per_vessel_dwell_hours", _DWELL),
        ("vessel_type_mix_by_mmsi", _TYPE_MIX),
        ("properties_json", pa.string()),
        ("geometry_json", pa.string()),
    ]
)
CANDIDATE_INFORMAL_ZONES_SCHEMA: Final[Any] = pa.schema(
    [
        ("candidate_zone_id", pa.string()),
        ("label", pa.string()),
        ("stay_count", pa.int64()),
        ("unique_vessel_count", pa.int64()),
        ("centroid_lat", pa.float64()),
        ("centroid_lon", pa.float64()),
        ("day_truncated_stays", pa.int64()),
        ("near_boundary_stays", pa.int64()),
        ("stay_ids", pa.list_(pa.string())),
        ("caveat", pa.string()),
        ("per_stay_dwell_hours", _DWELL),
        ("per_vessel_dwell_hours", _DWELL),
        ("vessel_type_mix_by_mmsi", _TYPE_MIX),
        ("properties_json", pa.string()),
        ("geometry_json", pa.string()),
    ]
)
VESSEL_ANOMALIES_SCHEMA: Final[Any] = pa.schema(
    [
        ("schema_version", pa.string()),
        ("incident_id", pa.string()),
        ("mmsi", pa.string()),
        ("vessel_name", pa.string()),
        ("vessel_type", pa.int32()),
        ("transceiver_class", pa.string()),
        ("start_timestamp_utc", _TS),
        ("end_timestamp_utc", _TS),
        ("observation_source_rows", pa.list_(pa.int64())),
        ("model_id", pa.string()),
        ("model_version", pa.string()),
        ("anomaly_score", pa.float64()),
        ("score_semantics", pa.string()),
        ("primary_factor", pa.string()),
        ("motion_state", pa.string()),
        (
            "factor_contributions",
            pa.struct(
                [(k, pa.float64()) for k in ANOMALY_FACTOR_SCORE_KEYS + ANOMALY_OBSERVED_KEYS]
            ),
        ),
        ("n_observations", pa.int64()),
        ("n_windows", pa.int64()),
        ("missing_heading_count", pa.int64()),
        ("average_reporting_interval_s", pa.float64()),
        ("quality_flags_present", pa.list_(pa.string())),
        ("properties_json", pa.string()),
        ("geometry_json", pa.string()),
    ]
)


class ContractValidationError(ValueError):
    """A layer or contract payload failed validation (fail-closed). ``errors`` lists every issue."""

    def __init__(self, layer: str, errors: Sequence[str]) -> None:
        self.layer = layer
        self.errors = tuple(errors)
        shown = "; ".join(self.errors[:_MAX_REPORTED_ERRORS])
        more = len(self.errors) - _MAX_REPORTED_ERRORS
        suffix = f" (+{more} more)" if more > 0 else ""
        super().__init__(f"{layer}: {len(self.errors)} validation error(s): {shown}{suffix}")


# ------------------------------------------------------------------------------- JSON utilities
def _reject_constant(token: str) -> NoReturn:
    raise ValueError(f"non-finite JSON number {token!r} is not allowed (strict JSON)")


def load_strict_json(path: PathLike) -> Any:
    """Parse a UTF-8 JSON file; ``NaN``, ``Infinity`` and ``-Infinity`` raise ``ValueError``."""
    text = Path(path).read_text(encoding="utf-8")
    return json.loads(text, parse_constant=_reject_constant)


def _find_non_finite(obj: Any, where: str = "$") -> str | None:
    if isinstance(obj, float):
        return None if math.isfinite(obj) else where
    if isinstance(obj, Mapping):
        for key, value in obj.items():
            found = _find_non_finite(value, f"{where}.{key}")
            if found is not None:
                return found
    elif isinstance(obj, list | tuple):
        for idx, value in enumerate(obj):
            found = _find_non_finite(value, f"{where}[{idx}]")
            if found is not None:
                return found
    return None


def _load_collection(source: JsonSource, layer: str) -> tuple[dict[str, Any], str]:
    """Strictly parse a GeoJSON FeatureCollection from a path or an in-memory mapping."""
    if isinstance(source, Mapping):
        found = _find_non_finite(source)
        if found is not None:
            raise ContractValidationError(layer, [f"non-finite number at {found}"])
        try:  # deep copy through strict JSON (tuples become lists, like a file round trip)
            doc = json.loads(json.dumps(source, allow_nan=False), parse_constant=_reject_constant)
        except (TypeError, ValueError) as exc:
            raise ContractValidationError(layer, [f"not JSON-serializable: {exc}"]) from exc
        origin = "<mapping>"
    else:
        path = Path(source)
        if not path.is_file():
            raise FileNotFoundError(f"{layer}: GeoJSON file does not exist: {path}")
        try:
            doc = load_strict_json(path)
        except ValueError as exc:
            raise ContractValidationError(layer, [f"{path}: {exc}"]) from exc
        origin = str(path)
    if (
        not isinstance(doc, dict)
        or doc.get("type") != "FeatureCollection"
        or not isinstance(doc.get("features"), list)
    ):
        raise ContractValidationError(
            layer, ["top level must be a GeoJSON FeatureCollection with a 'features' list"]
        )
    return doc, origin


def _dumps(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, allow_nan=False, separators=(",", ":"))


def write_geojson(document: Mapping[str, Any], path: PathLike, *, overwrite: bool = False) -> Path:
    """Write a GeoJSON document as strict JSON; refuse to replace an existing file by default."""
    out = Path(path)
    if out.exists() and not overwrite:
        raise FileExistsError(f"Output file already exists (pass overwrite=True): {out}")
    text = json.dumps(document, indent=2, allow_nan=False) + "\n"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    return out


# ------------------------------------------------------------------------------ value checkers
def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value)


def _nonneg_int(value: Any) -> bool:
    return _is_int(value) and value >= 0


def _pos_int(value: Any) -> bool:
    return _is_int(value) and value >= 1


def _nonneg_number(value: Any) -> bool:
    return _is_number(value) and value >= 0


def _nonempty_str(value: Any) -> bool:
    return isinstance(value, str) and value != ""


def _is_bool(value: Any) -> bool:
    return isinstance(value, bool)


def _is_mmsi(value: Any) -> bool:
    return isinstance(value, str) and _MMSI.match(value) is not None


def _is_lat(value: Any) -> bool:
    return _is_number(value) and -90.0 <= value <= 90.0


def _is_lon(value: Any) -> bool:
    return _is_number(value) and -180.0 <= value <= 180.0


def _str_list(value: Any) -> bool:
    return isinstance(value, list) and all(isinstance(v, str) for v in value)


def _optional(check: Check) -> Check:
    def inner(value: Any) -> bool:
        return value is None or check(value)

    return inner


def _one_of(values: frozenset[str]) -> Check:
    def inner(value: Any) -> bool:
        return value in values

    return inner


def _dwell_stats(value: Any) -> bool:
    return (
        isinstance(value, dict)
        and set(value) == set(DWELL_STAT_KEYS)
        and all(v is None or _is_number(v) for v in value.values())
    )


def _type_mix(value: Any) -> bool:
    return isinstance(value, dict) and all(
        isinstance(k, str) and _nonneg_int(v) for k, v in value.items()
    )


def _parse_timestamp(value: Any) -> datetime | None:
    """Timezone-aware ISO 8601 string (``Z`` or offset) to a UTC datetime; else ``None``."""
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed.astimezone(UTC)


def _is_timestamp(value: Any) -> bool:
    return _parse_timestamp(value) is not None


def _check_fields(
    props: Mapping[str, Any], spec: Mapping[str, Check], where: str, errors: list[str]
) -> bool:
    missing = [key for key in spec if key not in props]
    if missing:
        errors.append(f"{where}: missing properties {missing}")
        return False
    bad = [key for key, check in spec.items() if not check(props[key])]
    if bad:
        errors.append(f"{where}: invalid values for {bad}")
        return False
    return True


# ---------------------------------------------------------------------------- geometry checks
def _position_ok(p: Any) -> bool:
    return isinstance(p, list) and len(p) == 2 and _is_lon(p[0]) and _is_lat(p[1])


def _line_ok(coords: Any) -> bool:
    return isinstance(coords, list) and len(coords) >= 2 and all(_position_ok(p) for p in coords)


def _ring_ok(ring: Any) -> bool:
    return (
        isinstance(ring, list)
        and len(ring) >= 4
        and all(_position_ok(p) for p in ring)
        and ring[0] == ring[-1]
    )


def _polygon_ok(coords: Any) -> bool:
    return isinstance(coords, list) and len(coords) >= 1 and all(_ring_ok(r) for r in coords)


def geometry_error(geometry: Any, allowed: frozenset[str]) -> str | None:
    """Why ``geometry`` is not a valid RFC 7946 geometry of an allowed type, else ``None``."""
    if not isinstance(geometry, dict):
        return "geometry must be an object"
    gtype = geometry.get("type")
    if gtype not in allowed:
        return f"geometry type {gtype!r} not allowed (expected one of {sorted(allowed)})"
    coords = geometry.get("coordinates")
    if gtype == "Point":
        ok = _position_ok(coords)
    elif gtype == "LineString":
        ok = _line_ok(coords)
    elif gtype == "Polygon":
        ok = _polygon_ok(coords)
    else:  # MultiPolygon
        ok = isinstance(coords, list) and len(coords) >= 1 and all(_polygon_ok(p) for p in coords)
    return None if ok else f"invalid {gtype} coordinates"


# ------------------------------------------------------------------------ vessel_anomaly_v1 check
def validate_vessel_anomaly_v1(collection: Any) -> list[str]:  # noqa: C901 - flat checklist
    """Consumer-side ``vessel_anomaly_v1`` validator; returns every violation (empty when valid).

    Mirrors the producer rules of ``feat/ml-05-anomaly-export`` and adds the checks the storage
    layer needs to build typed columns: required collection metadata keys, ``NaN``/``Infinity``
    anywhere, value types of the vessel and data-quality fields, and ``start <= end`` on parsed
    timestamps.
    """
    if not isinstance(collection, dict) or collection.get("type") != "FeatureCollection":
        return ["top level must be a GeoJSON FeatureCollection"]
    errors: list[str] = []
    found = _find_non_finite(collection)
    if found is not None:
        errors.append(f"non-finite number at {found}")
    if collection.get("schema_version") != ANOMALY_SCHEMA_VERSION:
        errors.append(f"schema_version must be {ANOMALY_SCHEMA_VERSION!r}")
    metadata = collection.get("metadata")
    if not isinstance(metadata, dict):
        errors.append("metadata must be an object")
    else:
        missing_meta = [k for k in ANOMALY_METADATA_KEYS if k not in metadata]
        if missing_meta:
            errors.append(f"metadata missing keys {missing_meta}")
    features = collection.get("features")
    if not isinstance(features, list):
        return [*errors, "features must be a list"]
    expected_contrib = set(ANOMALY_FACTOR_SCORE_KEYS + ANOMALY_OBSERVED_KEYS)
    seen: set[str] = set()
    for n, feat in enumerate(features):
        where = f"features[{n}]"
        if not isinstance(feat, dict) or feat.get("type") != "Feature":
            errors.append(f"{where}: must be a Feature")
            continue
        props = feat.get("properties")
        if not isinstance(props, dict):
            errors.append(f"{where}: properties must be an object")
            continue
        missing = [k for k in ANOMALY_PROPERTY_KEYS if k not in props]
        if missing:
            errors.append(f"{where}: missing properties {missing}")
            continue
        iid = props["incident_id"]
        if not isinstance(iid, str) or not _INCIDENT_ID.match(iid):
            errors.append(f"{where}: bad incident_id {iid!r}")
        elif iid in seen:
            errors.append(f"{where}: duplicate incident_id {iid}")
        else:
            seen.add(iid)
        if feat.get("id") != iid:
            errors.append(f"{where}: feature id must equal incident_id")
        if props["schema_version"] != ANOMALY_SCHEMA_VERSION:
            errors.append(f"{where}: schema_version must be {ANOMALY_SCHEMA_VERSION!r}")
        if not _is_mmsi(props["mmsi"]):
            errors.append(f"{where}: mmsi must be a 9-digit string")
        if not _optional(_nonempty_str)(props["vessel_name"]):
            errors.append(f"{where}: vessel_name must be a string or null")
        if not _optional(_is_int)(props["vessel_type"]):
            errors.append(f"{where}: vessel_type must be an integer or null")
        if not _optional(_nonempty_str)(props["transceiver_class"]):
            errors.append(f"{where}: transceiver_class must be a string or null")
        stamps: list[datetime] = []
        for key in ("start_timestamp_utc", "end_timestamp_utc"):
            value = props[key]
            parsed = _parse_timestamp(value) if isinstance(value, str) else None
            if parsed is None or not _ISO_Z.match(value):
                errors.append(f"{where}: {key} must be ISO 8601 UTC with Z")
            else:
                stamps.append(parsed)
        if len(stamps) == 2 and stamps[0] > stamps[1]:
            errors.append(f"{where}: start after end")
        rows = props["observation_source_rows"]
        rows_ok = isinstance(rows, list) and len(rows) > 0 and all(_is_int(r) for r in rows)
        if not rows_ok:
            errors.append(f"{where}: observation_source_rows must be a non-empty integer list")
        if props["model_id"] != ANOMALY_MODEL_ID or not _nonempty_str(props["model_version"]):
            errors.append(f"{where}: model_id/model_version invalid")
        score = props["anomaly_score"]
        if not (_is_number(score) and 0.0 <= score <= 1.0):
            errors.append(f"{where}: anomaly_score must be a number in [0, 1]")
        if props["score_semantics"] != ANOMALY_SCORE_SEMANTICS:
            errors.append(f"{where}: score_semantics must be {ANOMALY_SCORE_SEMANTICS!r}")
        primary = props["primary_factor"]
        if primary not in ANOMALY_FACTOR_NAMES:
            errors.append(f"{where}: primary_factor must be one of the R1 factor groups")
        contrib = props["factor_contributions"]
        if not isinstance(contrib, dict) or set(contrib) != expected_contrib:
            errors.append(f"{where}: factor_contributions keys invalid")
        else:
            for key, val in contrib.items():
                if val is not None and not _is_number(val):
                    errors.append(f"{where}: factor_contributions.{key} must be a number or null")
                elif key.endswith("_score") and val is not None and not 0.0 <= val <= 1.0:
                    errors.append(f"{where}: factor_contributions.{key} outside [0, 1]")
            if primary in ANOMALY_FACTOR_NAMES and contrib.get(f"{primary.lower()}_score") is None:
                errors.append(f"{where}: primary factor has no score")
        if props["motion_state"] not in ANOMALY_MOTION_STATES:
            errors.append(f"{where}: motion_state invalid")
        dq = props["data_quality_context"]
        if not isinstance(dq, dict) or set(dq) != set(ANOMALY_QUALITY_KEYS):
            errors.append(f"{where}: data_quality_context keys invalid")
        else:
            if rows_ok and dq["n_observations"] != len(rows):
                errors.append(f"{where}: n_observations does not match observation_source_rows")
            if not _pos_int(dq["n_windows"]):
                errors.append(f"{where}: n_windows must be a positive integer")
            if not _nonneg_int(dq["missing_heading_count"]):
                errors.append(f"{where}: missing_heading_count must be a non-negative integer")
            if not _optional(_nonneg_number)(dq["average_reporting_interval_s"]):
                errors.append(f"{where}: average_reporting_interval_s must be >= 0 or null")
            if not _str_list(dq["quality_flags_present"]):
                errors.append(f"{where}: quality_flags_present must be a list of strings")
        geom_problem = geometry_error(feat.get("geometry"), frozenset({"Point", "LineString"}))
        if geom_problem is not None:
            errors.append(f"{where}: {geom_problem}")
    return errors


# --------------------------------------------------------------------- W4-02 layer field specs
_STAY_POINT_SPEC: Final[Mapping[str, Check]] = {
    "stay_id": _nonempty_str,
    "mmsi": _is_mmsi,
    "vessel_type": _optional(_is_int),
    "vessel_type_category": _nonempty_str,
    "start_ts_utc": _is_timestamp,
    "end_ts_utc": _is_timestamp,
    "duration_s": _nonneg_number,
    "dwell_hours": _nonneg_number,
    "max_internal_gap_s": _nonneg_number,
    "num_points": _pos_int,
    "centroid_lat": _is_lat,
    "centroid_lon": _is_lon,
    "max_anchor_displacement_m": _nonneg_number,
    "near_study_boundary": _is_bool,
    "is_day_truncated": _is_bool,
    "first_source_row": _is_int,
    "last_source_row": _is_int,
    "classification": _one_of(_STAY_CLASSES),
    "analytics_label": _one_of(_STAY_LABELS),
    "candidate_zone_id": _optional(_nonempty_str),
    "is_berthed": _is_bool,
    "min_berth_distance_m": _optional(_nonneg_number),
    "nearest_berth_id": _optional(_nonempty_str),
    "primary_anchorage_zone": _optional(_nonempty_str),
    "special_anchorage_overlay": _optional(_nonempty_str),
    "deep_draft_subzone": _optional(_nonempty_str),
    "overlapping_anchorage_zone": _optional(_nonempty_str),
    "all_matching_anchorages": _str_list,
    "berth_buffer_m": _nonneg_number,
}
_DESIGNATED_COMMON_SPEC: Final[Mapping[str, Check]] = {
    "zone_id": _nonempty_str,
    "zone_name": _nonempty_str,
    "cfr_section": _nonempty_str,
    "zone_group": _nonempty_str,
    "layer_role": _nonempty_str,
    "primary_rank": _optional(_is_int),
    "metrics_role": _one_of(frozenset({METRICS_ROLE_PRIMARY, METRICS_ROLE_FLAG_ONLY})),
    "flagged_stay_count": _nonneg_int,
    "flagged_unique_vessel_count": _nonneg_int,
}
_DESIGNATED_PRIMARY_SPEC: Final[Mapping[str, Check]] = {
    "stay_count": _nonneg_int,
    "unique_vessel_count": _nonneg_int,
    "per_stay_dwell_hours": _dwell_stats,
    "per_vessel_dwell_hours": _dwell_stats,
    "vessel_type_mix_by_mmsi": _type_mix,
    "day_truncated_stays": _nonneg_int,
    "near_boundary_stays": _nonneg_int,
}


def _is_none(value: Any) -> bool:
    return value is None


_IS_NONE: Final[Check] = _is_none
_DESIGNATED_FLAG_ONLY_SPEC: Final[Mapping[str, Check]] = {
    "stay_count": _IS_NONE,
    "unique_vessel_count": _IS_NONE,
    "per_stay_dwell_hours": _IS_NONE,
    "per_vessel_dwell_hours": _IS_NONE,
    "vessel_type_mix_by_mmsi": _IS_NONE,
}
_INFORMAL_SPEC: Final[Mapping[str, Check]] = {
    "candidate_zone_id": _nonempty_str,
    "label": _one_of(frozenset({LABEL_CANDIDATE_INFORMAL_WAITING_ZONE})),
    "stay_count": _pos_int,
    "unique_vessel_count": _pos_int,
    "per_stay_dwell_hours": _dwell_stats,
    "per_vessel_dwell_hours": _dwell_stats,
    "vessel_type_mix_by_mmsi": _type_mix,
    "centroid_lat": _is_lat,
    "centroid_lon": _is_lon,
    "day_truncated_stays": _nonneg_int,
    "near_boundary_stays": _nonneg_int,
    "stay_ids": _str_list,
    "caveat": _nonempty_str,
}


def _features(doc: Mapping[str, Any], errors: list[str]) -> list[tuple[int, dict[str, Any]]]:
    """``(index, feature)`` for every well-formed Feature with a properties object."""
    good: list[tuple[int, dict[str, Any]]] = []
    for n, feat in enumerate(doc["features"]):
        if not isinstance(feat, dict) or feat.get("type") != "Feature":
            errors.append(f"features[{n}]: must be a Feature")
        elif not isinstance(feat.get("properties"), dict):
            errors.append(f"features[{n}]: properties must be an object")
        else:
            good.append((n, feat))
    return good


def _stay_point_rows(doc: Mapping[str, Any]) -> list[dict[str, Any]]:
    errors: list[str] = []
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for n, feat in _features(doc, errors):
        where = f"features[{n}]"
        props = feat["properties"]
        problem = geometry_error(feat.get("geometry"), frozenset({"Point"}))
        if problem is not None:
            errors.append(f"{where}: {problem}")
        if not _check_fields(props, _STAY_POINT_SPEC, where, errors):
            continue
        stay_id = props["stay_id"]
        if stay_id in seen:
            errors.append(f"{where}: duplicate stay_id {stay_id}")
        seen.add(stay_id)
        if feat.get("id") is not None and feat.get("id") != stay_id:
            errors.append(f"{where}: feature id must equal stay_id")
        start = _parse_timestamp(props["start_ts_utc"])
        end = _parse_timestamp(props["end_ts_utc"])
        if start is not None and end is not None and start > end:
            errors.append(f"{where}: start_ts_utc after end_ts_utc")
        is_candidate = props["analytics_label"] == LABEL_CANDIDATE_INFORMAL_WAITING_ZONE
        if is_candidate != (props["candidate_zone_id"] is not None):
            errors.append(
                f"{where}: candidate_zone_id must be set iff analytics_label is candidate"
            )
        row = {key: props[key] for key in _STAY_POINT_SPEC}
        row["start_ts_utc"] = start
        row["end_ts_utc"] = end
        row["properties_json"] = _dumps(props)
        row["geometry_json"] = _dumps(feat.get("geometry"))
        rows.append(row)
    if errors:
        raise ContractValidationError(STAY_POINTS, errors)
    return rows


def _map_items(value: Mapping[str, int] | None) -> list[tuple[str, int]] | None:
    return None if value is None else sorted(value.items())


def _designated_rows(doc: Mapping[str, Any]) -> list[dict[str, Any]]:
    errors: list[str] = []
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for n, feat in _features(doc, errors):
        where = f"features[{n}]"
        props = feat["properties"]
        problem = geometry_error(feat.get("geometry"), frozenset({"Polygon", "MultiPolygon"}))
        if problem is not None:
            errors.append(f"{where}: {problem}")
        if not _check_fields(props, _DESIGNATED_COMMON_SPEC, where, errors):
            continue
        primary = props["metrics_role"] == METRICS_ROLE_PRIMARY
        spec = _DESIGNATED_PRIMARY_SPEC if primary else _DESIGNATED_FLAG_ONLY_SPEC
        if not _check_fields(props, spec, f"{where} ({props['metrics_role']})", errors):
            continue
        zone_id = props["zone_id"]
        if zone_id in seen:
            errors.append(f"{where}: duplicate zone_id {zone_id}")
        seen.add(zone_id)
        row = {key: props.get(key) for key in DESIGNATED_ANCHORAGES_SCHEMA.names}
        row["vessel_type_mix_by_mmsi"] = _map_items(props["vessel_type_mix_by_mmsi"])
        row["properties_json"] = _dumps(props)
        row["geometry_json"] = _dumps(feat.get("geometry"))
        rows.append(row)
    if errors:
        raise ContractValidationError(DESIGNATED_ANCHORAGES, errors)
    return rows


def _informal_rows(doc: Mapping[str, Any]) -> list[dict[str, Any]]:
    errors: list[str] = []
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for n, feat in _features(doc, errors):
        where = f"features[{n}]"
        props = feat["properties"]
        problem = geometry_error(
            feat.get("geometry"), frozenset({"Point", "LineString", "Polygon"})
        )
        if problem is not None:
            errors.append(f"{where}: {problem}")
        if not _check_fields(props, _INFORMAL_SPEC, where, errors):
            continue
        zone_id = props["candidate_zone_id"]
        if zone_id in seen:
            errors.append(f"{where}: duplicate candidate_zone_id {zone_id}")
        seen.add(zone_id)
        if feat.get("id") is not None and feat.get("id") != zone_id:
            errors.append(f"{where}: feature id must equal candidate_zone_id")
        if len(props["stay_ids"]) != props["stay_count"]:
            errors.append(f"{where}: stay_ids length does not match stay_count")
        row = {key: props[key] for key in _INFORMAL_SPEC}
        row["vessel_type_mix_by_mmsi"] = _map_items(props["vessel_type_mix_by_mmsi"])
        row["properties_json"] = _dumps(props)
        row["geometry_json"] = _dumps(feat.get("geometry"))
        rows.append(row)
    if errors:
        raise ContractValidationError(CANDIDATE_INFORMAL_ZONES, errors)
    return rows


_ANOMALY_SCALARS: Final[frozenset[str]] = frozenset(
    {
        "schema_version",
        "incident_id",
        "mmsi",
        "vessel_name",
        "vessel_type",
        "transceiver_class",
        "model_id",
        "model_version",
        "anomaly_score",
        "score_semantics",
        "primary_factor",
        "motion_state",
    }
)


def _anomaly_rows(doc: Mapping[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for feat in doc["features"]:
        props = feat["properties"]
        dq = props["data_quality_context"]
        rows.append(
            {
                **{key: props[key] for key in ANOMALY_PROPERTY_KEYS if key in _ANOMALY_SCALARS},
                "start_timestamp_utc": _parse_timestamp(props["start_timestamp_utc"]),
                "end_timestamp_utc": _parse_timestamp(props["end_timestamp_utc"]),
                "observation_source_rows": list(props["observation_source_rows"]),
                "factor_contributions": dict(props["factor_contributions"]),
                **{key: dq[key] for key in ANOMALY_QUALITY_KEYS},
                "properties_json": _dumps(props),
                "geometry_json": _dumps(feat["geometry"]),
            }
        )
    return rows


# ------------------------------------------------------------------------------ Parquet checks
def _types_match(actual: Any, expected: Any) -> bool:
    if pa.types.is_list(actual) and pa.types.is_list(expected):
        return bool(_types_match(actual.value_type, expected.value_type))
    return bool(actual.equals(expected))


def _check_parquet_schema(path: Path, expected: Any, label: str) -> None:
    actual = pq.read_schema(path)
    problems: list[str] = []
    for field in expected:
        idx = actual.get_field_index(field.name)
        if idx < 0:
            problems.append(f"missing column {field.name!r}")
        elif not _types_match(actual.field(idx).type, field.type):
            problems.append(
                f"column {field.name!r} has type {actual.field(idx).type}, expected {field.type}"
            )
    if problems:
        raise ContractValidationError(f"{label} Parquet {path}", problems)


def _resolve_files(paths: PathLike | Sequence[PathLike]) -> list[Path]:
    items = [paths] if isinstance(paths, str | Path) else list(paths)
    if not items:
        raise ValueError("at least one Parquet path is required")
    files = [Path(p).resolve() for p in items]
    for f in files:
        if not f.is_file():
            raise FileNotFoundError(f"Parquet file does not exist: {f}")
    return files


def _sql_str(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def _sql_file_list(files: Sequence[Path]) -> str:
    return "[" + ", ".join(_sql_str(f.as_posix()) for f in files) + "]"


def _iso(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.astimezone(UTC).isoformat()
    return str(value)


_DUCKDB_TYPES: Final[Mapping[str, str]] = {
    "source_row": "BIGINT",
    "mmsi": "VARCHAR",
    "timestamp_utc": "TIMESTAMPTZ",
}


def _projection(names: Sequence[str]) -> str:
    """Column list with explicit casts that pin the platform's key types."""
    return ", ".join(
        f'CAST("{n}" AS {_DUCKDB_TYPES[n]}) AS "{n}"' if n in _DUCKDB_TYPES else f'"{n}"'
        for n in names
    )


# ------------------------------------------------------------------------------------- engine
class AegisMarDuckDB:
    """In-process DuckDB analytical store for AegisMar layers (see module docstring).

    ``database`` is ``None`` or ``":memory:"`` for an in-memory store, or a file path. With
    ``read_only=True`` (file-backed only) the registration methods refuse to run and only queries
    and GeoJSON builders are available.
    """

    def __init__(self, database: PathLike | None = None, *, read_only: bool = False) -> None:
        target = ":memory:" if database is None else str(database)
        if read_only and target == ":memory:":
            raise ValueError("read_only requires a file-backed database")
        self.database = target
        self.read_only = read_only
        self._con: duckdb.DuckDBPyConnection | None = duckdb.connect(
            target,
            read_only=read_only,
            config={"autoinstall_known_extensions": False, "autoload_known_extensions": False},
        )
        self._con.execute("SET TimeZone = 'UTC'")
        if not read_only:
            self._con.execute(
                f'CREATE TABLE IF NOT EXISTS "{LAYER_REGISTRY}" (layer VARCHAR PRIMARY KEY, '
                "source VARCHAR, row_count BIGINT, metadata_json VARCHAR, "
                "registered_utc TIMESTAMPTZ)"
            )

    # -------------------------------------------------------------------------- lifecycle
    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    @property
    def closed(self) -> bool:
        return self._con is None

    def close(self) -> None:
        """Close the connection (idempotent)."""
        if self._con is not None:
            self._con.close()
            self._con = None

    @property
    def connection(self) -> duckdb.DuckDBPyConnection:
        if self._con is None:
            raise RuntimeError("AegisMarDuckDB connection is closed")
        return self._con

    # ----------------------------------------------------------------------------- helpers
    def query(self, sql: str, params: Sequence[Any] | None = None) -> list[dict[str, Any]]:
        """Run SQL and return rows as dictionaries (analyst/test helper; not for HTTP input)."""
        cur = (
            self.connection.execute(sql, params)
            if params is not None
            else self.connection.execute(sql)
        )
        columns = [d[0] for d in (cur.description or [])]
        return [dict(zip(columns, row, strict=True)) for row in cur.fetchall()]

    def _scalar(self, sql: str, params: Sequence[Any] | None = None) -> Any:
        rows = self.query(sql, params)
        return next(iter(rows[0].values())) if rows else None

    def has_relation(self, name: str) -> bool:
        """Whether a table or view called ``name`` exists in the main schema."""
        count = self._scalar(
            "SELECT (SELECT COUNT(*) FROM duckdb_tables() WHERE schema_name = 'main' AND "
            "table_name = ?) + (SELECT COUNT(*) FROM duckdb_views() WHERE schema_name = 'main' "
            "AND NOT internal AND view_name = ?)",
            [name, name],
        )
        return bool(count)

    def column_types(self, relation: str) -> dict[str, str]:
        """``column -> DuckDB type`` of a registered relation."""
        self._require(relation)
        return {r["column_name"]: r["column_type"] for r in self.query(f'DESCRIBE "{relation}"')}

    def row_count(self, relation: str) -> int:
        self._require(relation)
        return int(self._scalar(f'SELECT COUNT(*) FROM "{relation}"'))

    def _require(self, *names: str) -> None:
        for name in names:
            if not self.has_relation(name):
                raise LookupError(f"relation {name!r} is not registered")

    def _require_writable(self) -> None:
        if self.read_only:
            raise PermissionError("database was opened read_only; layers cannot be registered")

    def _drop_relation(self, name: str) -> None:
        kinds = self.query(
            "SELECT 'TABLE' AS kind FROM duckdb_tables() WHERE schema_name = 'main' AND "
            "table_name = ? UNION ALL SELECT 'VIEW' FROM duckdb_views() WHERE schema_name = "
            "'main' AND NOT internal AND view_name = ?",
            [name, name],
        )
        for row in kinds:
            self.connection.execute(f'DROP {row["kind"]} IF EXISTS "{name}"')

    def _replace_with_arrow(self, name: str, table: Any, projection: str = "*") -> None:
        self._drop_relation(name)
        temp = f"__aegismar_arrow_{name}"
        self.connection.register(temp, table)
        try:
            self.connection.execute(f'CREATE TABLE "{name}" AS SELECT {projection} FROM "{temp}"')
        finally:
            self.connection.unregister(temp)

    def _record_layer(self, layer: str, source: str, metadata: Mapping[str, Any] | None) -> None:
        self.connection.execute(
            f'INSERT OR REPLACE INTO "{LAYER_REGISTRY}" VALUES (?, ?, ?, ?, ?)',
            [
                layer,
                source,
                self.row_count(layer),
                None if metadata is None else _dumps(metadata),
                datetime.now(UTC),
            ],
        )

    def layers(self) -> list[dict[str, Any]]:
        """Registered layers with source, row count and registration time."""
        if not self.has_relation(LAYER_REGISTRY):
            return []
        return [
            {**r, "registered_utc": _iso(r["registered_utc"])}
            for r in self.query(
                f'SELECT layer, source, row_count, registered_utc FROM "{LAYER_REGISTRY}" '
                "ORDER BY layer"
            )
        ]

    def layer_metadata(self, layer: str) -> dict[str, Any] | None:
        """The source collection's ``metadata`` object recorded when ``layer`` was registered."""
        if not self.has_relation(LAYER_REGISTRY):
            return None
        rows = self.query(f'SELECT metadata_json FROM "{LAYER_REGISTRY}" WHERE layer = ?', [layer])
        if not rows or rows[0]["metadata_json"] is None:
            return None
        value = json.loads(rows[0]["metadata_json"])
        return value if isinstance(value, dict) else None

    # ------------------------------------------------------------------------ registration
    def register_ais_parquet(self, paths: PathLike | Sequence[PathLike]) -> int:
        """Create the ``ais_observations`` view over canonical cleaned Parquet; return its rows.

        Each file must contain every canonical column with the canonical type (ADR-003/011), so
        ``mmsi`` is never coerced from an integer (leading zeros) and ``timestamp_utc`` is never a
        naive timestamp. The view reads the files in place (no bulk copy).
        """
        self._require_writable()
        files = _resolve_files(paths)
        canonical = get_canonical_arrow_schema()
        for f in files:
            _check_parquet_schema(f, canonical, "canonical AIS")
        self._drop_relation(AIS_OBSERVATIONS)
        self.connection.execute(
            f'CREATE VIEW "{AIS_OBSERVATIONS}" AS SELECT {_projection(canonical.names)} '
            f"FROM read_parquet({_sql_file_list(files)})"
        )
        self._record_layer(AIS_OBSERVATIONS, ";".join(f.as_posix() for f in files), None)
        return self.row_count(AIS_OBSERVATIONS)

    def register_cluster_assignments(self, source: PathLike | Sequence[PathLike] | Any) -> int:
        """Register W2/W3 cluster assignments (Parquet files, or a PyArrow table); return rows.

        Also precomputes the ``clusters`` table (one row per cluster, ``NOISE_CLUSTER_ID``
        excluded) so cluster queries do not re-aggregate every assignment.
        Rows must satisfy: ``point_role`` in core/border/noise, ``cluster_id == NOISE_CLUSTER_ID``
        exactly for noise, no other negative ids, finite in-range coordinates.
        """
        self._require_writable()
        schema = get_cluster_assignments_arrow_schema()
        projection = _projection(schema.names)
        if isinstance(source, pa.Table):
            problems = [
                f"column {f.name!r} missing or not {f.type}"
                for f in schema
                if f.name not in source.column_names
                or not _types_match(source.schema.field(f.name).type, f.type)
            ]
            if problems:
                raise ContractValidationError(CLUSTER_ASSIGNMENTS, problems)
            self._replace_with_arrow(CLUSTER_ASSIGNMENTS, source, projection)
            origin = "<arrow table>"
        else:
            files = _resolve_files(source)
            for f in files:
                _check_parquet_schema(f, schema, "cluster assignments")
            self._drop_relation(CLUSTER_ASSIGNMENTS)
            self.connection.execute(
                f'CREATE VIEW "{CLUSTER_ASSIGNMENTS}" AS SELECT {projection} '
                f"FROM read_parquet({_sql_file_list(files)})"
            )
            origin = ";".join(f.as_posix() for f in files)
        roles = ", ".join(_sql_str(r) for r in _POINT_ROLES)
        bad = self.query(
            f"""
            SELECT
              COUNT(*) FILTER (WHERE point_role IS NULL OR point_role NOT IN ({roles}))
                AS bad_role,
              COUNT(*) FILTER (WHERE (cluster_id = {NOISE_CLUSTER_ID})
                IS DISTINCT FROM (point_role = {_sql_str(POINT_ROLE_NOISE)})) AS noise_mismatch,
              COUNT(*) FILTER (WHERE cluster_id IS NULL OR cluster_id < {NOISE_CLUSTER_ID})
                AS bad_cluster_id,
              COUNT(*) FILTER (WHERE mmsi IS NULL OR timestamp_utc IS NULL OR source_row IS NULL
                OR latitude IS NULL OR longitude IS NULL OR isnan(latitude) OR isnan(longitude)
                OR latitude NOT BETWEEN -90 AND 90 OR longitude NOT BETWEEN -180 AND 180)
                AS bad_point
            FROM "{CLUSTER_ASSIGNMENTS}"
            """
        )[0]
        problems = [f"{count} rows with {name}" for name, count in bad.items() if count]
        if problems:
            self._drop_relation(CLUSTER_ASSIGNMENTS)
            raise ContractValidationError(CLUSTER_ASSIGNMENTS, problems)
        self._drop_relation(CLUSTERS)
        self.connection.execute(
            f"""
            CREATE TABLE "{CLUSTERS}" AS
            SELECT
              cluster_id,
              COUNT(*) AS point_count,
              COUNT(*) FILTER (WHERE point_role = {_sql_str(POINT_ROLE_CORE)}) AS core_point_count,
              COUNT(*) FILTER (WHERE point_role = {_sql_str(POINT_ROLE_BORDER)})
                AS border_point_count,
              COUNT(DISTINCT mmsi) AS unique_vessel_count,
              MIN(timestamp_utc) AS start_ts_utc,
              MAX(timestamp_utc) AS end_ts_utc,
              degrees(atan2(
                AVG(sin(radians(latitude))),
                sqrt(pow(AVG(cos(radians(latitude)) * cos(radians(longitude))), 2)
                   + pow(AVG(cos(radians(latitude)) * sin(radians(longitude))), 2))
              )) AS centroid_lat,
              degrees(atan2(
                AVG(cos(radians(latitude)) * sin(radians(longitude))),
                AVG(cos(radians(latitude)) * cos(radians(longitude)))
              )) AS centroid_lon,
              MIN(latitude) AS min_lat,
              MAX(latitude) AS max_lat,
              MIN(longitude) AS min_lon,
              MAX(longitude) AS max_lon
            FROM "{CLUSTER_ASSIGNMENTS}"
            WHERE cluster_id <> {NOISE_CLUSTER_ID}
            GROUP BY cluster_id
            """
        )
        self._record_layer(CLUSTER_ASSIGNMENTS, origin, None)
        return self.row_count(CLUSTER_ASSIGNMENTS)

    def _load_layer(
        self,
        layer: str,
        source: JsonSource,
        build_rows: Callable[[Mapping[str, Any]], list[dict[str, Any]]],
        schema: Any,
    ) -> int:
        self._require_writable()
        doc, origin = _load_collection(source, layer)
        rows = build_rows(doc)
        self._replace_with_arrow(layer, pa.Table.from_pylist(rows, schema=schema))
        metadata = doc.get("metadata")
        self._record_layer(layer, origin, metadata if isinstance(metadata, dict) else None)
        return len(rows)

    def load_stay_points(self, source: JsonSource) -> int:
        """Load W4-02 ``stay_points.geojson`` into the ``stay_points`` table; return row count."""
        return self._load_layer(STAY_POINTS, source, _stay_point_rows, STAY_POINTS_SCHEMA)

    def load_designated_anchorages(self, source: JsonSource) -> int:
        """Load W4-02 ``designated_anchorages.geojson`` (both ``metrics_role`` values)."""
        return self._load_layer(
            DESIGNATED_ANCHORAGES, source, _designated_rows, DESIGNATED_ANCHORAGES_SCHEMA
        )

    def load_candidate_informal_zones(self, source: JsonSource) -> int:
        """Load W4-02 ``candidate_informal_zones.geojson``."""
        return self._load_layer(
            CANDIDATE_INFORMAL_ZONES, source, _informal_rows, CANDIDATE_INFORMAL_ZONES_SCHEMA
        )

    def load_anchorage_outputs(self, directory: PathLike) -> dict[str, int]:
        """Load the three W4-02 GeoJSON artifacts from an ``aegismar anchorages`` output dir."""
        base = Path(directory)
        return {
            STAY_POINTS: self.load_stay_points(base / OUTPUT_STAY_POINTS),
            DESIGNATED_ANCHORAGES: self.load_designated_anchorages(base / OUTPUT_DESIGNATED),
            CANDIDATE_INFORMAL_ZONES: self.load_candidate_informal_zones(base / OUTPUT_INFORMAL),
        }

    def load_vessel_anomalies(self, source: JsonSource | None) -> int:
        """Load an optional ``vessel_anomaly_v1`` FeatureCollection; return the incident count.

        ``None`` or a path that does not exist registers an empty ``vessel_anomalies`` table with
        the fixed schema (the Track B export may not exist yet). Anything else is validated with
        :func:`validate_vessel_anomaly_v1` and rejected with :class:`ContractValidationError` (a
        ``ValueError``) on any violation, leaving no partial table behind.
        """
        self._require_writable()
        missing = source is None or (not isinstance(source, Mapping) and not Path(source).exists())
        if missing:
            rows: list[dict[str, Any]] = []
            origin = "<absent>" if source is None else f"<absent> {source}"
            metadata: dict[str, Any] | None = None
        else:
            assert source is not None
            doc, origin = _load_collection(source, VESSEL_ANOMALIES)
            errors = validate_vessel_anomaly_v1(doc)
            if errors:
                raise ContractValidationError(VESSEL_ANOMALIES, errors)
            rows = _anomaly_rows(doc)
            metadata = doc["metadata"]
        self._replace_with_arrow(
            VESSEL_ANOMALIES, pa.Table.from_pylist(rows, schema=VESSEL_ANOMALIES_SCHEMA)
        )
        self._drop_relation(VESSEL_ANOMALY_OBSERVATIONS)
        self.connection.execute(
            f'CREATE VIEW "{VESSEL_ANOMALY_OBSERVATIONS}" AS SELECT incident_id, mmsi, '
            "start_timestamp_utc, end_timestamp_utc, "
            f'UNNEST(observation_source_rows) AS source_row FROM "{VESSEL_ANOMALIES}"'
        )
        self._record_layer(VESSEL_ANOMALIES, origin, metadata)
        return len(rows)

    # --------------------------------------------------------------------- analytical queries
    def ais_summary(self) -> dict[str, Any]:
        """Row, vessel, time-span and quality-flag totals over ``ais_observations``."""
        self._require(AIS_OBSERVATIONS)
        row = self.query(
            f"""
            SELECT COUNT(*) AS row_count, COUNT(DISTINCT mmsi) AS unique_vessels,
                   MIN(timestamp_utc) AS first_timestamp_utc,
                   MAX(timestamp_utc) AS last_timestamp_utc,
                   COUNT(*) FILTER (WHERE len(quality_flags) > 0) AS flagged_rows
            FROM "{AIS_OBSERVATIONS}"
            """
        )[0]
        row["first_timestamp_utc"] = _iso(row["first_timestamp_utc"])
        row["last_timestamp_utc"] = _iso(row["last_timestamp_utc"])
        return row

    def vessel_activity(self, limit: int = 20) -> list[dict[str, Any]]:
        """The ``limit`` most-reporting vessels with ping counts, time span and mean SOG."""
        self._require(AIS_OBSERVATIONS)
        rows = self.query(
            f"""
            SELECT mmsi, COUNT(*) AS ping_count, MIN(timestamp_utc) AS first_timestamp_utc,
                   MAX(timestamp_utc) AS last_timestamp_utc, AVG(sog) AS mean_sog_knots
            FROM "{AIS_OBSERVATIONS}"
            GROUP BY mmsi ORDER BY ping_count DESC, mmsi LIMIT ?
            """,
            [int(limit)],
        )
        for r in rows:
            r["first_timestamp_utc"] = _iso(r["first_timestamp_utc"])
            r["last_timestamp_utc"] = _iso(r["last_timestamp_utc"])
        return rows

    def stay_point_summary(self) -> dict[str, Any]:
        """Stay-point totals and per-classification / per-analytics-label breakdowns."""
        self._require(STAY_POINTS)
        totals = self.query(
            f"SELECT COUNT(*) AS stay_count, COUNT(DISTINCT mmsi) AS unique_vessels, "
            f'COALESCE(SUM(dwell_hours), 0.0) AS total_dwell_hours FROM "{STAY_POINTS}"'
        )[0]
        for column in ("classification", "analytics_label"):
            totals[f"by_{column}"] = {
                r["key"]: {"stay_count": r["n"], "unique_vessels": r["v"]}
                for r in self.query(
                    f"SELECT {column} AS key, COUNT(*) AS n, COUNT(DISTINCT mmsi) AS v "
                    f'FROM "{STAY_POINTS}" GROUP BY 1 ORDER BY 1'
                )
            }
        return totals

    def designated_anchorage_summary(self) -> dict[str, Any]:
        """Designated-zone utilization; additive totals use ``primary_zone_totals`` rows only.

        ``flag_only_not_additive`` features (deep-draft sub-zones, special overlays) describe
        stays already counted in a primary zone, so they are reported separately and never
        summed. ``unique_vessels_designated`` counts distinct MMSIs over stays (not a sum of
        per-zone uniques) and is ``None`` when ``stay_points`` is not loaded.
        """
        self._require(DESIGNATED_ANCHORAGES)
        primary = _sql_str(METRICS_ROLE_PRIMARY)
        flag_only = _sql_str(METRICS_ROLE_FLAG_ONLY)
        totals = self.query(
            f"""
            SELECT
              COUNT(*) FILTER (WHERE metrics_role = {primary}) AS primary_zone_count,
              COUNT(*) FILTER (WHERE metrics_role = {flag_only}) AS flag_only_zone_count,
              COALESCE(SUM(stay_count) FILTER (WHERE metrics_role = {primary}), 0)
                AS additive_stay_count,
              COALESCE(SUM(struct_extract(per_stay_dwell_hours, 'total'))
                FILTER (WHERE metrics_role = {primary}), 0.0) AS additive_dwell_hours
            FROM "{DESIGNATED_ANCHORAGES}"
            """
        )[0]
        totals["zones"] = self.query(
            f"""
            SELECT zone_id, zone_name, zone_group, primary_rank, stay_count, unique_vessel_count,
                   struct_extract(per_stay_dwell_hours, 'total') AS total_dwell_hours,
                   struct_extract(per_stay_dwell_hours, 'median') AS median_stay_dwell_hours,
                   flagged_stay_count
            FROM "{DESIGNATED_ANCHORAGES}" WHERE metrics_role = {primary}
            ORDER BY stay_count DESC, zone_id
            """
        )
        totals["flag_only_zones"] = self.query(
            f"""
            SELECT zone_id, zone_name, layer_role, flagged_stay_count, flagged_unique_vessel_count
            FROM "{DESIGNATED_ANCHORAGES}" WHERE metrics_role = {flag_only} ORDER BY zone_id
            """
        )
        if self.has_relation(STAY_POINTS):
            totals.update(
                self.query(
                    f"SELECT COUNT(*) AS designated_stays_in_stay_points, "
                    f'COUNT(DISTINCT mmsi) AS unique_vessels_designated FROM "{STAY_POINTS}" '
                    f"WHERE classification = {_sql_str(CLASS_ANCHORED_DESIGNATED)}"
                )[0]
            )
        else:
            totals["designated_stays_in_stay_points"] = None
            totals["unique_vessels_designated"] = None
        return totals

    def informal_zone_summary(self) -> dict[str, Any]:
        """Candidate informal waiting zones (unconfirmed) with stay and vessel counts."""
        self._require(CANDIDATE_INFORMAL_ZONES)
        zones = self.query(
            f"""
            SELECT candidate_zone_id, stay_count, unique_vessel_count, centroid_lat, centroid_lon,
                   struct_extract(per_stay_dwell_hours, 'total') AS total_dwell_hours
            FROM "{CANDIDATE_INFORMAL_ZONES}" ORDER BY stay_count DESC, candidate_zone_id
            """
        )
        return {
            "zone_count": len(zones),
            "stay_count": sum(int(z["stay_count"]) for z in zones),
            "zones": zones,
        }

    def cluster_summary(self, limit: int = 20) -> dict[str, Any]:
        """Cluster totals with noise reported separately, plus the ``limit`` largest clusters."""
        self._require(CLUSTER_ASSIGNMENTS, CLUSTERS)
        totals = self.query(
            f"""
            SELECT COUNT(*) AS total_points,
                   COUNT(*) FILTER (WHERE cluster_id = {NOISE_CLUSTER_ID}) AS noise_points,
                   COUNT(*) FILTER (WHERE cluster_id <> {NOISE_CLUSTER_ID}) AS clustered_points,
                   COUNT(DISTINCT cluster_id) FILTER (WHERE cluster_id <> {NOISE_CLUSTER_ID})
                     AS cluster_count
            FROM "{CLUSTER_ASSIGNMENTS}"
            """
        )[0]
        largest = self.query(
            f'SELECT * FROM "{CLUSTERS}" ORDER BY point_count DESC, cluster_id LIMIT ?',
            [int(limit)],
        )
        for r in largest:
            r["start_ts_utc"] = _iso(r["start_ts_utc"])
            r["end_ts_utc"] = _iso(r["end_ts_utc"])
        totals["noise_cluster_id"] = NOISE_CLUSTER_ID
        totals["largest_clusters"] = largest
        return totals

    def anomaly_summary(self) -> dict[str, Any]:
        """Incident totals by primary factor and motion state (zeros when no export is loaded)."""
        self._require(VESSEL_ANOMALIES)
        totals = self.query(
            f"SELECT COUNT(*) AS incident_count, COUNT(DISTINCT mmsi) AS vessel_count, "
            f'MAX(anomaly_score) AS max_anomaly_score FROM "{VESSEL_ANOMALIES}"'
        )[0]
        for column in ("primary_factor", "motion_state", "model_version"):
            totals[f"by_{column}"] = {
                r["key"]: r["n"]
                for r in self.query(
                    f'SELECT {column} AS key, COUNT(*) AS n FROM "{VESSEL_ANOMALIES}" '
                    "GROUP BY 1 ORDER BY 1"
                )
            }
        totals["available"] = self.layer_metadata(VESSEL_ANOMALIES) is not None
        return totals

    def anomaly_observation_audit(self, limit: int = 50) -> dict[str, Any]:
        """Join unnested ``observation_source_rows`` to ``ais_observations`` on (mmsi, source_row).

        ``unmatched_rows`` have no observation with that ``(mmsi, source_row)``;
        ``out_of_span_rows`` match but fall outside the incident span widened by one second
        (``vessel_anomaly_v1`` timestamps are truncated to whole seconds).
        """
        self._require(VESSEL_ANOMALY_OBSERVATIONS, AIS_OBSERVATIONS)
        sql = f"""
            SELECT x.incident_id, x.mmsi, x.source_row, o.timestamp_utc,
                   o.source_row IS NOT NULL AS matched,
                   o.source_row IS NOT NULL AND (
                     o.timestamp_utc < x.start_timestamp_utc - INTERVAL 1 SECOND
                     OR o.timestamp_utc > x.end_timestamp_utc + INTERVAL 1 SECOND) AS out_of_span
            FROM "{VESSEL_ANOMALY_OBSERVATIONS}" x
            LEFT JOIN "{AIS_OBSERVATIONS}" o ON o.mmsi = x.mmsi AND o.source_row = x.source_row
        """
        totals = self.query(
            f"SELECT COUNT(*) AS exploded_rows, COUNT(*) FILTER (WHERE matched) AS matched_rows, "
            f"COUNT(*) FILTER (WHERE out_of_span) AS out_of_span_rows FROM ({sql})"
        )[0]
        totals["unmatched_rows"] = totals["exploded_rows"] - totals["matched_rows"]
        totals["unmatched_examples"] = self.query(
            f"SELECT incident_id, mmsi, source_row FROM ({sql}) WHERE NOT matched "
            "ORDER BY incident_id, source_row LIMIT ?",
            [int(limit)],
        )
        return totals

    def stay_point_observation_counts(self) -> list[dict[str, Any]]:
        """Per stay: ``num_points`` versus observations of that MMSI within [start, end].

        The join is ``(mmsi, timestamp_utc BETWEEN start_ts_utc AND end_ts_utc)`` on
        ``TIMESTAMPTZ`` values. ``observed_rows`` can exceed ``num_points`` because the
        extractor drops rows by quality flag before building stays.
        """
        self._require(STAY_POINTS, AIS_OBSERVATIONS)
        return self.query(
            f"""
            SELECT s.stay_id, s.mmsi, s.num_points, COUNT(o.source_row) AS observed_rows
            FROM "{STAY_POINTS}" s
            LEFT JOIN "{AIS_OBSERVATIONS}" o
              ON o.mmsi = s.mmsi AND o.timestamp_utc BETWEEN s.start_ts_utc AND s.end_ts_utc
            GROUP BY s.stay_id, s.mmsi, s.num_points ORDER BY s.stay_id
            """
        )

    # --------------------------------------------------------------------- GeoJSON builders
    def _stored_features(
        self, relation: str, id_column: str | None, where: str = "", params: Sequence[Any] = ()
    ) -> list[dict[str, Any]]:
        id_expr = f'"{id_column}"' if id_column else "NULL"
        order = f'"{id_column}"' if id_column else "properties_json"
        rows = self.query(
            f'SELECT {id_expr} AS fid, properties_json, geometry_json FROM "{relation}" '
            f"{where} ORDER BY {order}",
            list(params),
        )
        features: list[dict[str, Any]] = []
        for r in rows:
            feature: dict[str, Any] = {"type": "Feature"}
            if r["fid"] is not None:
                feature["id"] = r["fid"]
            feature["properties"] = json.loads(r["properties_json"])
            feature["geometry"] = json.loads(r["geometry_json"])
            features.append(feature)
        return features

    def _collection(
        self, layer: str, artifact: str, features: list[dict[str, Any]], **extra: Any
    ) -> dict[str, Any]:
        return {
            "type": "FeatureCollection",
            "metadata": {
                "artifact": artifact,
                "layer": layer,
                "engine_version": ENGINE_VERSION,
                "feature_count": len(features),
                "source_metadata": self.layer_metadata(layer),
                **extra,
            },
            "features": features,
        }

    def designated_anchorages_geojson(self) -> dict[str, Any]:
        """Designated anchorage polygons with their W4-02 metrics (all ``metrics_role`` values)."""
        self._require(DESIGNATED_ANCHORAGES)
        return self._collection(
            DESIGNATED_ANCHORAGES,
            "w5_01_designated_anchorages",
            self._stored_features(DESIGNATED_ANCHORAGES, "zone_id"),
            additive_metrics_role=METRICS_ROLE_PRIMARY,
        )

    def candidate_informal_zones_geojson(self) -> dict[str, Any]:
        """Candidate informal waiting zones (unconfirmed hypotheses)."""
        self._require(CANDIDATE_INFORMAL_ZONES)
        return self._collection(
            CANDIDATE_INFORMAL_ZONES,
            "w5_01_candidate_informal_zones",
            self._stored_features(CANDIDATE_INFORMAL_ZONES, "candidate_zone_id"),
        )

    def anchorages_geojson(self) -> dict[str, Any]:
        """Designated anchorages and candidate informal zones in one collection.

        Each feature gains a ``layer`` property (``designated_anchorage`` or
        ``candidate_informal_zone``); counts are additive only for ``primary_zone_totals``.
        """
        self._require(DESIGNATED_ANCHORAGES, CANDIDATE_INFORMAL_ZONES)
        features: list[dict[str, Any]] = []
        for relation, id_column, label in (
            (DESIGNATED_ANCHORAGES, "zone_id", "designated_anchorage"),
            (CANDIDATE_INFORMAL_ZONES, "candidate_zone_id", "candidate_informal_zone"),
        ):
            for feature in self._stored_features(relation, id_column):
                feature["properties"]["layer"] = label
                features.append(feature)
        return {
            "type": "FeatureCollection",
            "metadata": {
                "artifact": "w5_01_anchorages",
                "engine_version": ENGINE_VERSION,
                "feature_count": len(features),
                "additive_metrics_role": METRICS_ROLE_PRIMARY,
                "source_metadata": {
                    DESIGNATED_ANCHORAGES: self.layer_metadata(DESIGNATED_ANCHORAGES),
                    CANDIDATE_INFORMAL_ZONES: self.layer_metadata(CANDIDATE_INFORMAL_ZONES),
                },
            },
            "features": features,
        }

    def stay_points_geojson(self) -> dict[str, Any]:
        """Every stay-point as a ``Point`` feature (W4-02 properties)."""
        self._require(STAY_POINTS)
        return self._collection(
            STAY_POINTS, "w5_01_stay_points", self._stored_features(STAY_POINTS, "stay_id")
        )

    def clusters_geojson(self, *, hull: bool = True) -> dict[str, Any]:
        """One feature per cluster (noise excluded): convex hull of its points, or its centroid.

        The hull is planar in lon/lat (adequate for port-scale clusters) and degrades to a
        ``Point`` or ``LineString`` for one or two distinct positions.
        """
        self._require(CLUSTER_ASSIGNMENTS, CLUSTERS)
        summaries = self.query(f'SELECT * FROM "{CLUSTERS}" ORDER BY cluster_id')
        points: dict[int, list[tuple[float, float]]] = {}
        if hull:
            arrays = self.connection.execute(
                f'SELECT cluster_id, longitude, latitude FROM "{CLUSTER_ASSIGNMENTS}" '
                f"WHERE cluster_id <> {NOISE_CLUSTER_ID}"
            ).fetchnumpy()
            for cid, lon, lat in zip(
                arrays["cluster_id"].tolist(),
                arrays["longitude"].tolist(),
                arrays["latitude"].tolist(),
                strict=True,
            ):
                points.setdefault(int(cid), []).append((float(lon), float(lat)))
        features: list[dict[str, Any]] = []
        for s in summaries:
            cid = int(s["cluster_id"])
            geometry = (
                convex_hull_geometry(points[cid])
                if hull
                else {"type": "Point", "coordinates": [s["centroid_lon"], s["centroid_lat"]]}
            )
            features.append(
                {
                    "type": "Feature",
                    "id": cid,
                    "bbox": [s["min_lon"], s["min_lat"], s["max_lon"], s["max_lat"]],
                    "properties": {
                        "cluster_id": cid,
                        "point_count": s["point_count"],
                        "core_point_count": s["core_point_count"],
                        "border_point_count": s["border_point_count"],
                        "unique_vessel_count": s["unique_vessel_count"],
                        "start_ts_utc": _iso(s["start_ts_utc"]),
                        "end_ts_utc": _iso(s["end_ts_utc"]),
                        "centroid_lat": s["centroid_lat"],
                        "centroid_lon": s["centroid_lon"],
                    },
                    "geometry": geometry,
                }
            )
        totals = self.cluster_summary(limit=0)
        return self._collection(
            CLUSTER_ASSIGNMENTS,
            "w5_01_clusters",
            features,
            geometry_mode="convex_hull" if hull else "centroid",
            noise_cluster_id=NOISE_CLUSTER_ID,
            noise_points=totals["noise_points"],
            clustered_points=totals["clustered_points"],
            cluster_count=totals["cluster_count"],
        )

    def anomalies_geojson(
        self, *, min_score: float | None = None, mmsi: str | None = None
    ) -> dict[str, Any]:
        """``vessel_anomaly_v1`` FeatureCollection of the loaded incidents, optionally filtered.

        The output keeps the contract shape (top-level ``schema_version`` and the producer's
        ``metadata``) so it re-validates. With no export loaded it is an empty collection whose
        metadata says ``anomaly_layer_available: false``.
        """
        self._require(VESSEL_ANOMALIES)
        clauses: list[str] = []
        params: list[Any] = []
        if min_score is not None:
            clauses.append("anomaly_score >= ?")
            params.append(float(min_score))
        if mmsi is not None:
            clauses.append("mmsi = ?")
            params.append(str(mmsi))
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        features = self._stored_features(VESSEL_ANOMALIES, "incident_id", where, params)
        source_metadata = self.layer_metadata(VESSEL_ANOMALIES)
        metadata: dict[str, Any] = dict(source_metadata) if source_metadata else {}
        metadata["anomaly_layer_available"] = source_metadata is not None
        metadata["served_by"] = {
            "engine_version": ENGINE_VERSION,
            "filters": {"min_score": min_score, "mmsi": mmsi},
            "feature_count": len(features),
        }
        return {
            "type": "FeatureCollection",
            "schema_version": ANOMALY_SCHEMA_VERSION,
            "metadata": metadata,
            "features": features,
        }


__all__ = [
    "AIS_OBSERVATIONS",
    "ANOMALY_FACTOR_GROUPS",
    "ANOMALY_FACTOR_NAMES",
    "ANOMALY_FACTOR_SCORE_KEYS",
    "ANOMALY_METADATA_KEYS",
    "ANOMALY_MODEL_ID",
    "ANOMALY_OBSERVED_KEYS",
    "ANOMALY_PROPERTY_KEYS",
    "ANOMALY_QUALITY_KEYS",
    "ANOMALY_SCHEMA_VERSION",
    "ANOMALY_SCORE_SEMANTICS",
    "CANDIDATE_INFORMAL_ZONES",
    "CLUSTERS",
    "CLUSTER_ASSIGNMENTS",
    "DESIGNATED_ANCHORAGES",
    "ENGINE_VERSION",
    "METRICS_ROLE_FLAG_ONLY",
    "METRICS_ROLE_PRIMARY",
    "STAY_POINTS",
    "VESSEL_ANOMALIES",
    "VESSEL_ANOMALIES_SCHEMA",
    "VESSEL_ANOMALY_OBSERVATIONS",
    "AegisMarDuckDB",
    "ContractValidationError",
    "geometry_error",
    "load_strict_json",
    "validate_vessel_anomaly_v1",
    "write_geojson",
]
