"""W4-01 pure-geometry berth/anchorage clearance and overlap check (ADR-012 §6 deliverable).

Recomputes the ADR-012 Decision 2.2 clearance table from the committed reference artifacts
only (``data/reference/``), using the pure-NumPy spherical engine in ``aegismar.staypoint``
(no ``shapely``/``pyproj``, **no AIS data**). It replaces the pre-ADR throwaway UTM 11N run.

For every anchorage polygon the minimum spherical distance to the berth infrastructure is:

* ``0`` if any berth vertex/point lies inside the polygon (closed set) or any berth segment
  crosses a polygon edge (planar lon/lat segment intersection); otherwise
* the minimum of (a) every anchorage boundary sample (all ring edges densified to <= 10 m) to
  the exact nearest berth segment/point, and (b) every berth vertex/point to the exact nearest
  anchorage ring segment (great-circle point-to-segment distance).

Exits non-zero if the ADR-012 clearance claims do not hold. Usage::

    uv run python experiments/staypoint/w4_01_geometry_clearance.py [--json-out PATH]
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from aegismar.staypoint import (
    BERTH_BUFFER_SENSITIVITY_M,
    AnchorageLayer,
    BerthExclusionLayer,
    PreparedSegments,
    haversine_distances_m,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
ANCHORAGES_PATH = REPO_ROOT / "data" / "reference" / "lalb_anchorages_20250101.geojson"
BERTHS_PATH = REPO_ROOT / "data" / "reference" / "lalb_berth_infrastructure.geojson"
DENSIFY_STEP_M = 10.0

# ADR-012 Decision 2.2 claims (pre-ADR UTM 11N values are quoted for comparison only).
# Assertions: E >= 98 m; every other commercial / deep-draft / explosives / naval zone >= 233 m;
# B, B-1 and E have no overlap at 25/50/75 m; only N and A-2 Parts 1/2 touch (0 m).
ADR_REPORTED_M: dict[str, float] = {"E": 98.3, "B-1": 233.3, "B": 233.5}
ADR_FLOOR_OTHERS_M = 644.0
MIN_CLEARANCE_E_M = 98.0
MIN_CLEARANCE_OTHERS_M = 233.0
EXPECTED_TOUCHING = frozenset({"N", "A-2 Part 1", "A-2 Part 2"})
CHECKED_GROUPS = frozenset({"commercial", "deep_draft", "explosives", "naval_explosives"})


@dataclass(frozen=True)
class Clearance:
    zone_id: str
    zone_group: str
    distance_m: float
    nearest_feature_id: str
    nearest_berth_name: str | None
    method: str


def _berth_vertices(berths: BerthExclusionLayer) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    lats: list[float] = []
    lons: list[float] = []
    owners: list[int] = []

    def visit(coords: Any, owner: int) -> None:
        if coords and isinstance(coords[0], int | float):
            lons.append(float(coords[0]))
            lats.append(float(coords[1]))
            owners.append(owner)
        else:
            for item in coords:
                visit(item, owner)

    for index, feature in enumerate(berths.features):
        visit(feature.geometry["coordinates"], index)
    return np.array(lats), np.array(lons), np.array(owners, dtype=np.intp)


def _berth_segments(berths: BerthExclusionLayer) -> tuple[np.ndarray, np.ndarray]:
    """Planar (lon, lat) segment endpoints of every berth line/ring, with owner index."""
    segs: list[tuple[float, float, float, float]] = []
    owners: list[int] = []
    for index, feature in enumerate(berths.features):
        geom = feature.geometry
        if geom["type"] == "LineString":
            parts = [geom["coordinates"]]
        elif geom["type"] in ("MultiLineString", "Polygon"):
            parts = geom["coordinates"]
        elif geom["type"] == "MultiPolygon":
            parts = [ring for poly in geom["coordinates"] for ring in poly]
        else:
            continue
        for part in parts:
            for (x1, y1), (x2, y2) in zip(part[:-1], part[1:], strict=True):
                segs.append((x1, y1, x2, y2))
                owners.append(index)
    return np.array(segs, dtype=np.float64).reshape(-1, 4), np.array(owners, dtype=np.intp)


def _densify(lons: np.ndarray, lats: np.ndarray, step_m: float) -> tuple[np.ndarray, np.ndarray]:
    out_lat: list[np.ndarray] = []
    out_lon: list[np.ndarray] = []
    for i in range(lons.shape[0] - 1):
        length = float(
            haversine_distances_m(lats[i], lons[i], lats[i + 1 : i + 2], lons[i + 1 : i + 2])[0]
        )
        n = max(1, math.ceil(length / step_m))
        t = np.arange(n) / n
        out_lat.append(lats[i] + t * (lats[i + 1] - lats[i]))
        out_lon.append(lons[i] + t * (lons[i + 1] - lons[i]))
    out_lat.append(lats[-1:])
    out_lon.append(lons[-1:])
    return np.concatenate(out_lat), np.concatenate(out_lon)


def _crossing_owner(
    ring_lons: np.ndarray, ring_lats: np.ndarray, segs: np.ndarray, owners: np.ndarray
) -> int | None:
    """Return the owner of the first berth segment that properly or improperly crosses the ring."""
    min_x, max_x = ring_lons.min(), ring_lons.max()
    min_y, max_y = ring_lats.min(), ring_lats.max()
    keep = (
        (np.maximum(segs[:, 0], segs[:, 2]) >= min_x)
        & (np.minimum(segs[:, 0], segs[:, 2]) <= max_x)
        & (np.maximum(segs[:, 1], segs[:, 3]) >= min_y)
        & (np.minimum(segs[:, 1], segs[:, 3]) <= max_y)
    )
    if not keep.any():
        return None
    s = segs[keep]
    own = owners[keep]
    px, py, qx, qy = s[:, 0], s[:, 1], s[:, 2], s[:, 3]
    for i in range(ring_lons.shape[0] - 1):
        ax, ay, bx, by = ring_lons[i], ring_lats[i], ring_lons[i + 1], ring_lats[i + 1]
        d1 = (bx - ax) * (py - ay) - (by - ay) * (px - ax)
        d2 = (bx - ax) * (qy - ay) - (by - ay) * (qx - ax)
        d3 = (qx - px) * (ay - py) - (qy - py) * (ax - px)
        d4 = (qx - px) * (by - py) - (qy - py) * (bx - px)
        hit = (d1 * d2 <= 0.0) & (d3 * d4 <= 0.0)
        # Exclude collinear-but-disjoint pairs (all four orientations zero).
        hit &= ~((d1 == 0.0) & (d2 == 0.0) & (d3 == 0.0) & (d4 == 0.0))
        if hit.any():
            return int(own[int(np.argmax(hit))])
    return None


def compute_clearances(anchorages: AnchorageLayer, berths: BerthExclusionLayer) -> list[Clearance]:
    v_lats, v_lons, v_owner = _berth_vertices(berths)
    segs, seg_owner = _berth_segments(berths)
    results: list[Clearance] = []
    for zone in anchorages.zones:

        def make(distance: float, owner: int, method: str, zone: Any = zone) -> Clearance:
            feature = berths.features[owner]
            return Clearance(
                zone.zone_id,
                zone.zone_group,
                distance,
                feature.feature_id,
                feature.properties.get("berth_name"),
                method,
            )

        inside = zone.geometry.contains_many(v_lats, v_lons)
        if inside.any():
            results.append(make(0.0, int(v_owner[int(np.argmax(inside))]), "berth vertex inside"))
            continue
        rings = [ring for polygon in zone.geometry.polygons for ring in polygon.rings]
        crossing = None
        for ring in rings:
            crossing = _crossing_owner(ring.lons, ring.lats, segs, seg_owner)
            if crossing is not None:
                break
        if crossing is not None:
            results.append(make(0.0, crossing, "berth segment crosses edge"))
            continue

        best = math.inf
        best_owner = -1
        best_method = ""
        for ring in rings:
            s_lats, s_lons = _densify(ring.lons, ring.lats, DENSIFY_STEP_M)
            for la, lo in zip(s_lats.tolist(), s_lons.tolist(), strict=True):
                nearest = berths.nearest(la, lo)
                if nearest is not None and nearest.distance_m < best:
                    best = nearest.distance_m
                    best_owner = next(
                        i
                        for i, f in enumerate(berths.features)
                        if f.feature_id == nearest.feature_id
                    )
                    best_method = "anchorage boundary sample -> berth"
        ring_segments = PreparedSegments.from_lines(
            [np.column_stack([ring.lons, ring.lats]) for ring in rings]
        )
        for la, lo, owner in zip(v_lats.tolist(), v_lons.tolist(), v_owner.tolist(), strict=True):
            found = ring_segments.min_distance_m(la, lo)
            if found is not None and found[0] < best:
                best, best_owner, best_method = found[0], owner, "berth vertex -> anchorage edge"
        results.append(make(best, best_owner, best_method))
    return results


def evaluate(results: list[Clearance]) -> list[str]:
    failures: list[str] = []
    by_zone = {r.zone_id: r for r in results}
    touching = {r.zone_id for r in results if r.distance_m == 0.0}
    if touching != EXPECTED_TOUCHING:
        failures.append(f"zones at 0 m {sorted(touching)} != expected {sorted(EXPECTED_TOUCHING)}")
    if by_zone["E"].distance_m < MIN_CLEARANCE_E_M:
        failures.append(f"E clearance {by_zone['E'].distance_m:.1f} m < {MIN_CLEARANCE_E_M} m")
    for r in results:
        if (
            r.zone_group in CHECKED_GROUPS
            and r.zone_id != "E"
            and r.distance_m < MIN_CLEARANCE_OTHERS_M
        ):
            failures.append(
                f"{r.zone_id} clearance {r.distance_m:.1f} m < {MIN_CLEARANCE_OTHERS_M} m"
            )
    for zone_id in ("B", "B-1", "E"):
        if any(by_zone[zone_id].distance_m <= b for b in BERTH_BUFFER_SENSITIVITY_M):
            failures.append(f"{zone_id} overlaps a berth buffer")
    return failures


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--json-out", type=Path, default=None, help="optional JSON output path")
    args = parser.parse_args(argv)

    anchorages = AnchorageLayer.load(ANCHORAGES_PATH)
    berths = BerthExclusionLayer.load(BERTHS_PATH)
    results = compute_clearances(anchorages, berths)
    order = {r.zone_id: (anchorages.zone(r.zone_id).primary_rank or 99, r.zone_id) for r in results}
    results.sort(key=lambda r: order[r.zone_id])

    print(f"anchorages: {ANCHORAGES_PATH.name} sha256={anchorages.source_sha256}")
    print(f"berths:     {BERTHS_PATH.name} sha256={berths.source_sha256} ({len(berths)} features)")
    print(f"densify step: {DENSIFY_STEP_M} m; spherical engine, no shapely/pyproj, no AIS\n")
    print(
        "| Zone | Group | Min distance (m) | Overlap 25/50/75 m "
        "| Nearest berth feature | ADR value |"
    )
    print("|---|---|---|---|---|---|")
    for r in results:
        overlaps = "/".join(
            "yes" if r.distance_m <= b else "no" for b in BERTH_BUFFER_SENSITIVITY_M
        )
        adr = ADR_REPORTED_M.get(r.zone_id)
        adr_text = (
            f"{adr} m"
            if adr is not None
            else (
                "0.0 m"
                if r.zone_id in EXPECTED_TOUCHING
                else (
                    f">= {ADR_FLOOR_OTHERS_M} m" if r.zone_group in CHECKED_GROUPS else "not stated"
                )
            )
        )
        name = (
            f"{r.nearest_feature_id} ({r.nearest_berth_name})"
            if r.nearest_berth_name
            else r.nearest_feature_id
        )
        print(
            f"| {r.zone_id} | {r.zone_group} | {r.distance_m:.1f} | {overlaps} "
            f"| {name} | {adr_text} |"
        )

    failures = evaluate(results)
    print()
    if failures:
        print("CLEARANCE CHECK FAILED:")
        for failure in failures:
            print(f"  - {failure}")
    else:
        print(
            "CLEARANCE CHECK PASSED: E >= 98 m; every other commercial, deep-draft, explosives and "
            "naval zone >= 233 m; B, B-1 and E have no overlap at 25/50/75 m; only N, A-2 Part 1 "
            "and A-2 Part 2 touch berth infrastructure (0 m)."
        )
    print()
    print("Differences from the pre-ADR UTM 11N values (sphere vs projection; not tuned):")
    for zone_id, adr in ADR_REPORTED_M.items():
        value = next(r.distance_m for r in results if r.zone_id == zone_id)
        print(f"  {zone_id}: spherical {value:.1f} m vs ADR {adr} m (delta {value - adr:+.1f} m)")

    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(
            json.dumps(
                {
                    "anchorages_sha256": anchorages.source_sha256,
                    "berths_sha256": berths.source_sha256,
                    "densify_step_m": DENSIFY_STEP_M,
                    "clearances": [r.__dict__ for r in results],
                    "failures": failures,
                },
                indent=2,
            ),
            encoding="utf-8",
        )
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
