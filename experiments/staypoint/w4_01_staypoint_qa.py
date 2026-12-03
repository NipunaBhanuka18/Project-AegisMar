"""W4-01 post-hoc, read-only stay-point QA and sensitivity runner on canonical v1.1.

NON-CIRCULARITY (ADR-012 Decision 1.4): every threshold, buffer and geometry used here is the
locked ADR-012 default or a locked sensitivity grid value. This script only *reports*; its output
must never be used to tune any parameter or reference geometry. ``nav_status`` is used only in an
independent post-hoc cross-tab and never in extraction or classification.

Inputs (read-only):
* ``data/processed/lalb_20250101_v1_1/cleaned_ais.parquet`` (SHA-256 verified against the pinned
  canonical v1.1 hash before and after the run; fail-closed on mismatch)
* ``data/reference/lalb_anchorages_20250101.geojson``, ``lalb_berth_infrastructure.geojson``

Runs: default (``max_gap_s=900``, ``berth_buffer_m=75``); gap sensitivity 900/1200/1800 s at 75 m;
berth-buffer sensitivity 25/50/75 m at 900 s.

Output: ``experiments/outputs/w4_01_staypoint_qa/summary.json`` (git-ignored); refuses to
overwrite an existing file unless ``--overwrite`` is given. Usage::

    uv run python experiments/staypoint/w4_01_staypoint_qa.py [--overwrite]
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from dataclasses import replace
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq

from aegismar.clustering.config import QualityFilterPolicy
from aegismar.ingestion.provenance import (
    collect_runtime_provenance,
    compute_content_fingerprint,
    compute_file_sha256,
)
from aegismar.staypoint import (
    BERTH_BUFFER_SENSITIVITY_M,
    CLASSIFICATIONS,
    MAX_GAP_SENSITIVITY_S,
    AnchorageLayer,
    BerthExclusionLayer,
    StayPoint,
    StayPointConfig,
    StayPointExtractionResult,
    extract_stay_points_from_parquet,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
PARQUET_PATH = REPO_ROOT / "data" / "processed" / "lalb_20250101_v1_1" / "cleaned_ais.parquet"
ANCHORAGES_PATH = REPO_ROOT / "data" / "reference" / "lalb_anchorages_20250101.geojson"
BERTHS_PATH = REPO_ROOT / "data" / "reference" / "lalb_berth_infrastructure.geojson"
OUTPUT_PATH = REPO_ROOT / "experiments" / "outputs" / "w4_01_staypoint_qa" / "summary.json"

PINNED_PARQUET_SHA256 = "bdde2581302270a9e2c99a1a7aa1819a0bd1a24fbf6384458cfd8a81229eaf48"
PINNED_FINGERPRINT_SHA256 = "d8a619f7d27314ae8418eff5da8e1c5c96004d038c2fce8f5ee868ed90fec2cf"

NAV_CATEGORIES = ("At anchor", "Moored", "Under way", "Other", "Null")
NAV_CODE_LABEL = {1: "At anchor", 5: "Moored", 0: "Under way", 8: "Under way"}
NON_CIRCULARITY = (
    "Post-hoc QA only (ADR-012 Decision 1.4). All parameters are locked ADR-012 defaults or "
    "locked sensitivity values; no threshold, buffer or geometry was tuned on this output. "
    "nav_status is not used by extraction or classification and is reported here only as an "
    "independent sanity cross-tab."
)
EXPLOSIVES_NOTE = (
    "special_anchorage_overlay = EXPLOSIVES_ANCHORAGE marks the designated geographic area only; "
    "no claim is made that the explosives anchorage was activated on 2025-01-01."
)


def nav_category(code: int | None) -> str:
    if code is None:
        return "Null"
    return NAV_CODE_LABEL.get(code, "Other")


def load_nav_index(
    policy: QualityFilterPolicy,
) -> dict[str, tuple[dict[int, int], list[int | None]]]:
    """Per MMSI: (source_row -> position, nav_status list) over quality-filtered canonical rows."""
    table = pq.read_table(
        str(PARQUET_PATH), columns=["source_row", "mmsi", "nav_status", "quality_flags"]
    )
    excluded = policy.effective_excluded_flags()
    index: dict[str, tuple[dict[int, int], list[int | None]]] = {}
    rows = table.column("source_row").to_pylist()
    mmsis = table.column("mmsi").to_pylist()
    navs = table.column("nav_status").to_pylist()
    flags = table.column("quality_flags").to_pylist()
    for row, mmsi, nav, row_flags in zip(rows, mmsis, navs, flags, strict=True):
        if any(flag in excluded for flag in (row_flags or ())):
            continue
        positions, values = index.setdefault(mmsi, ({}, []))
        positions[int(row)] = len(values)
        values.append(nav)
    return index


def member_nav(
    stay: StayPoint, nav_index: dict[str, tuple[dict[int, int], list[int | None]]]
) -> list[int | None]:
    positions, values = nav_index[stay.mmsi]
    start, end = positions[stay.first_source_row], positions[stay.last_source_row]
    members = values[start : end + 1]
    if len(members) != stay.num_points:
        raise RuntimeError(f"{stay.stay_id}: member count {len(members)} != {stay.num_points}")
    return members


def nav_crosstab(
    result: StayPointExtractionResult, nav_index: dict[str, tuple[dict[int, int], list[int | None]]]
) -> dict[str, Any]:
    """Stay-level (dominant member category) and ping-level nav_status vs geometric class."""
    stay_level = {cls: Counter[str]() for cls in CLASSIFICATIONS}
    ping_level = {cls: Counter[str]() for cls in CLASSIFICATIONS}
    for stay in result.stay_points:
        cats = Counter(nav_category(code) for code in member_nav(stay, nav_index))
        ping_level[stay.classification].update(cats)
        top = max(cats.values())
        dominant = next(c for c in NAV_CATEGORIES if cats.get(c, 0) == top)
        stay_level[stay.classification][dominant] += 1
    return {
        "stay_level_dominant": {
            cls: {cat: stay_level[cls][cat] for cat in NAV_CATEGORIES} for cls in CLASSIFICATIONS
        },
        "ping_level": {
            cls: {cat: ping_level[cls][cat] for cat in NAV_CATEGORIES} for cls in CLASSIFICATIONS
        },
        "dominant_tie_break_order": list(NAV_CATEGORIES),
        "category_codes": {
            "At anchor": [1],
            "Moored": [5],
            "Under way": [0, 8],
            "Other": "any other non-null code",
            "Null": [None],
        },
    }


def run_summary(result: StayPointExtractionResult) -> dict[str, Any]:
    summary = result.summary_dict()
    summary["unique_vessels_by_deep_draft_subzone"] = {
        zone: len({s.mmsi for s in result.stay_points if s.deep_draft_subzone == zone})
        for zone in sorted(result.deep_draft_subzone_counts)
    }
    summary["explosives_overlay_by_primary_zone"] = dict(
        sorted(
            Counter(
                str(s.primary_anchorage_zone)
                for s in result.stay_points
                if s.special_anchorage_overlay is not None
            ).items()
        )
    )
    summary["berthed_overlapping_stays"] = [
        {
            "stay_id": s.stay_id,
            "overlapping_anchorage_zone": s.overlapping_anchorage_zone,
            "nearest_berth_id": s.nearest_berth_id,
            "min_berth_distance_m": s.min_berth_distance_m,
        }
        for s in result.stay_points
        if s.overlapping_anchorage_zone is not None
    ]
    durations = sorted(s.duration_s for s in result.stay_points)
    summary["duration_s_median"] = durations[len(durations) // 2] if durations else None
    return summary


def table(headers: list[str], rows: list[list[Any]]) -> str:
    lines = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    lines += ["| " + " | ".join(str(c) for c in row) + " |" for row in rows]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--overwrite", action="store_true", default=False)
    args = parser.parse_args(argv)
    if OUTPUT_PATH.exists() and not args.overwrite:
        print(f"Refusing to overwrite {OUTPUT_PATH} (pass --overwrite).", file=sys.stderr)
        return 2

    sha_before = compute_file_sha256(PARQUET_PATH)
    if sha_before != PINNED_PARQUET_SHA256:
        print(f"Input SHA-256 {sha_before} != pinned canonical v1.1 hash", file=sys.stderr)
        return 1
    fingerprint = compute_content_fingerprint(PARQUET_PATH)
    if fingerprint.content_fingerprint_sha256 != PINNED_FINGERPRINT_SHA256:
        print("Content fingerprint does not match canonical v1.1", file=sys.stderr)
        return 1

    anchorages = AnchorageLayer.load(ANCHORAGES_PATH)
    berths = BerthExclusionLayer.load(BERTHS_PATH)
    policy = QualityFilterPolicy()
    default = StayPointConfig()

    configs: dict[str, StayPointConfig] = {"default_gap900_buffer75": default}
    for gap in MAX_GAP_SENSITIVITY_S:
        if gap != default.max_gap_s:
            configs[f"gap{int(gap)}_buffer75"] = replace(default, max_gap_s=gap)
    for buffer_m in BERTH_BUFFER_SENSITIVITY_M:
        if buffer_m != default.berth_buffer_m:
            configs[f"gap900_buffer{int(buffer_m)}"] = replace(default, berth_buffer_m=buffer_m)

    results: dict[str, StayPointExtractionResult] = {}
    timings: dict[str, float] = {}
    for name, cfg in configs.items():
        t0 = time.perf_counter()
        results[name] = extract_stay_points_from_parquet(
            PARQUET_PATH, berths, anchorages, cfg, policy, compute_fingerprint=False
        )
        timings[name] = round(time.perf_counter() - t0, 3)

    nav_index = load_nav_index(policy)
    base = results["default_gap900_buffer75"]
    crosstab = nav_crosstab(base, nav_index)

    sha_after = compute_file_sha256(PARQUET_PATH)
    if sha_after != sha_before:
        print(f"INPUT CHANGED during QA: {sha_before} -> {sha_after}", file=sys.stderr)
        return 1

    def gap_name(g: float) -> str:
        return "default_gap900_buffer75" if g == default.max_gap_s else f"gap{int(g)}_buffer75"

    def buffer_name(b: float) -> str:
        return (
            "default_gap900_buffer75" if b == default.berth_buffer_m else f"gap900_buffer{int(b)}"
        )

    runtime = collect_runtime_provenance(REPO_ROOT)
    summary: dict[str, Any] = {
        "milestone": "W4-01",
        "adr": "ADR-012",
        "non_circularity": NON_CIRCULARITY,
        "explosives_note": EXPLOSIVES_NOTE,
        "provenance": {
            "input_parquet": PARQUET_PATH.relative_to(REPO_ROOT).as_posix(),
            "input_parquet_sha256_before": sha_before,
            "input_parquet_sha256_after": sha_after,
            "input_content_fingerprint_sha256": fingerprint.content_fingerprint_sha256,
            "canonical_order_verified": fingerprint.canonical_order_verified,
            "anchorages_geojson_sha256": anchorages.source_sha256,
            "berth_geojson_sha256": berths.source_sha256,
            "git_commit_sha": runtime.git_commit_sha,
            "git_dirty": runtime.git_dirty,
            "python_version": runtime.python_version,
            "pyarrow_version": runtime.pyarrow_version,
            "generated_at_utc": runtime.generated_at_utc,
        },
        "runs": {name: run_summary(result) for name, result in results.items()},
        "run_seconds": timings,
        "gap_sensitivity": {str(g): gap_name(g) for g in MAX_GAP_SENSITIVITY_S},
        "berth_buffer_sensitivity": {str(b): buffer_name(b) for b in BERTH_BUFFER_SENSITIVITY_M},
        "nav_status_crosstab_default": crosstab,
        "default_stay_points": [s.to_dict() for s in base.stay_points],
    }
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(summary, indent=2, sort_keys=False) + "\n", encoding="utf-8")

    # ---------------- console report ----------------
    print(
        f"input {summary['provenance']['input_parquet']} sha256 {sha_before} (unchanged after run)"
    )
    print(f"fingerprint {fingerprint.content_fingerprint_sha256}")
    print(
        f"rows total {base.total_rows}, filtered {base.filtered_rows}, "
        f"excluded {base.excluded_rows} "
        f"{dict(base.excluded_breakdown)}; vessels analysed {base.unique_vessels_input}, "
        f"with stays {base.unique_vessels_with_stays}; stay-points {len(base.stay_points)}"
    )
    print(f"\n{NON_CIRCULARITY}\n")
    print("## Default (max_gap_s=900, berth_buffer_m=75)\n")
    print(
        table(
            ["Class", "Stays", "Unique MMSI"],
            [[c, base.class_counts[c], base.unique_vessels_by_class[c]] for c in CLASSIFICATIONS],
        )
    )
    print("\n### primary_anchorage_zone (ANCHORED_DESIGNATED)\n")
    print(
        table(
            ["Zone", "Stays", "Unique MMSI"],
            [
                [z, n, base.unique_vessels_by_primary_zone[z]]
                for z, n in base.primary_zone_counts.items()
            ],
        )
    )
    run0 = summary["runs"]["default_gap900_buffer75"]
    print("\n### deep_draft_subzone (flag only)\n")
    print(
        table(
            ["Sub-zone", "Stays", "Unique MMSI"],
            [
                [z, n, run0["unique_vessels_by_deep_draft_subzone"][z]]
                for z, n in base.deep_draft_subzone_counts.items()
            ]
            or [["(none)", 0, 0]],
        )
    )
    print(f"\n### special_anchorage_overlay\n\n{EXPLOSIVES_NOTE}\n")
    print(
        table(
            ["Overlay", "Stays", "By primary zone"],
            [
                [
                    "EXPLOSIVES_ANCHORAGE",
                    base.explosives_overlay_count,
                    run0["explosives_overlay_by_primary_zone"],
                ]
            ],
        )
    )
    print("\n### BERTHED stays with overlapping_anchorage_zone\n")
    print(
        table(
            ["Stay", "Overlapping zone", "Nearest berth", "Distance (m)"],
            [
                [
                    o["stay_id"],
                    o["overlapping_anchorage_zone"],
                    o["nearest_berth_id"],
                    f"{o['min_berth_distance_m']:.1f}",
                ]
                for o in run0["berthed_overlapping_stays"]
            ]
            or [["(none)", "", "", ""]],
        )
    )
    print(
        f"\nnear_study_boundary: {base.near_boundary_count}; "
        f"is_day_truncated: {base.day_truncated_count}"
    )

    def sens_row(label: str, r: StayPointExtractionResult) -> list[Any]:
        return [
            label,
            len(r.stay_points),
            r.class_counts["BERTHED"],
            r.class_counts["ANCHORED_DESIGNATED"],
            r.class_counts["STATIONARY_UNDESIGNATED"],
            r.unique_vessels_with_stays,
            r.near_boundary_count,
            r.day_truncated_count,
        ]

    headers = [
        "Setting",
        "Stays",
        "BERTHED",
        "ANCH_DESIG",
        "STAT_UNDESIG",
        "MMSI w/ stays",
        "near_boundary",
        "day_truncated",
    ]
    print("\n## Gap sensitivity (berth_buffer_m=75)\n")
    print(
        table(
            headers,
            [sens_row(f"max_gap_s={int(g)}", results[gap_name(g)]) for g in MAX_GAP_SENSITIVITY_S],
        )
    )
    print("\n## Berth-buffer sensitivity (max_gap_s=900)\n")
    print(
        table(
            headers,
            [
                sens_row(f"berth_buffer_m={int(b)}", results[buffer_name(b)])
                for b in BERTH_BUFFER_SENSITIVITY_M
            ],
        )
    )
    print("\n## Primary-zone stays across settings\n")
    zones = sorted({z for r in results.values() for z in r.primary_zone_counts})
    print(
        table(
            ["Zone", *results.keys()],
            [[z, *[r.primary_zone_counts.get(z, 0) for r in results.values()]] for z in zones],
        )
    )
    print("\n## nav_status vs geometric class (default run; post-hoc QA only, zero tuning)\n")
    print("Stay level (dominant member nav_status category):\n")
    print(
        table(
            ["Class", *NAV_CATEGORIES],
            [[c, *crosstab["stay_level_dominant"][c].values()] for c in CLASSIFICATIONS],
        )
    )
    print("\nPing level (all member pings):\n")
    print(
        table(
            ["Class", *NAV_CATEGORIES],
            [[c, *crosstab["ping_level"][c].values()] for c in CLASSIFICATIONS],
        )
    )
    print(f"\nwrote {OUTPUT_PATH.relative_to(REPO_ROOT).as_posix()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
