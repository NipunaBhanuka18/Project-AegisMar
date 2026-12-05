"""ML-05: export explainable R1 incidents for one day in the ``vessel_anomaly_v1`` GeoJSON contract.

Uses the frozen stage 3 artefacts only (R1 model and threshold from ``ml05_validation/``, checked by
SHA-256 against the values recorded in ``ml05_test_evaluation.py``). Nothing is fitted or tuned:
the F10 expected intervals are rebuilt from DEV-train exactly as in stages 3 and 4, and the DEV
partition must match the frozen partition hash.

The test-day firewall stays closed here (test days are refused); exports of evaluation days are not
needed for the platform demo and would add nothing to the frozen results.

The export refuses to run from a working tree with uncommitted changes, so the ``git`` block of the
metadata always names the commit that produced it (``--allow-dirty`` is for local development only
and records ``dirty: true``).

Usage (canonical day 2025-01-01):
    uv run python experiments/anomaly/ml05_export_incidents.py \
        --input data/processed/lalb_20250101_v1_1/cleaned_ais.parquet \
        --dev-input data/processed/lalb_20250101_v1_1/cleaned_ais.parquet \
                    data/processed/lalb_20250108/cleaned_ais.parquet \
        --output experiments/outputs/anomaly/ml05_export/20250101
"""

from __future__ import annotations

import argparse
import json
import pickle
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq
from ml05_test_evaluation import FROZEN_COMMIT, FROZEN_SHA256, git_state

from aegismar.anomaly.evaluation import (
    TestDayFirewallError,
    check_test_day_firewall,
    split_vessels,
)
from aegismar.anomaly.export import (
    MODEL_ID,
    SCHEMA_VERSION,
    build_incident_features,
    feature_collection,
    validate_vessel_anomaly_v1,
)
from aegismar.anomaly.features import (
    FEATURE_SPEC_VERSION,
    extract_features,
    fit_expected_intervals,
    prepare_observations,
)
from aegismar.anomaly.final_evaluation import (
    FREEZE_TAG,
    FrozenArtefactError,
    sha256_file,
    verify_file_hashes,
)
from aegismar.ingestion import compute_content_fingerprint

EXPERIMENT_ID = "EXP-ML05-EXPORT"
GEOJSON_NAME = "vessel_anomaly_v1.geojson"
R1_FILES = ("thresholds.json", "models/r1.pkl")


def main() -> int:
    ap = argparse.ArgumentParser(description="Export R1 incidents as vessel_anomaly_v1 GeoJSON")
    ap.add_argument("--input", type=Path, required=True, help="one canonical cleaned day")
    ap.add_argument("--dev-input", type=Path, nargs="+", required=True)
    ap.add_argument(
        "--frozen-dir", type=Path, default=Path("experiments/outputs/anomaly/ml05_validation")
    )
    ap.add_argument("--output", type=Path, required=True)
    ap.add_argument(
        "--allow-dirty",
        action="store_true",
        help="development only: run with uncommitted changes (recorded as git.dirty = true)",
    )
    args = ap.parse_args()

    git = git_state()
    if git["dirty"] and not args.allow_dirty:
        print(
            "Refusing: working tree has uncommitted changes; commit first so the metadata names "
            "the producing commit (or pass --allow-dirty for a development run)",
            file=sys.stderr,
        )
        return 2

    try:
        verify_file_hashes(args.frozen_dir, {f: FROZEN_SHA256[f] for f in R1_FILES})
        days = check_test_day_firewall(args.input)
        for p in args.dev_input:
            check_test_day_firewall(p)
    except (FrozenArtefactError, TestDayFirewallError) as exc:
        print(f"Refusing: {exc}", file=sys.stderr)
        return 2
    if len(days) != 1:
        print(f"Refusing: {args.input} must cover exactly one day, got {days}", file=sys.stderr)
        return 2
    if (args.output / GEOJSON_NAME).exists():
        print(f"Refusing: {args.output / GEOJSON_NAME} already exists", file=sys.stderr)
        return 2

    frozen = json.loads((args.frozen_dir / "thresholds.json").read_text(encoding="utf-8"))
    threshold = float(frozen["thresholds"]["R1"])
    dev_tables = [pq.read_table(p) for p in args.dev_input]
    partition = split_vessels(dev_tables)
    if partition.partition_hash != frozen["partition_sha256"]:
        print("Refusing: DEV partition differs from the frozen partition", file=sys.stderr)
        return 3
    expected = fit_expected_intervals(
        [prepare_observations(t) for t in dev_tables], frozenset(partition.train)
    )
    r1 = pickle.loads((args.frozen_dir / "models" / "r1.pkl").read_bytes())

    table = pq.read_table(args.input)
    feats = extract_features(table, expected_intervals=expected)
    scores = r1.score(feats.windows)
    features = build_incident_features(
        table,
        feats.windows,
        scores.composite,
        scores.primary_factor,
        scores.group_scores,
        threshold,
        model_version=FREEZE_TAG,
    )

    day = days[0].isoformat()
    on_dev_train = sum(f["properties"]["mmsi"] in set(partition.train) for f in features)
    metadata: dict[str, Any] = {
        "experiment_id": EXPERIMENT_ID,
        "generated_utc": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "day": day,
        "input": {
            "path": args.input.as_posix(),
            "file_sha256": sha256_file(args.input),
            "content_fingerprint_sha256": compute_content_fingerprint(
                args.input
            ).content_fingerprint_sha256,
        },
        "model_id": MODEL_ID,
        "model_version": FREEZE_TAG,
        "freeze_commit": FROZEN_COMMIT,
        "r1_threshold": threshold,
        "incident_rule": "overlapping R1-alerted windows of one vessel merged (ML-03 section 6.4)",
        "feature_spec": FEATURE_SPEC_VERSION,
        "git": git,
        "note": (
            "Operational export, not an evaluation result. Detection quality was measured only on "
            "synthetic perturbations (docs/03-research/ml-05-evaluation-results.md); about 92% of "
            "R1 alerts on clean test days were on stationary vessels, so filter or style by "
            "motion_state."
        ),
    }
    if day in {"2025-01-01", "2025-01-08"}:
        metadata["note"] += (
            f" This is a development day: R1 was calibrated on DEV-train windows, and "
            f"{on_dev_train} of {len(features)} incidents belong to DEV-train vessels."
        )
    collection = feature_collection(features, metadata)
    errors = validate_vessel_anomaly_v1(collection)
    if errors:
        print("Refusing to write: contract violations:\n  " + "\n  ".join(errors[:20]))
        return 4

    args.output.mkdir(parents=True, exist_ok=True)
    text = json.dumps(collection, indent=1, allow_nan=False)
    (args.output / GEOJSON_NAME).write_text(text, encoding="utf-8")
    props = [f["properties"] for f in features]
    summary = {
        **{k: metadata[k] for k in ("experiment_id", "generated_utc", "day", "model_version")},
        "schema_version": SCHEMA_VERSION,
        "geojson_sha256": sha256_file(args.output / GEOJSON_NAME),
        "windows_scored": int(sum(1 for s in scores.composite if s == s)),
        "windows_alerted": int(sum(p["data_quality_context"]["n_windows"] for p in props)),
        "incidents": len(props),
        "vessels": len({p["mmsi"] for p in props}),
        "by_motion_state": dict(Counter(p["motion_state"] for p in props)),
        "by_primary_factor": dict(Counter(p["primary_factor"] for p in props)),
        "by_transceiver_class": dict(Counter(str(p["transceiver_class"]) for p in props)),
        "validation_errors": 0,
    }
    (args.output / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
