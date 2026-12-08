"""W8-01 automated benchmark harness: pipeline stages, read-only API and H1 significance.

Three measurements, all on one host and one dataset day (canonical v1.1, 2025-01-01):

1. **Pipeline stages** (``ingest``, ``fingerprint``, ``cluster`` with BallTree, ``anchorages``
   and the analytical-store build). Each stage runs through the entry point users run: the
   ``aegismar`` CLI in-process (no interpreter start-up), or :func:`aegismar.api.build_store`.
   There are warm-up runs and N measured trials, each in a fresh work directory. Deterministic
   outputs are hashed after every run, outside the timed region, and must be identical across runs
   (and, when a reference directory is given, equal to it). An optional separate pass records
   the ``tracemalloc`` peak.
2. **Read-only API**: in-process ``TestClient`` requests against :func:`aegismar.api.create_app`
   over the stored artifacts, with endpoints interleaved round-robin. It reports a latency summary
   with p95, response sizes, body identity across requests and a ``405`` check on writes.
3. **H1 clustering (BallTree vs H3)**: the locked W3-02 harness, unchanged
   (:func:`aegismar.clustering.benchmark.run_w3_02_benchmark`), plus an exact paired sign-flip
   permutation test on its paired trials. The confirmatory family is fixed before the run: the
   primary H3 block, ``total_time_s``, every scale; it is Holm-adjusted. Every other comparison is
   reported unadjusted as exploratory.

Nothing here writes outside ``config.work_dir``; per-run directories are removed after hashing.
"""

from __future__ import annotations

import contextlib
import gc
import hashlib
import io
import itertools
import json
import math
import shutil
import time
import tracemalloc
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np

from aegismar.api.main import ApiSettings, build_store
from aegismar.cli import main as cli_main
from aegismar.clustering.benchmark import (
    BALLTREE,
    DEFAULT_SCALES,
    H3,
    STATISTICAL_INTERPRETATION_NOTE,
    W302BenchmarkConfig,
    collect_environment_provenance,
    run_w3_02_benchmark,
    summarize_series,
)
from aegismar.ingestion.provenance import compute_content_fingerprint, compute_file_sha256
from aegismar.staypoint.analytics import OUTPUT_FILES

BENCHMARK_NAME = "w8_01_pipeline_api_h1"
BENCHMARK_SCHEMA_VERSION = "1.0"

STAGE_INGEST = "ingest"
STAGE_FINGERPRINT = "fingerprint"
STAGE_CLUSTER = "cluster_balltree"
STAGE_ANCHORAGES = "anchorages"
STAGE_STORE = "store_build"
DEFAULT_STAGES: tuple[str, ...] = (
    STAGE_INGEST,
    STAGE_FINGERPRINT,
    STAGE_CLUSTER,
    STAGE_ANCHORAGES,
    STAGE_STORE,
)

# Exact enumeration of 2**n sign patterns; 2**20 is about one million rows of n floats.
MAX_EXACT_PERMUTATION_PAIRS = 20
H1_CONFIRMATORY_METRIC = "total_time_s"
H1_ALPHA = 0.05

LogFn = Callable[[str], None]


def _no_log(_message: str) -> None:
    return None


def _utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


# ---------------------------------------------------------------------------------- statistics
def summarize_latency(values: Sequence[float]) -> dict[str, Any]:
    """:func:`summarize_series` plus p50/p90/p95 (linear interpolation).

    With few samples the upper percentiles interpolate between the largest values; read p95 of a
    10-trial series as "near the maximum", not as a tail estimate.
    """
    summary = summarize_series(values)
    arr = np.asarray(values, dtype=np.float64)
    p50, p90, p95 = (float(v) for v in np.percentile(arr, [50.0, 90.0, 95.0]))
    summary.update({"p50": p50, "p90": p90, "p95": p95})
    return summary


