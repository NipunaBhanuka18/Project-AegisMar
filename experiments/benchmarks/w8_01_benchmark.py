"""W8-01 benchmark runner: pipeline stages, read-only API and H1 (BallTree vs H3) significance.

Example (full W8-01 run on canonical v1.1, with the W7-02 artifacts as served inputs/references):

    uv run python experiments/benchmarks/w8_01_benchmark.py \
        --anomalies experiments/outputs/ml05_export/vessel_anomaly_v1_20250101.geojson

Defaults point at the canonical v1.1 day and the W7-02 outputs. The record goes to
``experiments/outputs/w8_01/w8_01_benchmark_results.json`` (git-ignored). Per-run work
directories live under ``experiments/outputs/w8_01/work`` and are removed after hashing.
See ``docs/04-development/w8-01-benchmark-results.md``.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from aegismar.benchmarking.w8_01 import (
    DEFAULT_STAGES,
    W801BenchmarkConfig,
    run_w8_01_benchmark,
)
from aegismar.clustering.benchmark import DEFAULT_SCALES

W7_02 = Path("experiments/outputs/w7_02_e2e")
DEFAULT_OUTPUT = Path("experiments/outputs/w8_01/w8_01_benchmark_results.json")
DEFAULT_WORK_DIR = Path("experiments/outputs/w8_01/work")
EXIT_OK = 0
EXIT_USAGE_ERROR = 1
EXIT_CHECKS_FAILED = 2


def _parse_scale(value: str) -> int | None:
    if value.lower() == "full":
        return None
    try:
        parsed = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"scale must be an integer or 'full': {value!r}") from exc
    if parsed < 1:
        raise argparse.ArgumentTypeError(f"scale must be >= 1, got {parsed}")
    return parsed


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="w8_01_benchmark",
        description="W8-01 multi-trial benchmark of pipeline stages, read-only API and H1.",
    )
    add = parser.add_argument
    add("--raw-csv", default="data/raw/sample_lalb_20250101.csv", help="Raw NOAA CSV")
    add(
        "--input",
        "-i",
        default="data/processed/lalb_20250101_v1_1/cleaned_ais.parquet",
        help="Canonical cleaned Parquet",
    )
    add("--anchorages-geojson", default="data/reference/lalb_anchorages_20250101.geojson")
    add("--berths-geojson", default="data/reference/lalb_berth_infrastructure.geojson")
    add("--serve-anchorages-dir", default=str(W7_02 / "anchorages"))
    add(
        "--serve-cluster-assignments",
        default=str(W7_02 / "clusters_balltree" / "cluster_assignments.parquet"),
    )
    add("--anomalies", default=None, help="vessel_anomaly_v1 GeoJSON served by the API phase")
    add(
        "--no-references",
        action="store_true",
        help="Do not compare stage outputs with the W7-02 artifacts",
    )
    add("--work-dir", default=str(DEFAULT_WORK_DIR))
    add("--output", "-o", default=str(DEFAULT_OUTPUT))
    add("--stages", nargs="+", choices=DEFAULT_STAGES, default=list(DEFAULT_STAGES))
    add("--trials", type=int, default=10, help="Measured trials per stage and H1 block")
    add("--warmup", type=int, default=1, help="Warm-up runs (excluded)")
    add("--api-requests", type=int, default=50, help="Measured requests per endpoint")
    add("--api-warmup", type=int, default=5, help="Warm-up requests per endpoint")
    add("--no-memory", action="store_true", help="Skip the tracemalloc pass")
    add("--skip-h1", action="store_true", help="Skip the W3-02 BallTree vs H3 phase")
    add("--h1-scales", nargs="+", type=_parse_scale, default=None, help="e.g. 10000 50000 full")
    add("--overwrite", action="store_true", help="Replace an existing output JSON")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    output = Path(args.output)
    inputs = [args.raw_csv, args.input, args.anchorages_geojson, args.berths_geojson]
    inputs.append(args.serve_cluster_assignments)
    if args.anomalies is not None:
        inputs.append(args.anomalies)
    missing = [p for p in inputs if not Path(p).is_file()]
    if not Path(args.serve_anchorages_dir).is_dir():
        missing.append(args.serve_anchorages_dir)
    if missing:
        print(f"Error: inputs not found: {missing}", file=sys.stderr)
        return EXIT_USAGE_ERROR
    if output.exists() and not args.overwrite:
        print(f"Error: output exists: {output}. Pass --overwrite.", file=sys.stderr)
        return EXIT_USAGE_ERROR

    references: dict[str, Path] = {}
    if not args.no_references:
        references = {
            "ingest": W7_02 / "ingest",
            "cluster_balltree": W7_02 / "clusters_balltree",
            "anchorages": W7_02 / "anchorages",
        }
        references = {k: v for k, v in references.items() if v.is_dir()}

    try:
        config = W801BenchmarkConfig(
            raw_csv=Path(args.raw_csv),
            dataset_path=Path(args.input),
            anchorages_geojson=Path(args.anchorages_geojson),
            berths_geojson=Path(args.berths_geojson),
            serve_anchorages_dir=Path(args.serve_anchorages_dir),
            serve_cluster_assignments=Path(args.serve_cluster_assignments),
            serve_anomalies=None if args.anomalies is None else Path(args.anomalies),
            work_dir=Path(args.work_dir),
            reference_dirs=references,
            stages=tuple(args.stages),
            measured_trials=args.trials,
            warmup_runs=args.warmup,
            measure_memory=not args.no_memory,
            api_requests=args.api_requests,
            api_warmup_requests=args.api_warmup,
            include_h1=not args.skip_h1,
            h1_scales=tuple(args.h1_scales) if args.h1_scales is not None else DEFAULT_SCALES,
        )
    except ValueError as exc:
        print(f"Error: invalid configuration: {exc}", file=sys.stderr)
        return EXIT_USAGE_ERROR

    results = run_w8_01_benchmark(config, log=lambda msg: print(msg, flush=True))
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(results, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(f"Results written to {output}")
    if results["status"] != "completed":
        print(f"WARNING: status {results['status']!r}: {results['checks']}", file=sys.stderr)
        return EXIT_CHECKS_FAILED
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
