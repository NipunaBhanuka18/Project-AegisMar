"""W8-01 benchmark harness tests: statistics, configuration guards and a small end-to-end run.

The end-to-end tests reuse the deterministic W7-02 synthetic day (``test_pipeline.py``) under
``tmp_path``; nothing under ``data/raw`` or ``data/processed`` is read or written.
"""

from __future__ import annotations

import importlib.util
import json
import sys
import tracemalloc
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from aegismar.benchmarking import (
    DEFAULT_API_ENDPOINTS,
    StageSpec,
    W801BenchmarkConfig,
    add_h1_significance,
    holm_adjust,
    paired_sign_flip_p_value,
    run_stage_trials,
    run_w8_01_benchmark,
    summarize_latency,
)
from aegismar.benchmarking.w8_01 import (
    STAGE_ANCHORAGES,
    STAGE_CLUSTER,
    STAGE_INGEST,
    measure_stage_peak_memory,
)
from aegismar.cli import main as cli_main
from aegismar.ingestion.provenance import compute_file_sha256

REPO_ROOT = Path(__file__).resolve().parents[2]
RUNNER_PATH = REPO_ROOT / "experiments" / "benchmarks" / "w8_01_benchmark.py"
PIPELINE_TESTS = Path(__file__).with_name("test_pipeline.py")
ANCHORAGES_GEOJSON = REPO_ROOT / "data" / "reference" / "lalb_anchorages_20250101.geojson"
BERTHS_GEOJSON = REPO_ROOT / "data" / "reference" / "lalb_berth_infrastructure.geojson"