def paired_sign_flip_p_value(differences: Sequence[float]) -> float:
    """Exact two-sided paired permutation (sign-flip) p-value for a zero mean difference.

    Under the null hypothesis each paired difference is equally likely to have either sign, so all
    ``2**n`` sign patterns are enumerated and ``p = #{|sum(s * d)| >= |sum(d)|} / 2**n``.
    The smallest attainable value is ``2 / 2**n`` (0.00195 for 10 pairs). No distributional
    assumption is made.
    """
    arr = np.asarray(differences, dtype=np.float64)
    n = int(arr.size)
    if n == 0:
        raise ValueError("paired_sign_flip_p_value requires at least one difference")
    if n > MAX_EXACT_PERMUTATION_PAIRS:
        raise ValueError(
            f"exact enumeration supports at most {MAX_EXACT_PERMUTATION_PAIRS} pairs, got {n}"
        )
    if not bool(np.all(np.isfinite(arr))):
        raise ValueError("paired_sign_flip_p_value requires finite values")
    observed = abs(float(arr.sum()))
    signs = np.array(list(itertools.product((1.0, -1.0), repeat=n)), dtype=np.float64)
    stats = np.abs(signs @ arr)
    tolerance = 1e-12 * max(1.0, float(np.abs(arr).sum()))
    extreme = int(np.count_nonzero(stats >= observed - tolerance))
    return extreme / float(2**n)


def holm_adjust(p_values: Sequence[float]) -> list[float]:
    """Holm–Bonferroni step-down adjusted p-values (monotone, capped at 1), in input order."""
    m = len(p_values)
    for p in p_values:
        if not (0.0 <= p <= 1.0) or math.isnan(p):
            raise ValueError(f"p-values must lie in [0, 1], got {p!r}")
    order = sorted(range(m), key=lambda i: p_values[i])
    adjusted = [0.0] * m
    running = 0.0
    for rank, idx in enumerate(order):
        running = max(running, min(1.0, (m - rank) * p_values[idx]))
        adjusted[idx] = running
    return adjusted


# ------------------------------------------------------------------------------------ config
@dataclass(frozen=True)
class W801BenchmarkConfig:
    """Inputs and repetition settings of one W8-01 run.

    ``reference_dirs`` maps a stage name to a directory of earlier outputs (same file names); the
    stage's output hashes must equal them. ``work_dir`` may not lie inside any input directory, so
    the immutable datasets can never be written.
    """

    raw_csv: Path
    dataset_path: Path
    anchorages_geojson: Path
    berths_geojson: Path
    serve_anchorages_dir: Path
    serve_cluster_assignments: Path
    work_dir: Path
    serve_anomalies: Path | None = None
    reference_dirs: Mapping[str, Path] = field(default_factory=dict)
    stages: tuple[str, ...] = DEFAULT_STAGES
    measured_trials: int = 10
    warmup_runs: int = 1
    measure_memory: bool = True
    api_requests: int = 50
    api_warmup_requests: int = 5
    include_h1: bool = True
    h1_scales: tuple[int | None, ...] = DEFAULT_SCALES

    def __post_init__(self) -> None:
        if self.measured_trials < 2:
            raise ValueError(f"measured_trials must be >= 2, got {self.measured_trials}")
        if self.measured_trials > MAX_EXACT_PERMUTATION_PAIRS and self.include_h1:
            raise ValueError(
                f"measured_trials must be <= {MAX_EXACT_PERMUTATION_PAIRS} for the exact H1 test"
            )
        if self.warmup_runs < 0:
            raise ValueError(f"warmup_runs must be >= 0, got {self.warmup_runs}")
        if self.api_requests < 2:
            raise ValueError(f"api_requests must be >= 2, got {self.api_requests}")
        if self.api_warmup_requests < 0:
            raise ValueError(f"api_warmup_requests must be >= 0, got {self.api_warmup_requests}")
        unknown = sorted(set(self.stages) - set(DEFAULT_STAGES))
        if unknown:
            raise ValueError(f"unknown stages {unknown}; known: {list(DEFAULT_STAGES)}")
        if len(set(self.stages)) != len(self.stages):
            raise ValueError("stages must be unique")
        unknown_refs = sorted(set(self.reference_dirs) - set(DEFAULT_STAGES))
        if unknown_refs:
            raise ValueError(f"reference_dirs has unknown stages {unknown_refs}")
        protected = [
            self.raw_csv.parent,
            self.dataset_path.parent,
            self.serve_anchorages_dir,
            self.serve_cluster_assignments.parent,
            *self.reference_dirs.values(),
        ]
        if self.serve_anomalies is not None:
            protected.append(self.serve_anomalies.parent)
        work = self.work_dir.resolve()
        for directory in protected:
            if work == directory.resolve() or directory.resolve() in work.parents:
                raise ValueError(
                    f"work_dir {self.work_dir} lies inside input directory {directory}"
                )

    def api_settings(self) -> ApiSettings:
        return ApiSettings(
            anchorages_dir=self.serve_anchorages_dir,
            cluster_assignments=self.serve_cluster_assignments,
            anomalies=self.serve_anomalies,
        )

    def to_dict(self) -> dict[str, Any]:
        def p(path: Path | None) -> str | None:
            return None if path is None else path.as_posix()

        return {
            "raw_csv": p(self.raw_csv),
            "dataset_path": p(self.dataset_path),
            "anchorages_geojson": p(self.anchorages_geojson),
            "berths_geojson": p(self.berths_geojson),
            "serve_anchorages_dir": p(self.serve_anchorages_dir),
            "serve_cluster_assignments": p(self.serve_cluster_assignments),
            "serve_anomalies": p(self.serve_anomalies),
            "work_dir": p(self.work_dir),
            "reference_dirs": {k: p(v) for k, v in sorted(self.reference_dirs.items())},
            "stages": list(self.stages),
            "measured_trials": self.measured_trials,
            "warmup_runs": self.warmup_runs,
            "measure_memory": self.measure_memory,
            "api_requests": self.api_requests,
            "api_warmup_requests": self.api_warmup_requests,
            "include_h1": self.include_h1,
            "h1_scales": [("full" if s is None else s) for s in self.h1_scales],
            "timer": "time.perf_counter",
        }


