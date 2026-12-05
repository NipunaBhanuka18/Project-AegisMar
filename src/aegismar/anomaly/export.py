"""Explainable incident export in the ``vessel_anomaly_v1`` GeoJSON contract (ML-05).

An *incident* is a run of R1-alerted windows of one vessel whose time spans overlap, merged with the
same rule ML-03 section 6.4 uses to count false-alarm incidents (a window starting at or after the
current incident's end opens a new incident). Each incident becomes one GeoJSON ``Feature``; one
dataset day becomes one ``FeatureCollection``.

Only the frozen R1 scorer and its frozen threshold are used; nothing is fitted here. Both track
leads agreed the contract on 2026-12-05 (ADR-010 section 9; reference page:
docs/03-research/vessel-anomaly-v1-contract.md).

Conventions (``vessel_anomaly_v1``):

* ``geometry``: ``LineString`` through the incident's observations in time order (``Point`` when the
  incident has a single distinct position). Coordinates are ``[longitude, latitude]`` (RFC 7946).
* ``start_timestamp_utc`` / ``end_timestamp_utc``: the span of the merged windows (ISO 8601, ``Z``).
* ``anomaly_score``: the highest R1 composite score in the incident, in [0, 1]. It is a relative
  anomaly index, **not** a probability (``score_semantics``).
* ``primary_factor``: the R1 factor group of the highest-scoring window (earliest on ties).
* ``factor_contributions``: per factor group, the highest group score in the incident (``*_score``,
  in [0, 1] or ``null``), and the physical window features behind them (``observed_*``, maximum over
  the incident's windows, in the units of ML-02 section 8.1, or ``null``).
* ``motion_state``: ``moving``, ``stationary`` or ``unknown`` if all windows agree, else ``mixed``.
* JSON never contains NaN or infinity; missing values are ``null``.
"""

from __future__ import annotations

import math
import re
from collections import defaultdict
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import Any

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
from numpy.typing import NDArray

from aegismar.anomaly.rules import FACTOR_GROUPS, FACTOR_NAMES

SCHEMA_VERSION = "vessel_anomaly_v1"
MODEL_ID = "aegismar_r1_rules"
SCORE_SEMANTICS = "relative_anomaly_index_non_probabilistic"
MOTION_STATES: frozenset[str] = frozenset({"moving", "stationary", "unknown", "mixed"})

FloatArray = NDArray[np.float64]

# Physical window features reported next to the factor scores (ML-02 section 8.1 units).
OBSERVED_FEATURES: tuple[str, ...] = tuple(col for _, cols in FACTOR_GROUPS for col in cols)
FACTOR_SCORE_KEYS: tuple[str, ...] = tuple(f"{name.lower()}_score" for name in FACTOR_NAMES)
OBSERVED_KEYS: tuple[str, ...] = tuple(f"observed_{col}" for col in OBSERVED_FEATURES)

