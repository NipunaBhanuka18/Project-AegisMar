"""Tests for the W8-02 report scripts (``scripts/w8_02_figures.py``, ``scripts/reproduce.py``).

The data-extraction and validation logic runs without matplotlib. The chart-rendering test
needs the optional ``report`` extra and is skipped when matplotlib is not installed (as in CI).
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCALES = ("10000", "50000", "100000", "full")
PROVIDERS = ("balltree", "h3_r7", "h3_r8", "h3_r9")


def _load(name: str) -> ModuleType:
    path = REPO_ROOT / "scripts" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"_w8_02_{name}", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


figures = _load("w8_02_figures")
reproduce = _load("reproduce")


def _comparison(block: str, scale: str, metric: str, value: float) -> dict[str, Any]:
    return {
        "block": block,
        "scale_label": scale,
        "metric": metric,
        "balltree_mean_s": value * 1.1,
        "h3_mean_s": value,
        "per_trial_speedup_mean": 1.1,
        "per_trial_speedup_ci95": [1.0, 1.2],
        "ratio_of_means_speedup": 1.1,
        "p_value_exact_sign_flip": 0.001953125,
        "p_value_holm": 0.0078125 if metric == "total_time_s" and "primary" in block else None,
    }


def _w3_section() -> dict[str, Any]:
    blocks = []
    for block in ("primary_h3_r8", "sensitivity_h3_r7", "sensitivity_h3_r9"):
        scales = []
        for i, scale in enumerate(SCALES):
            paired: dict[str, Any] = {"ratio_of_means_speedup": 0.8 + 0.1 * i}
            if block != "primary_h3_r8":
                paired = {"total_time_s": paired}
            scales.append({"scale_label": scale, "paired_comparison": paired})
        blocks.append({"block": block, "scales": scales})
    diag_runs = [
        {"provider": p, "candidates_evaluated": 1000 * (i + 1), "unique_occupied_cells": 10 * i}
        for i, p in enumerate(PROVIDERS)
    ]
    for run in diag_runs[1:]:
        run["h3_k_ring"] = 1
    return {
        "benchmark": "w3_02_balltree_vs_h3",
        "status": "completed",
        "started_at_utc": "2026-11-28T10:00:00Z",
        "provenance": {"environment": {"runtime": {"git_commit_sha": "379ec16" + "0" * 33}}},
        "phase_1_correctness": {"all_parity_checks_passed": True},
        "phase_2_timed_trials": {"all_trial_integrity_checks_passed": True, "blocks": blocks},
        "phase_3_peak_memory": {
            "scales": [
                {
                    "scale_label": s,
                    "runs": [{"provider": p, "peak_tracemalloc_mib": 10.0 + j} for p in PROVIDERS],
                }
                for j, s in enumerate(SCALES)
            ]
        },
        "phase_4_stage_diagnostics": {"scales": [{"scale_label": "full", "runs": diag_runs}]},
    }


def _w8_01_record(*, dirty: bool = False) -> dict[str, Any]:
    comparisons = []
    for block in ("primary_h3_r8", "sensitivity_h3_r7", "sensitivity_h3_r9"):
        for scale in SCALES:
            for metric, value in (
                ("build_time_s", 0.01),
                ("query_and_prune_time_s", 1.0),
                ("clustering_time_s", 0.02),
                ("total_time_s", 1.03),
            ):
                comparisons.append(_comparison(block, scale, metric, value))
    latency = {"median": 10.0, "p95": 12.0, "max": 15.0}
    return {
        "benchmark": "w8_01_pipeline_api_h1",
        "status": "completed",
        "started_at_utc": "2026-12-09T08:11:11Z",
        "environment": {"runtime": {"git_commit_sha": "e324f74" + "0" * 33, "git_dirty": dirty}},
        "checks": {"stage_outputs_identical_across_runs": True, "h1_completed": True},
        "pipeline_stages": [
            {"stage": "ingest", "wall_time_s": {"median": 3.0, "min": 2.9, "max": 3.5}},
            {"stage": "store_build", "wall_time_s": {"median": 0.25, "min": 0.2, "max": 0.3}},
        ],
        "api": {
            "endpoints": {
                "health": {"path": "/health", "latency_ms": latency},
                "anomalies": {"path": "/api/v1/anomalies", "latency_ms": latency},
            }
        },
        "h1_significance": {"comparisons": comparisons},
        "h1_w3_02_record": _w3_section(),
    }


def _write(path: Path, record: dict[str, Any]) -> str:
    path.write_text(json.dumps(record), encoding="utf-8")
    return hashlib.sha256(path.read_bytes()).hexdigest()


# --------------------------------------------------------------------------- extraction


def test_h1_speedups_returns_every_scale_in_order() -> None:
    points = figures.h1_speedups(_w8_01_record(), "primary_h3_r8")
    assert [p.scale for p in points] == list(SCALES)
    assert points[-1].mean == 1.1
    assert (points[-1].ci_low, points[-1].ci_high) == (1.0, 1.2)
    assert points[-1].p_holm == 0.0078125
    sensitivity = figures.h1_speedups(_w8_01_record(), "sensitivity_h3_r7")
    assert all(p.p_holm is None for p in sensitivity)


def test_h1_speedups_rejects_missing_scale() -> None:
    record = _w8_01_record()
    record["h1_significance"]["comparisons"] = [
        c for c in record["h1_significance"]["comparisons"] if c["scale_label"] != "full"
    ]
    with pytest.raises(figures.RecordError, match="full"):
        figures.h1_speedups(record, "primary_h3_r8")


def test_r8_ratio_of_means_reads_w3_02_and_embedded_records() -> None:
    expected = {s: pytest.approx(0.8 + 0.1 * i) for i, s in enumerate(SCALES)}
    assert figures.r8_ratio_of_means(_w3_section()) == expected
    assert figures.r8_ratio_of_means(_w8_01_record()) == expected


def test_component_memory_diagnostics_stage_and_api_extraction() -> None:
    record = _w8_01_record()
    components = figures.component_means(record)
    assert components["full"]["h3_r8"] == {
        "build_time_s": 0.01,
        "query_and_prune_time_s": 1.0,
        "clustering_time_s": 0.02,
    }
    assert components["full"]["balltree"]["query_and_prune_time_s"] == pytest.approx(1.1)
    memory = figures.peak_memory_mib(record)
    assert memory["h3_r9"] == {"10000": 10.0, "50000": 11.0, "100000": 12.0, "full": 13.0}
    diag = figures.full_scale_diagnostics(record)
    assert list(diag) == list(PROVIDERS)
    assert diag["h3_r8"]["unique_occupied_cells"] == 20
    assert figures.stage_timings(record)[0] == ("ingest", 3.0, 2.9, 3.5)
    assert figures.api_latencies(record)[1] == ("/api/v1/anomalies", 10.0, 12.0, 15.0)


def test_component_means_rejects_incomplete_record() -> None:
    record = _w8_01_record()
    record["h1_significance"]["comparisons"] = [
        c for c in record["h1_significance"]["comparisons"] if c["metric"] != "clustering_time_s"
    ]
    with pytest.raises(figures.RecordError, match="incomplete"):
        figures.component_means(record)


# --------------------------------------------------------------------------- validation


def test_validate_w8_01_record_accepts_clean_completed_run() -> None:
    figures.validate_w8_01_record(_w8_01_record(), require_clean=True)
    figures.validate_w8_01_record(_w8_01_record(dirty=True), require_clean=False)


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda r: r.update(status="failed"), "status"),
        (lambda r: r["checks"].update(h1_completed=False), "h1_completed"),
        (lambda r: r.update(checks={}), "none recorded"),
        (lambda r: r["environment"]["runtime"].update(git_dirty=True), "dirty"),
        (lambda r: r.update(benchmark="other"), "not a W8-01 record"),
    ],
)
def test_validate_w8_01_record_rejects_bad_runs(mutate: Any, message: str) -> None:
    record = _w8_01_record()
    mutate(record)
    with pytest.raises(figures.RecordError, match=message):
        figures.validate_w8_01_record(record, require_clean=True)


def test_validate_w3_02_record_rejects_failed_parity() -> None:
    figures.validate_w3_02_record(_w3_section())
    record = _w3_section()
    record["phase_1_correctness"]["all_parity_checks_passed"] = False
    with pytest.raises(figures.RecordError, match="parity"):
        figures.validate_w3_02_record(record)


# --------------------------------------------------------------------------- figures CLI


def test_figures_main_refuses_uncited_records(tmp_path: Path, capsys: Any) -> None:
    primary = tmp_path / "primary.json"
    _write(primary, _w8_01_record())
    code = figures.main(
        [
            "--primary",
            str(primary),
            "--secondary",
            str(tmp_path / "missing.json"),
            "--w3-02",
            str(tmp_path / "missing.json"),
            "--out-dir",
            str(tmp_path / "out"),
        ]
    )
    assert code == figures.EXIT_CHECKS_FAILED
    assert "reports cite" in capsys.readouterr().err
    assert not (tmp_path / "out").exists()


def test_figures_main_reports_missing_primary(tmp_path: Path) -> None:
    code = figures.main(["--primary", str(tmp_path / "none.json")])
    assert code == figures.EXIT_USAGE_ERROR


def test_figures_main_renders_all_seven_charts_deterministically(tmp_path: Path) -> None:
    pytest.importorskip("matplotlib")
    primary = tmp_path / "primary.json"
    secondary = tmp_path / "secondary.json"
    w3 = tmp_path / "w3.json"
    _write(primary, _w8_01_record())
    _write(secondary, _w8_01_record(dirty=True))
    _write(w3, _w3_section())
    argv = [
        "--primary",
        str(primary),
        "--secondary",
        str(secondary),
        "--w3-02",
        str(w3),
        "--allow-other-records",
    ]
    out1, out2 = tmp_path / "a", tmp_path / "b"
    assert figures.main([*argv, "--out-dir", str(out1)]) == figures.EXIT_OK
    assert figures.main([*argv, "--out-dir", str(out2)]) == figures.EXIT_OK
    files = sorted(p.name for p in out1.iterdir())
    assert files == sorted(figures.FIGURE_FILES)
    for name in files:
        data = (out1 / name).read_bytes()
        assert data.startswith(b"\x89PNG")
        assert data == (out2 / name).read_bytes()


# --------------------------------------------------------------------------- reproduce CLI


def test_reproduce_refuses_to_run_outside_repo_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    assert reproduce.main(["--charts-only"]) == reproduce.EXIT_USAGE_ERROR


def test_reproduce_never_overwrites_existing_outputs(tmp_path: Path) -> None:
    (tmp_path / "ingest").mkdir()
    result = reproduce.step_reingest(tmp_path)
    assert not result.ok
    assert "already exists" in result.detail
    (tmp_path / "w3_02_benchmark_results.json").write_text("{}", encoding="utf-8")
    assert not reproduce.step_w3_02(tmp_path).ok
    (tmp_path / "w8_01_benchmark_results.json").write_text("{}", encoding="utf-8")
    assert not reproduce.step_w8_01(tmp_path, tmp_path / "anomalies.geojson").ok


def test_reproduce_parser_defaults_are_read_only() -> None:
    args = reproduce.build_parser().parse_args([])
    assert not (args.reingest or args.run_w3_02 or args.run_w8_01 or args.release_check)
    assert Path(args.repro_dir) == reproduce.DEFAULT_REPRO_DIR
    assert reproduce.EXPECTED_FILE_SHA256 == (
        "bdde2581302270a9e2c99a1a7aa1819a0bd1a24fbf6384458cfd8a81229eaf48"
    )