# ------------------------------------------------------------------------------------ stages
@dataclass(frozen=True)
class StageSpec:
    """One benchmarked stage.

    ``run(work_dir)`` performs the stage (timed) and returns cheap result values it already has.
    ``output_files`` maps a label to a path relative to the work directory; those files are hashed
    after the timed region. ``reference_dir`` holds earlier outputs with the same file names.
    """

    name: str
    description: str
    run: Callable[[Path], Mapping[str, str]]
    output_files: Mapping[str, str] = field(default_factory=dict)
    reference_dir: Path | None = None


def _cli(argv: Sequence[str]) -> str:
    """Run the ``aegismar`` CLI in-process with stdout captured; raise on a non-zero exit."""
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        code = cli_main(list(argv))
    if code != 0:
        raise RuntimeError(f"aegismar {' '.join(argv[:1])} exited with {code}")
    return buffer.getvalue()


def build_stage_specs(config: W801BenchmarkConfig) -> dict[str, StageSpec]:
    """The five W8-01 pipeline stages, wired to ``config``."""
    dataset = str(config.dataset_path)
    refs = config.reference_dirs

    def ingest(work: Path) -> Mapping[str, str]:
        _cli(["ingest", "-i", str(config.raw_csv), "-o", str(work / "ingest")])
        return {}

    def fingerprint(_work: Path) -> Mapping[str, str]:
        doc = json.loads(_cli(["fingerprint", "-i", dataset, "--json"]))
        return {
            "file_sha256": str(doc["file_sha256"]),
            "content_fingerprint_sha256": str(doc["content_fingerprint_sha256"]),
            "row_count": str(doc["row_count"]),
            "canonical_order_verified": str(doc["canonical_order_verified"]),
        }

    def cluster(work: Path) -> Mapping[str, str]:
        _cli(["cluster", "-i", dataset, "-o", str(work / "clusters"), "--provider", BALLTREE])
        return {}

    def anchorages(work: Path) -> Mapping[str, str]:
        _cli(
            [
                "anchorages",
                "-i",
                dataset,
                "--anchorages",
                str(config.anchorages_geojson),
                "--berths",
                str(config.berths_geojson),
                "-o",
                str(work / "anchorages"),
            ]
        )
        return {}

    def store(_work: Path) -> Mapping[str, str]:
        state = build_store(config.api_settings())
        try:
            return {"load_errors": json.dumps(dict(state.load_errors), sort_keys=True)}
        finally:
            state.store.close()

    specs = [
        StageSpec(
            STAGE_INGEST,
            "aegismar ingest: raw NOAA CSV -> canonical Parquet + manifest",
            ingest,
            {"cleaned_ais.parquet": "ingest/cleaned_ais.parquet"},
            refs.get(STAGE_INGEST),
        ),
        StageSpec(
            STAGE_FINGERPRINT,
            "aegismar fingerprint --json: file SHA-256 + aegismar-logical-v1 fingerprint",
            fingerprint,
        ),
        StageSpec(
            STAGE_CLUSTER,
            "aegismar cluster --provider balltree: load, ST-DBSCAN, export artifacts",
            cluster,
            {
                name: f"clusters/{name}"
                for name in (
                    "cluster_assignments.parquet",
                    "clusters_preview.geojson",
                    "clusters_map.html",
                )
            },
            refs.get(STAGE_CLUSTER),
        ),
        StageSpec(
            STAGE_ANCHORAGES,
            "aegismar anchorages: stay-points, designated dwell, candidate informal zones",
            anchorages,
            {name: f"anchorages/{name}" for name in OUTPUT_FILES},
            refs.get(STAGE_ANCHORAGES),
        ),
        StageSpec(
            STAGE_STORE,
            "build_store: DuckDB store over anchorages, cluster assignments and anomalies",
            store,
        ),
    ]
    return {spec.name: spec for spec in specs}