PROPERTY_KEYS: tuple[str, ...] = (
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
QUALITY_KEYS: tuple[str, ...] = (
    "quality_flags_present",
    "missing_heading_count",
    "average_reporting_interval_s",
    "n_observations",
    "n_windows",
)
_ISO_Z = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
_INCIDENT_ID = re.compile(r"^INC-\d{8}-\d{9}-\d{3,}$")


def _iso(value: datetime) -> str:
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _clean(value: float) -> float | None:
    return None if value is None or not math.isfinite(value) else float(value)


def group_incidents(starts: Sequence[float], ends: Sequence[float]) -> list[list[int]]:
    """Indices of windows per incident, using the ML-03 section 6.4 merge rule.

    Windows are processed in ``(start, end, index)`` order; a window starting at or after the
    current incident's end opens a new incident, otherwise it joins it and may extend its end.
    The number of groups equals :func:`aegismar.anomaly.evaluation.merge_incidents`.
    """
    order = sorted(range(len(starts)), key=lambda k: (starts[k], ends[k], k))
    groups: list[list[int]] = []
    current_end = -math.inf
    for k in order:
        if starts[k] >= current_end:
            groups.append([k])
            current_end = ends[k]
        else:
            groups[-1].append(k)
            current_end = max(current_end, ends[k])
    return groups


class _Observations:
    """Per-``source_row`` lookups into one canonical day (no row-order assumption)."""

    def __init__(self, table: pa.Table) -> None:
        src = np.asarray(table.column("source_row").to_numpy(), dtype=np.int64)
        self.pos = {int(s): k for k, s in enumerate(src)}
        self.lat = np.asarray(table.column("latitude").to_numpy(), dtype=np.float64)
        self.lon = np.asarray(table.column("longitude").to_numpy(), dtype=np.float64)
        self.t = np.asarray(
            pc.cast(table.column("timestamp_utc"), pa.int64()).to_numpy(), dtype=np.int64
        )
        self.heading_missing = np.asarray(
            pc.is_null(table.column("heading")).to_numpy(zero_copy_only=False), dtype=bool
        )
        self.flags = table.column("quality_flags").to_pylist()
        self.vessel: dict[str, dict[str, Any]] = {}
        for m, name, vtype, cls in zip(
            table.column("mmsi").to_pylist(),
            table.column("vessel_name").to_pylist(),
            table.column("vessel_type").to_pylist(),
            table.column("transceiver_class").to_pylist(),
            strict=True,
        ):
            info = self.vessel.setdefault(
                m, {"vessel_name": None, "vessel_type": None, "classes": defaultdict(int)}
            )
            if info["vessel_name"] is None and name:
                info["vessel_name"] = str(name)
            if info["vessel_type"] is None and vtype is not None:
                info["vessel_type"] = int(vtype)
            if cls:
                info["classes"][str(cls)] += 1

    def transceiver(self, mmsi: str) -> str | None:
        classes: dict[str, int] = self.vessel.get(mmsi, {}).get("classes", {})
        if not classes:
            return None
        return max(sorted(classes), key=lambda c: classes[c])


def build_incident_features(
    table: pa.Table,
    windows: pa.Table,
    composite: FloatArray,
    primary_factor: Sequence[str | None],
    group_scores: Mapping[str, FloatArray],
    threshold: float,
    model_version: str,
) -> list[dict[str, Any]]:
    """GeoJSON features for every incident of R1-alerted windows (score >= ``threshold``).

    ``composite``, ``primary_factor`` and ``group_scores`` are R1's outputs aligned with ``windows``
    (as returned by :meth:`aegismar.anomaly.rules.RuleScorer.score`). ``table`` is the canonical
    cleaned day the windows were built from.
    """
    n = windows.num_rows
    if not (len(composite) == len(primary_factor) == n):
        raise ValueError("R1 outputs must be aligned with the window table")
    obs = _Observations(table)
    alerted = np.flatnonzero(np.isfinite(composite) & (composite >= threshold))
    mmsi = windows.column("mmsi").to_pylist()
    starts = [v.timestamp() for v in windows.column("window_start_utc").to_pylist()]
    ends = [v.timestamp() for v in windows.column("window_end_utc").to_pylist()]
    w_start = windows.column("window_start_utc").to_pylist()
    w_end = windows.column("window_end_utc").to_pylist()
    states = windows.column("motion_state").to_pylist()
    rows = windows.column("source_rows").to_pylist()
    observed = {
        col: np.asarray(windows.column(col).to_numpy(zero_copy_only=False), dtype=np.float64)
        for col in OBSERVED_FEATURES
    }

    by_vessel: dict[str, list[int]] = defaultdict(list)
    for w in alerted:
        by_vessel[mmsi[w]].append(int(w))

    features: list[dict[str, Any]] = []
    for vessel in sorted(by_vessel):
        ws = by_vessel[vessel]
        groups = group_incidents([starts[w] for w in ws], [ends[w] for w in ws])
        info = obs.vessel.get(vessel, {})
        for k, group in enumerate(groups, start=1):
            members = sorted((ws[g] for g in group), key=lambda w: (starts[w], w))
            top = max(members, key=lambda w: (composite[w], -starts[w], -w))
            source_rows = sorted(
                {int(r) for w in members for r in rows[w]},
                key=lambda r: (obs.t[obs.pos[r]], r),
            )
            idx = [obs.pos[r] for r in source_rows]
            coords: list[list[float]] = []
            for i in idx:
                point = [float(obs.lon[i]), float(obs.lat[i])]
                if not coords or coords[-1] != point:
                    coords.append(point)
            geometry: dict[str, Any] = (
                {"type": "Point", "coordinates": coords[0]}
                if len(coords) == 1
                else {"type": "LineString", "coordinates": coords}
            )
            times = obs.t[idx]
            avg_interval = (
                float(np.diff(times).mean()) / 1e6 if len(times) > 1 else None
            )  # timestamps are microseconds
            flags = sorted({f for i in idx for f in (obs.flags[i] or [])})
            member_states = {str(states[w]) for w in members}
            state = member_states.pop() if len(member_states) == 1 else "mixed"
            contributions: dict[str, float | None] = {}
            for name, key in zip(FACTOR_NAMES, FACTOR_SCORE_KEYS, strict=True):
                vals = np.asarray([group_scores[name][w] for w in members], dtype=np.float64)
                finite = vals[np.isfinite(vals)]
                contributions[key] = _clean(float(finite.max())) if finite.size else None
            for col, key in zip(OBSERVED_FEATURES, OBSERVED_KEYS, strict=True):
                vals = observed[col][members]
                finite = vals[np.isfinite(vals)]
                contributions[key] = _clean(float(finite.max())) if finite.size else None
            day = w_start[members[0]].astimezone(UTC).strftime("%Y%m%d")
            incident_id = f"INC-{day}-{vessel}-{k:03d}"
            properties: dict[str, Any] = {
                "schema_version": SCHEMA_VERSION,
                "incident_id": incident_id,
                "mmsi": vessel,
                "vessel_name": info.get("vessel_name"),
                "vessel_type": info.get("vessel_type"),
                "transceiver_class": obs.transceiver(vessel),
                "start_timestamp_utc": _iso(min(w_start[w] for w in members)),
                "end_timestamp_utc": _iso(max(w_end[w] for w in members)),
                "observation_source_rows": source_rows,
                "model_id": MODEL_ID,
                "model_version": model_version,
                "anomaly_score": _clean(float(composite[top])),
                "score_semantics": SCORE_SEMANTICS,
                "primary_factor": primary_factor[top],
                "factor_contributions": contributions,
                "motion_state": state,
                "data_quality_context": {
                    "quality_flags_present": flags,
                    "missing_heading_count": int(obs.heading_missing[idx].sum()),
                    "average_reporting_interval_s": _clean(avg_interval)
                    if avg_interval is not None
                    else None,
                    "n_observations": len(source_rows),
                    "n_windows": len(members),
                },
            }
            features.append(
                {
                    "type": "Feature",
                    "id": incident_id,
                    "geometry": geometry,
                    "properties": properties,
                }
            )
    return features


def feature_collection(
    features: list[dict[str, Any]], metadata: Mapping[str, Any]
) -> dict[str, Any]:
    """Wrap features in a ``vessel_anomaly_v1`` FeatureCollection with run ``metadata``."""
    return {
        "type": "FeatureCollection",
        "schema_version": SCHEMA_VERSION,
        "metadata": dict(metadata),
        "features": features,
    }


# ------------------------------------------------------------------------------------ validator
def _is_number(x: Any) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _check_position(p: Any) -> bool:
    return (
        isinstance(p, list)
        and len(p) == 2
        and all(_is_number(v) for v in p)
        and -180.0 <= p[0] <= 180.0
        and -90.0 <= p[1] <= 90.0
    )


def validate_vessel_anomaly_v1(collection: Any) -> list[str]:  # noqa: C901 - flat checklist
    """Return a list of contract violations (empty when ``collection`` is valid)."""
    errors: list[str] = []
    if not isinstance(collection, dict) or collection.get("type") != "FeatureCollection":
        return ["top level must be a GeoJSON FeatureCollection"]
    if collection.get("schema_version") != SCHEMA_VERSION:
        errors.append(f"schema_version must be {SCHEMA_VERSION!r}")
    if not isinstance(collection.get("metadata"), dict):
        errors.append("metadata must be an object")
    features = collection.get("features")
    if not isinstance(features, list):
        return [*errors, "features must be a list"]
    seen: set[str] = set()
    for n, feat in enumerate(features):
        where = f"features[{n}]"
        if not isinstance(feat, dict) or feat.get("type") != "Feature":
            errors.append(f"{where}: must be a Feature")
            continue
        props = feat.get("properties")
        geom = feat.get("geometry")
        if not isinstance(props, dict):
            errors.append(f"{where}: properties must be an object")
            continue
        missing = [k for k in PROPERTY_KEYS if k not in props]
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
        if props["schema_version"] != SCHEMA_VERSION:
            errors.append(f"{where}: schema_version must be {SCHEMA_VERSION!r}")
        if not (isinstance(props["mmsi"], str) and re.fullmatch(r"\d{9}", props["mmsi"])):
            errors.append(f"{where}: mmsi must be a 9-digit string")
        for key in ("start_timestamp_utc", "end_timestamp_utc"):
            if not (isinstance(props[key], str) and _ISO_Z.match(props[key])):
                errors.append(f"{where}: {key} must be ISO 8601 UTC with Z")
        if (
            isinstance(props["start_timestamp_utc"], str)
            and isinstance(props["end_timestamp_utc"], str)
            and props["start_timestamp_utc"] > props["end_timestamp_utc"]
        ):
            errors.append(f"{where}: start after end")
        rows = props["observation_source_rows"]
        if not (
            isinstance(rows, list)
            and rows
            and all(isinstance(r, int) and not isinstance(r, bool) for r in rows)
        ):
            errors.append(f"{where}: observation_source_rows must be a non-empty integer list")
        if props["model_id"] != MODEL_ID or not isinstance(props["model_version"], str):
            errors.append(f"{where}: model_id/model_version invalid")
        score = props["anomaly_score"]
        if not (_is_number(score) and 0.0 <= score <= 1.0):
            errors.append(f"{where}: anomaly_score must be a number in [0, 1]")
        if props["score_semantics"] != SCORE_SEMANTICS:
            errors.append(f"{where}: score_semantics must be {SCORE_SEMANTICS!r}")
        if props["primary_factor"] not in FACTOR_NAMES:
            errors.append(f"{where}: primary_factor must be one of the R1 factor groups")
        contrib = props["factor_contributions"]
        if not isinstance(contrib, dict) or set(contrib) != set(FACTOR_SCORE_KEYS + OBSERVED_KEYS):
            errors.append(f"{where}: factor_contributions keys invalid")
        else:
            for key, val in contrib.items():
                if val is not None and not _is_number(val):
                    errors.append(f"{where}: factor_contributions.{key} must be a number or null")
                elif key.endswith("_score") and val is not None and not 0.0 <= val <= 1.0:
                    errors.append(f"{where}: factor_contributions.{key} outside [0, 1]")
            pf = props["primary_factor"]
            if pf in FACTOR_NAMES and contrib.get(f"{str(pf).lower()}_score") is None:
                errors.append(f"{where}: primary factor has no score")
        if props["motion_state"] not in MOTION_STATES:
            errors.append(f"{where}: motion_state invalid")
        dq = props["data_quality_context"]
        if not isinstance(dq, dict) or set(dq) != set(QUALITY_KEYS):
            errors.append(f"{where}: data_quality_context keys invalid")
        elif isinstance(rows, list) and dq["n_observations"] != len(rows):
            errors.append(f"{where}: n_observations does not match observation_source_rows")
        if not isinstance(geom, dict):
            errors.append(f"{where}: geometry must be an object")
        elif geom.get("type") == "Point":
            if not _check_position(geom.get("coordinates")):
                errors.append(f"{where}: invalid Point coordinates")
        elif geom.get("type") == "LineString":
            coords = geom.get("coordinates")
            if not (isinstance(coords, list) and len(coords) >= 2):
                errors.append(f"{where}: LineString needs at least two positions")
            elif not all(_check_position(p) for p in coords):
                errors.append(f"{where}: invalid LineString coordinates")
        else:
            errors.append(f"{where}: geometry must be a Point or LineString")
    return errors