def _load(path: Path, name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


# ---------------------------------------------------------------------------------- statistics
def test_sign_flip_p_value_exact_cases() -> None:
    assert paired_sign_flip_p_value([1.0] * 10) == pytest.approx(2 / 1024)
    assert paired_sign_flip_p_value([-0.5] * 10) == pytest.approx(2 / 1024)
    # [1, 2, 3]: |sums| over 8 sign patterns = 6,0,2,4,4,2,0,6 -> two reach 6.
    assert paired_sign_flip_p_value([1.0, 2.0, 3.0]) == pytest.approx(0.25)
    assert paired_sign_flip_p_value([1.0, -1.0]) == 1.0
    assert paired_sign_flip_p_value([0.0, 0.0, 0.0]) == 1.0


@pytest.mark.parametrize(
    ("values", "message"),
    [([], "at least one"), ([1.0] * 21, "at most 20"), ([1.0, float("nan")], "finite")],
)
def test_sign_flip_p_value_rejects_bad_input(values: list[float], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        paired_sign_flip_p_value(values)


def test_holm_adjust_step_down_and_order() -> None:
    assert holm_adjust([0.01, 0.04, 0.03]) == pytest.approx([0.03, 0.06, 0.06])
    assert holm_adjust([0.5, 0.9]) == pytest.approx([1.0, 1.0])
    assert holm_adjust([]) == []
    with pytest.raises(ValueError, match=r"\[0, 1\]"):
        holm_adjust([1.5])


def test_summarize_latency_adds_percentiles() -> None:
    summary = summarize_latency([float(v) for v in range(1, 11)])
    assert summary["n"] == 10
    assert summary["median"] == summary["p50"] == pytest.approx(5.5)
    assert summary["p95"] == pytest.approx(9.55)
    assert summary["min"] == 1.0 and summary["max"] == 10.0
    assert summary["ci95_low"] < summary["mean"] < summary["ci95_high"]


# ------------------------------------------------------------------------------- H1 analysis
def _w3_record(diffs: dict[tuple[str, str], list[float]]) -> dict[str, Any]:
    """Minimal W3-02-shaped record; ``diffs`` maps (role, scale) to balltree - h3 per trial."""
    from aegismar.clustering.benchmark import (
        TIMING_METRICS,
        summarize_paired_comparison,
    )

    blocks: dict[str, dict[str, Any]] = {}
    for (role, scale), d in diffs.items():
        resolution = 8 if role == "primary" else 7
        block = blocks.setdefault(
            role,
            {"block": f"{role}_h3_r{resolution}", "role": role, "h3_resolution": resolution},
        )
        trials = [
            {
                "balltree": dict.fromkeys(TIMING_METRICS, 2.0 + x),
                "h3": dict.fromkeys(TIMING_METRICS, 2.0),
            }
            for x in d
        ]
        paired = {
            m: summarize_paired_comparison(
                [t["balltree"][m] for t in trials], [t["h3"][m] for t in trials]
            )
            for m in TIMING_METRICS
        }
        block.setdefault("scales", []).append(
            {"scale_label": scale, "row_count": 100, "trials": trials, "paired_comparison": paired}
        )
    return {
        "status": "completed",
        "phase_2_timed_trials": {"metrics": list(TIMING_METRICS), "blocks": list(blocks.values())},
    }


def test_add_h1_significance_confirmatory_family_is_holm_adjusted() -> None:
    record = _w3_record(
        {
            ("primary", "10000"): [-0.1] * 10,  # BallTree faster in every trial
            ("primary", "full"): [0.2] * 10,  # H3 faster in every trial
            ("sensitivity", "full"): [0.1, -0.1] * 5,
        }
    )
    result = add_h1_significance(record)
    assert result["available"] is True
    assert result["minimum_attainable_p_value"] == pytest.approx(2 / 1024)
    confirmatory = [r for r in result["comparisons"] if r["confirmatory"]]
    assert [(r["scale_label"], r["metric"]) for r in confirmatory] == [
        ("10000", "total_time_s"),
        ("full", "total_time_s"),
    ]
    for row in confirmatory:
        assert row["p_value_exact_sign_flip"] == pytest.approx(2 / 1024)
        assert row["p_value_holm"] == pytest.approx(4 / 1024)
        assert row["significant_at_alpha"] is True
    assert confirmatory[0]["faster_provider"] == "balltree"
    assert confirmatory[1]["faster_provider"] == "h3"
    exploratory = [r for r in result["comparisons"] if not r["confirmatory"]]
    assert exploratory and all(r["p_value_holm"] is None for r in exploratory)
    sensitivity = [r for r in exploratory if r["role"] == "sensitivity"]
    assert all(r["p_value_exact_sign_flip"] == 1.0 for r in sensitivity)


def test_add_h1_significance_unavailable_without_trials() -> None:
    result = add_h1_significance({"status": "parity_failed", "phase_2_timed_trials": None})
    assert result == {"available": False, "reason": "W3-02 status 'parity_failed'"}


# ------------------------------------------------------------------------- config and stages
def _config(tmp: Path, **overrides: Any) -> W801BenchmarkConfig:
    base: dict[str, Any] = {
        "raw_csv": tmp / "raw" / "day.csv",
        "dataset_path": tmp / "processed" / "cleaned_ais.parquet",
        "anchorages_geojson": ANCHORAGES_GEOJSON,
        "berths_geojson": BERTHS_GEOJSON,
        "serve_anchorages_dir": tmp / "anchorages",
        "serve_cluster_assignments": tmp / "clusters" / "cluster_assignments.parquet",
        "work_dir": tmp / "work",
    }
    base.update(overrides)
    return W801BenchmarkConfig(**base)


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"measured_trials": 1}, "measured_trials must be >= 2"),
        ({"measured_trials": 21}, "<= 20"),
        ({"warmup_runs": -1}, "warmup_runs"),
        ({"api_requests": 1}, "api_requests"),
        ({"api_warmup_requests": -1}, "api_warmup_requests"),
        ({"stages": ("ingest", "bogus")}, "unknown stages"),
        ({"stages": ("ingest", "ingest")}, "unique"),
        ({"reference_dirs": {"bogus": Path(".")}}, "unknown stages"),
    ],
)
def test_config_rejects_invalid_settings(
    tmp_path: Path, overrides: dict[str, Any], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        _config(tmp_path, **overrides)


@pytest.mark.parametrize("inside", ["raw", "processed", "anchorages", "clusters"])
def test_config_refuses_work_dir_inside_inputs(tmp_path: Path, inside: str) -> None:
    with pytest.raises(ValueError, match="lies inside input directory"):
        _config(tmp_path, work_dir=tmp_path / inside / "work")


def test_config_to_dict_is_json_ready(tmp_path: Path) -> None:
    data = _config(tmp_path, h1_scales=(10, None)).to_dict()
    assert data["h1_scales"] == [10, "full"]
    assert data["serve_anomalies"] is None
    json.dumps(data)


def test_stage_trials_detect_nondeterministic_outputs(tmp_path: Path) -> None:
    counter = iter(range(100))

    def run(work: Path) -> dict[str, str]:
        (work / "out.txt").write_text(str(next(counter)), encoding="utf-8")
        return {"value": "fixed"}

    ref = tmp_path / "ref"
    ref.mkdir()
    (ref / "out.txt").write_text("0", encoding="utf-8")
    spec = StageSpec("toy", "toy stage", run, {"out": "out.txt"}, ref)
    result = run_stage_trials(spec, trials=2, warmup=1, work_root=tmp_path / "work")
    assert result["wall_time_s"]["n"] == 2
    assert [r["warmup"] for r in result["runs"]] == [True, False, False]
    assert result["outputs_identical_across_runs"] is False
    assert result["outputs_match_reference"] is True  # the first run wrote "0"
    assert result["outputs"]["value"] == "fixed"
    assert not any((tmp_path / "work").iterdir())  # per-run directories removed


def test_peak_memory_refuses_nested_tracing(tmp_path: Path) -> None:
    spec = StageSpec("toy", "toy", lambda _w: {"n": str(len(bytearray(1 << 20)))})
    out = measure_stage_peak_memory(spec, tmp_path)
    assert out["tracemalloc_peak_bytes"] >= 1 << 20
    tracemalloc.start()
    try:
        with pytest.raises(RuntimeError, match="already tracing"):
            measure_stage_peak_memory(spec, tmp_path)
    finally:
        tracemalloc.stop()


# ----------------------------------------------------------------------- end-to-end (synthetic)
@pytest.fixture(scope="module")
def synthetic_inputs(tmp_path_factory: pytest.TempPathFactory) -> Iterator[dict[str, Path]]:
    pipeline_tests = _load(PIPELINE_TESTS, "w7_02_pipeline_tests_for_w8_01")
    root = tmp_path_factory.mktemp("w8_01_inputs")
    run = pipeline_tests.run_pipeline(root / "pipeline")
    anomalies = root / "anomalies" / "vessel_anomaly_v1.geojson"
    anomalies.parent.mkdir()
    anomalies.write_text(
        json.dumps(pipeline_tests.transit_anomaly_doc(run.parquet)), encoding="utf-8"
    )
    yield {
        "raw_csv": run.raw_csv,
        "parquet": run.parquet,
        "ingest_dir": run.parquet.parent,
        "clusters_dir": run.clusters_dir,
        "anchorages_dir": run.anchorages_dir,
        "anomalies": anomalies,
    }


def _synthetic_config(inputs: dict[str, Path], work: Path, **overrides: Any) -> W801BenchmarkConfig:
    base: dict[str, Any] = {
        "raw_csv": inputs["raw_csv"],
        "dataset_path": inputs["parquet"],
        "anchorages_geojson": ANCHORAGES_GEOJSON,
        "berths_geojson": BERTHS_GEOJSON,
        "serve_anchorages_dir": inputs["anchorages_dir"],
        "serve_cluster_assignments": inputs["clusters_dir"] / "cluster_assignments.parquet",
        "serve_anomalies": inputs["anomalies"],
        "work_dir": work,
        "reference_dirs": {
            STAGE_INGEST: inputs["ingest_dir"],
            STAGE_CLUSTER: inputs["clusters_dir"],
            STAGE_ANCHORAGES: inputs["anchorages_dir"],
        },
        "measured_trials": 2,
        "warmup_runs": 1,
        "api_requests": 3,
        "api_warmup_requests": 1,
        "h1_scales": (100, None),
    }
    base.update(overrides)
    return W801BenchmarkConfig(**base)


def test_end_to_end_run_on_synthetic_day(synthetic_inputs: dict[str, Path], tmp_path: Path) -> None:
    before = {k: compute_file_sha256(v) for k, v in synthetic_inputs.items() if v.is_file()}
    messages: list[str] = []
    result = run_w8_01_benchmark(
        _synthetic_config(synthetic_inputs, tmp_path / "work"), log=messages.append
    )

    assert result["status"] == "completed", result["checks"]
    assert all(v is True for v in result["checks"].values())
    stages = {s["stage"]: s for s in result["pipeline_stages"]}
    assert list(stages) == [
        "ingest",
        "fingerprint",
        "cluster_balltree",
        "anchorages",
        "store_build",
    ]
    for stage in stages.values():
        assert stage["wall_time_s"]["n"] == 2
        assert len(stage["runs"]) == 3
        assert stage["outputs_identical_across_runs"] is True
    assert stages["ingest"]["outputs_match_reference"] is True
    assert stages["cluster_balltree"]["outputs_match_reference"] is True
    assert stages["anchorages"]["outputs_match_reference"] is True
    assert stages["fingerprint"]["outputs_match_reference"] is None
    assert stages["fingerprint"]["outputs"]["file_sha256"] == compute_file_sha256(
        synthetic_inputs["parquet"]
    )
    assert stages["store_build"]["outputs"]["load_errors"] == "{}"
    assert len(result["pipeline_stage_peak_memory"]) == 5

    api = result["api"]
    assert set(api["endpoints"]) == {e.name for e in DEFAULT_API_ENDPOINTS}
    assert api["read_only_post_405"] is True
    assert api["endpoints"]["anomalies"]["feature_count"] == 1
    assert api["endpoints"]["anomalies"]["latency_ms"]["n"] == 3
    assert api["endpoints"]["dashboard_index"]["feature_count"] is None
    assert api["store"]["anomalies_available"] is True

    assert result["h1_w3_02_record"]["status"] == "completed"
    significance = result["h1_significance"]
    assert significance["available"] is True
    assert [r["scale_label"] for r in significance["comparisons"] if r["confirmatory"]] == [
        "100",
        "full",
    ]
    assert result["inputs"]["serve_anomalies_sha256"] == compute_file_sha256(
        synthetic_inputs["anomalies"]
    )
    assert not (tmp_path / "work").exists()  # work dir removed once empty
    assert any(m.startswith("[done] status=completed") for m in messages)
    json.dumps(result, allow_nan=False)
    after = {k: compute_file_sha256(v) for k, v in synthetic_inputs.items() if v.is_file()}
    assert after == before


def test_reference_mismatch_fails_checks(synthetic_inputs: dict[str, Path], tmp_path: Path) -> None:
    wrong = tmp_path / "wrong_ingest"
    wrong.mkdir()
    (wrong / "cleaned_ais.parquet").write_bytes(b"not the parquet")
    config = _synthetic_config(
        synthetic_inputs,
        tmp_path / "work",
        stages=("ingest",),
        reference_dirs={STAGE_INGEST: wrong},
        measure_memory=False,
        include_h1=False,
    )
    result = run_w8_01_benchmark(config)
    assert result["status"] == "checks_failed"
    assert result["checks"]["stage_outputs_match_reference"] is False
    assert result["h1_significance"] is None and result["checks"]["h1_completed"] is None


# ------------------------------------------------------------------------------------ runner
def test_runner_writes_json_and_protects_inputs(
    synthetic_inputs: dict[str, Path], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    runner = _load(RUNNER_PATH, "w8_01_benchmark_runner")
    out = tmp_path / "results" / "w8_01.json"
    args = [
        "--raw-csv",
        str(synthetic_inputs["raw_csv"]),
        "-i",
        str(synthetic_inputs["parquet"]),
        "--serve-anchorages-dir",
        str(synthetic_inputs["anchorages_dir"]),
        "--serve-cluster-assignments",
        str(synthetic_inputs["clusters_dir"] / "cluster_assignments.parquet"),
        "--anomalies",
        str(synthetic_inputs["anomalies"]),
        "--anchorages-geojson",
        str(ANCHORAGES_GEOJSON),
        "--berths-geojson",
        str(BERTHS_GEOJSON),
        "--no-references",
        "--work-dir",
        str(tmp_path / "work"),
        "-o",
        str(out),
        "--stages",
        "fingerprint",
        "store_build",
        "--trials",
        "2",
        "--warmup",
        "0",
        "--api-requests",
        "2",
        "--api-warmup",
        "0",
        "--no-memory",
        "--skip-h1",
    ]
    assert runner.main(args) == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["status"] == "completed"
    assert [s["stage"] for s in data["pipeline_stages"]] == ["fingerprint", "store_build"]
    assert data["pipeline_stage_peak_memory"] is None and data["h1_w3_02_record"] is None
    assert "Results written to" in capsys.readouterr().out

    before = out.read_bytes()
    assert runner.main(args) == 1
    assert "Pass --overwrite" in capsys.readouterr().err
    assert out.read_bytes() == before

    missing = [*args, "--overwrite", "--anomalies", str(tmp_path / "nope.geojson")]
    assert runner.main(missing) == 1
    assert "inputs not found" in capsys.readouterr().err

    inside = [*args, "--overwrite", "--work-dir", str(synthetic_inputs["anchorages_dir"] / "w")]
    assert runner.main(inside) == 1
    assert "invalid configuration" in capsys.readouterr().err

    assert runner._parse_scale("full") is None and runner._parse_scale("10") == 10
    with pytest.raises(Exception, match="integer or 'full'"):
        runner._parse_scale("ten")
    with pytest.raises(Exception, match=">= 1"):
        runner._parse_scale("0")


def test_cli_is_untouched_by_harness_import() -> None:
    """Importing the harness must not change CLI behaviour (smoke: --version exits 0)."""
    with pytest.raises(SystemExit) as exc:
        cli_main(["--version"])
    assert exc.value.code == 0