def _reset_dir(path: Path) -> None:
    if path.exists():
        shutil.rmtree(path)
    path.mkdir(parents=True)


def _reference_digests(spec: StageSpec) -> dict[str, str] | None:
    if spec.reference_dir is None or not spec.output_files:
        return None
    return {
        label: compute_file_sha256(spec.reference_dir / Path(rel).name)
        for label, rel in spec.output_files.items()
    }


def _timed_stage_run(spec: StageSpec, work: Path) -> tuple[float, dict[str, str]]:
    _reset_dir(work)
    gc.collect()
    t0 = time.perf_counter()
    result = spec.run(work)
    elapsed = time.perf_counter() - t0
    outputs = {k: str(v) for k, v in result.items()}
    outputs.update(
        {label: compute_file_sha256(work / rel) for label, rel in spec.output_files.items()}
    )
    shutil.rmtree(work, ignore_errors=True)
    return elapsed, outputs


def run_stage_trials(
    spec: StageSpec,
    *,
    trials: int,
    warmup: int,
    work_root: Path,
    log: LogFn = _no_log,
) -> dict[str, Any]:
    """Warm-up runs plus ``trials`` measured runs of one stage; outputs checked after each run."""
    expected = _reference_digests(spec)
    runs: list[dict[str, Any]] = []
    for i in range(warmup + trials):
        elapsed, outputs = _timed_stage_run(spec, work_root / f"{spec.name}_run{i:02d}")
        is_warmup = i < warmup
        runs.append(
            {"run_index": i, "warmup": is_warmup, "wall_time_s": elapsed, "outputs": outputs}
        )
        label = "warm-up" if is_warmup else f"trial {i - warmup + 1}/{trials}"
        log(f"[stages] {spec.name} {label}: {elapsed:.3f} s")
    first = runs[0]["outputs"]
    measured = [r["wall_time_s"] for r in runs if not r["warmup"]]
    return {
        "stage": spec.name,
        "description": spec.description,
        "warmup_runs": warmup,
        "measured_trials": trials,
        "wall_time_s": summarize_latency(measured),
        "runs": runs,
        "outputs": first,
        "reference_digests": expected,
        "outputs_identical_across_runs": all(r["outputs"] == first for r in runs),
        "outputs_match_reference": (
            None if expected is None else all(first.get(k) == v for k, v in expected.items())
        ),
    }


def measure_stage_peak_memory(spec: StageSpec, work_root: Path) -> dict[str, Any]:
    """One separate run under ``tracemalloc`` (Python-tracked allocations only)."""
    if tracemalloc.is_tracing():
        raise RuntimeError("tracemalloc is already tracing; refusing to nest measurements")
    work = work_root / f"{spec.name}_memory"
    _reset_dir(work)
    gc.collect()
    tracemalloc.start()
    try:
        t0 = time.perf_counter()
        spec.run(work)
        elapsed = time.perf_counter() - t0
        _current, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
        shutil.rmtree(work, ignore_errors=True)
    return {
        "stage": spec.name,
        "tracemalloc_peak_bytes": int(peak),
        "tracemalloc_peak_mib": peak / 2**20,
        "wall_time_s_under_tracemalloc": elapsed,
    }


# --------------------------------------------------------------------------------------- API
@dataclass(frozen=True)
class ApiEndpoint:
    """A GET route to time; ``write_check`` also asserts that POST returns ``405``."""

    name: str
    path: str
    write_check: bool = True


DEFAULT_API_ENDPOINTS: tuple[ApiEndpoint, ...] = (
    ApiEndpoint("health", "/health"),
    ApiEndpoint("clusters_hull", "/api/v1/clusters"),
    ApiEndpoint("clusters_centroid", "/api/v1/clusters?geometry=centroid"),
    ApiEndpoint("anchorages", "/api/v1/anchorages"),
    ApiEndpoint("anomalies", "/api/v1/anomalies"),
    ApiEndpoint("anomalies_min_score_0_999", "/api/v1/anomalies?min_score=0.999"),
    ApiEndpoint("dashboard_index", "/", write_check=False),
)


def _feature_count(body: bytes, content_type: str) -> int | None:
    if "json" not in content_type:
        return None
    doc = json.loads(body)
    if isinstance(doc, dict) and isinstance(doc.get("features"), list):
        return len(doc["features"])
    return None


def run_api_benchmark(
    settings: ApiSettings,
    endpoints: Sequence[ApiEndpoint] = DEFAULT_API_ENDPOINTS,
    *,
    requests: int,
    warmup: int,
    log: LogFn = _no_log,
) -> dict[str, Any]:
    """Time GET requests in-process (ASGI ``TestClient``; no socket, no uvicorn).

    Endpoints are interleaved round-robin so slow drift affects all of them alike. Bodies are
    hashed after each timed request and must be identical across requests.
    """
    # Imported lazily: ``TestClient`` needs ``httpx`` (dev dependency group).
    from fastapi.testclient import TestClient

    from aegismar.api.main import create_app

    names = [e.name for e in endpoints]
    if len(set(names)) != len(names):
        raise ValueError("endpoint names must be unique")
    latencies: dict[str, list[float]] = {e.name: [] for e in endpoints}
    statuses: dict[str, set[int]] = {e.name: set() for e in endpoints}
    bodies: dict[str, set[str]] = {e.name: set() for e in endpoints}
    first: dict[str, dict[str, Any]] = {}

    t0 = time.perf_counter()
    with TestClient(create_app(settings=settings)) as client:
        startup_s = time.perf_counter() - t0
        health = client.get("/health").json()
        for i in range(warmup + requests):
            for endpoint in endpoints:
                start = time.perf_counter()
                response = client.get(endpoint.path)
                body = response.content
                elapsed_ms = (time.perf_counter() - start) * 1000.0
                statuses[endpoint.name].add(response.status_code)
                bodies[endpoint.name].add(hashlib.sha256(body).hexdigest())
                if i >= warmup:
                    latencies[endpoint.name].append(elapsed_ms)
                if endpoint.name not in first:
                    content_type = response.headers.get("content-type", "")
                    first[endpoint.name] = {
                        "content_type": content_type,
                        "response_bytes": len(body),
                        "feature_count": _feature_count(body, content_type),
                    }
        writes = {e.name: client.post(e.path).status_code for e in endpoints if e.write_check}
    log(f"[api] {requests} requests x {len(endpoints)} endpoints done")

    out: dict[str, Any] = {}
    for endpoint in endpoints:
        out[endpoint.name] = {
            "path": endpoint.path,
            **first[endpoint.name],
            "status_codes": sorted(statuses[endpoint.name]),
            "all_status_200": statuses[endpoint.name] == {200},
            "bodies_identical_across_requests": len(bodies[endpoint.name]) == 1,
            "body_sha256": next(iter(bodies[endpoint.name]))
            if len(bodies[endpoint.name]) == 1
            else None,
            "latency_ms": summarize_latency(latencies[endpoint.name]),
        }
    return {
        "transport": "in-process ASGI (fastapi.testclient.TestClient); no sockets, no uvicorn",
        "measured_requests_per_endpoint": requests,
        "warmup_requests_per_endpoint": warmup,
        "order": "round-robin over endpoints within each request index",
        "startup_s_including_store_build": startup_s,
        "store": health.get("store"),
        "endpoints": out,
        "post_status_codes": writes,
        "read_only_post_405": all(code == 405 for code in writes.values()),
    }


# ---------------------------------------------------------------------------------------- H1
def add_h1_significance(w3_record: Mapping[str, Any]) -> dict[str, Any]:
    """Exact paired sign-flip tests on the W3-02 phase-2 trials (BallTree minus H3).

    Confirmatory family: primary block, :data:`H1_CONFIRMATORY_METRIC`, every scale (Holm-adjusted).
    Every other block/metric is exploratory and left unadjusted.
    """
    phase = w3_record.get("phase_2_timed_trials")
    if not phase:
        return {"available": False, "reason": f"W3-02 status {w3_record.get('status')!r}"}

    rows: list[dict[str, Any]] = []
    for block in phase["blocks"]:
        for scale in block["scales"]:
            for metric in phase["metrics"]:
                bt = [float(t[BALLTREE][metric]) for t in scale["trials"]]
                h3 = [float(t[H3][metric]) for t in scale["trials"]]
                diff = [a - b for a, b in zip(bt, h3, strict=True)]
                paired = scale["paired_comparison"][metric]
                speedup = paired["per_trial_speedup_balltree_over_h3"]
                mean_diff = float(np.mean(diff))
                rows.append(
                    {
                        "block": block["block"],
                        "role": block["role"],
                        "h3_resolution": block["h3_resolution"],
                        "scale_label": scale["scale_label"],
                        "row_count": scale["row_count"],
                        "metric": metric,
                        "n_pairs": len(diff),
                        "balltree_mean_s": float(np.mean(bt)),
                        "h3_mean_s": float(np.mean(h3)),
                        "mean_difference_balltree_minus_h3_s": mean_diff,
                        "difference_ci95": [
                            paired["difference_balltree_minus_h3_s"]["ci95_low"],
                            paired["difference_balltree_minus_h3_s"]["ci95_high"],
                        ],
                        "per_trial_speedup_mean": None if speedup is None else speedup["mean"],
                        "per_trial_speedup_ci95": None
                        if speedup is None
                        else [speedup["ci95_low"], speedup["ci95_high"]],
                        "ratio_of_means_speedup": paired["ratio_of_means_speedup"],
                        "faster_provider": "h3" if mean_diff > 0 else "balltree",
                        "p_value_exact_sign_flip": paired_sign_flip_p_value(diff),
                        "confirmatory": block["role"] == "primary"
                        and metric == H1_CONFIRMATORY_METRIC,
                    }
                )

    family = [r for r in rows if r["confirmatory"]]
    for row, adj in zip(
        family, holm_adjust([r["p_value_exact_sign_flip"] for r in family]), strict=True
    ):
        row["p_value_holm"] = adj
        row["significant_at_alpha"] = adj < H1_ALPHA
    for row in rows:
        row.setdefault("p_value_holm", None)
        row.setdefault("significant_at_alpha", None)

    return {
        "available": True,
        "test": "exact two-sided paired sign-flip permutation test on balltree - h3 differences",
        "alpha": H1_ALPHA,
        "confirmatory_family": {
            "block_role": "primary",
            "metric": H1_CONFIRMATORY_METRIC,
            "scales": [r["scale_label"] for r in family],
            "multiplicity_correction": "holm",
        },
        "minimum_attainable_p_value": (2.0 / 2 ** family[0]["n_pairs"]) if family else None,
        "comparisons": rows,
        "interpretation_note": STATISTICAL_INTERPRETATION_NOTE
        + " p-values test a zero mean paired difference under exchangeable signs on this host "
        "only; trials are sequential runs, not independent hosts.",
    }


# ------------------------------------------------------------------------------------ runner
def collect_input_provenance(config: W801BenchmarkConfig) -> dict[str, Any]:
    fingerprint = compute_content_fingerprint(config.dataset_path)
    return {
        "raw_csv_sha256": compute_file_sha256(config.raw_csv),
        "dataset_file_sha256": compute_file_sha256(config.dataset_path),
        "dataset_content_fingerprint_sha256": fingerprint.content_fingerprint_sha256,
        "dataset_row_count": fingerprint.row_count,
        "serve_cluster_assignments_sha256": compute_file_sha256(config.serve_cluster_assignments),
        "serve_anchorages_sha256": {
            name: compute_file_sha256(config.serve_anchorages_dir / name) for name in OUTPUT_FILES
        },
        "serve_anomalies_sha256": None
        if config.serve_anomalies is None
        else compute_file_sha256(config.serve_anomalies),
    }


def run_w8_01_benchmark(config: W801BenchmarkConfig, log: LogFn = _no_log) -> dict[str, Any]:
    """Run stages, memory pass, API and (optionally) H1 phases; return a JSON-ready record."""
    started = _utc_now()
    t_start = time.perf_counter()
    config.work_dir.mkdir(parents=True, exist_ok=True)

    log("[setup] hashing inputs")
    inputs_before = collect_input_provenance(config)
    environment = collect_environment_provenance()

    specs = build_stage_specs(config)
    stages = [
        run_stage_trials(
            specs[name],
            trials=config.measured_trials,
            warmup=config.warmup_runs,
            work_root=config.work_dir,
            log=log,
        )
        for name in config.stages
    ]
    memory: list[dict[str, Any]] | None = None
    if config.measure_memory:
        memory = []
        for name in config.stages:
            log(f"[memory] {name}")
            memory.append(measure_stage_peak_memory(specs[name], config.work_dir))

    log("[api] timing read-only endpoints")
    api = run_api_benchmark(
        config.api_settings(),
        requests=config.api_requests,
        warmup=config.api_warmup_requests,
        log=log,
    )

    h1: dict[str, Any] | None = None
    significance: dict[str, Any] | None = None
    if config.include_h1:
        log("[h1] running the locked W3-02 harness")
        h1 = run_w3_02_benchmark(
            W302BenchmarkConfig(
                dataset_path=config.dataset_path,
                scales=config.h1_scales,
                measured_trials=config.measured_trials,
                warmup_runs=config.warmup_runs,
            ),
            log=log,
        )
        significance = add_h1_significance(h1)

    inputs_after = collect_input_provenance(config)
    with contextlib.suppress(OSError):
        config.work_dir.rmdir()  # only if empty

    store_errors = next(
        (s["outputs"].get("load_errors") for s in stages if s["stage"] == STAGE_STORE), "{}"
    )
    checks = {
        "stage_outputs_identical_across_runs": all(
            s["outputs_identical_across_runs"] for s in stages
        ),
        "stage_outputs_match_reference": all(
            s["outputs_match_reference"] is not False for s in stages
        ),
        "store_build_without_load_errors": store_errors == "{}",
        "api_all_status_200": all(e["all_status_200"] for e in api["endpoints"].values()),
        "api_bodies_identical": all(
            e["bodies_identical_across_requests"] for e in api["endpoints"].values()
        ),
        "api_read_only": api["read_only_post_405"],
        "inputs_unchanged": inputs_before == inputs_after,
        "h1_completed": None if h1 is None else h1.get("status") == "completed",
    }
    status = "completed" if all(v is not False for v in checks.values()) else "checks_failed"
    total = time.perf_counter() - t_start
    log(f"[done] status={status} in {total:.1f} s")
    return {
        "benchmark": BENCHMARK_NAME,
        "schema_version": BENCHMARK_SCHEMA_VERSION,
        "status": status,
        "started_at_utc": started,
        "finished_at_utc": _utc_now(),
        "total_wall_time_s": total,
        "statistical_interpretation_note": STATISTICAL_INTERPRETATION_NOTE,
        "config": config.to_dict(),
        "environment": environment,
        "inputs": inputs_before,
        "checks": checks,
        "pipeline_stages": stages,
        "pipeline_stage_peak_memory": memory,
        "api": api,
        "h1_significance": significance,
        "h1_w3_02_record": h1,
    }
