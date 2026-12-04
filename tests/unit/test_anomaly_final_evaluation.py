"""Unit tests for the ML-05 stage 4 guards and ML-03 v1.2 section 8 decision rules."""

from __future__ import annotations

import hashlib
import math
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from aegismar.anomaly.evaluation import cluster_bootstrap
from aegismar.anomaly.final_evaluation import (
    BootstrapSummary,
    FrozenArtefactError,
    bootstrap_p_value,
    check_output_unused,
    holm_bonferroni,
    hypothesis_decisions,
    one_sided_lower_bound,
    paired_cluster_bootstrap,
    sha256_file,
    verify_file_hashes,
)


# ======================================================================= frozen-artefact guards
def test_sha256_file_and_verify_file_hashes(tmp_path: Path) -> None:
    (tmp_path / "models").mkdir()
    (tmp_path / "thresholds.json").write_bytes(b"{}")
    (tmp_path / "models" / "m.pkl").write_bytes(b"model")
    expected = {
        "thresholds.json": hashlib.sha256(b"{}").hexdigest(),
        "models/m.pkl": hashlib.sha256(b"model").hexdigest(),
    }
    assert sha256_file(tmp_path / "thresholds.json") == expected["thresholds.json"]
    verify_file_hashes(tmp_path, expected)  # no exception

    (tmp_path / "models" / "m.pkl").write_bytes(b"refitted")
    with pytest.raises(FrozenArtefactError, match="models/m.pkl"):
        verify_file_hashes(tmp_path, expected)
    with pytest.raises(FrozenArtefactError, match="missing"):
        verify_file_hashes(tmp_path, {"absent.json": "0" * 64})


def test_check_output_unused(tmp_path: Path) -> None:
    check_output_unused(tmp_path / "new")  # does not exist yet
    (tmp_path / "empty").mkdir()
    check_output_unused(tmp_path / "empty")
    (tmp_path / "empty" / "metrics.json").write_text("{}")
    with pytest.raises(FrozenArtefactError, match="run once"):
        check_output_unused(tmp_path / "empty")


# ======================================================================= paired bootstrap
def test_paired_bootstrap_matches_cluster_bootstrap_and_is_paired() -> None:
    groups = ["a", "a", "b", "c", "c", "c", "d"]
    values = np.asarray([1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0])

    def mean(idx: np.ndarray[Any, Any]) -> float:
        return float(values[idx].mean())

    def twice(idx: np.ndarray[Any, Any]) -> float:
        return 2.0 * float(values[idx].mean())

    boot = paired_cluster_bootstrap(groups, {"mean": mean, "twice": twice}, n_boot=200, seed=7)
    np.testing.assert_array_equal(boot["mean"], cluster_bootstrap(groups, mean, 200, 7))
    np.testing.assert_allclose(boot["twice"], 2.0 * boot["mean"])  # same resamples


def test_paired_bootstrap_resamples_whole_vessels() -> None:
    groups = ["a", "a", "a", "b"]
    sizes = paired_cluster_bootstrap(groups, {"n": lambda idx: float(len(idx))}, n_boot=100)["n"]
    assert set(sizes.tolist()) <= {2.0, 4.0, 6.0}  # 2 vessels drawn: b+b, a+b or a+a


# ======================================================================= section 8 rules
def test_one_sided_lower_bound_and_p_value() -> None:
    boot = np.arange(1, 101, dtype=np.float64)  # 1..100
    assert one_sided_lower_bound(boot) == pytest.approx(np.percentile(boot, 5.0))
    assert bootstrap_p_value(boot) == pytest.approx(1 / 101)  # no replicate <= 0

    with_nan = np.asarray([-1.0, 0.0, 1.0, 2.0, math.nan])
    assert bootstrap_p_value(with_nan) == pytest.approx((1 + 2) / (4 + 1))
    assert math.isnan(one_sided_lower_bound(np.asarray([math.nan])))
    assert math.isnan(bootstrap_p_value(np.asarray([math.nan])))


def test_holm_bonferroni_step_down() -> None:
    assert holm_bonferroni({"x": 0.01, "y": 0.04}) == {"x": True, "y": True}
    # smallest p must beat alpha/2; the second then alpha/1
    assert holm_bonferroni({"x": 0.03, "y": 0.04}) == {"x": False, "y": False}
    assert holm_bonferroni({"x": 0.02, "y": 0.06}) == {"x": True, "y": False}
    assert holm_bonferroni({"x": math.nan, "y": 0.001}) == {"x": False, "y": True}


def _summary(point: float, lower: float, p: float) -> BootstrapSummary:
    return BootstrapSummary(point, lower, p, 2000, 2000)


def test_hypothesis_decisions() -> None:
    d = hypothesis_decisions(
        _summary(0.3, 0.2, 0.001), _summary(-0.1, -0.2, 0.9), _summary(0.97, 0.95, 0.0005)
    )
    assert d["H-ML1"]["verdict"] == "supported" and d["H-ML1"]["margin_15pp_claimed"]
    assert d["H-ML2"]["verdict"] == "not established" and not d["H-ML2"]["holm_reject_h0"]
    assert d["H-ML2"]["attribution_criterion_met"]

    # significant but below the 15 pp margin; H-ML2 significant but attribution too low
    d = hypothesis_decisions(
        _summary(0.1, 0.05, 0.001), _summary(0.1, 0.05, 0.01), _summary(0.9, 0.85, 0.0005)
    )
    assert d["H-ML1"]["verdict"] == "supported" and not d["H-ML1"]["margin_15pp_claimed"]
    assert d["H-ML2"]["holm_reject_h0"] and not d["H-ML2"]["attribution_criterion_met"]
    assert d["H-ML2"]["verdict"] == "not established"


def test_bootstrap_summary_of() -> None:
    boot = np.asarray([0.1, 0.2, -0.05, 0.3, math.nan])
    s = BootstrapSummary.of(0.15, boot)
    assert s.n_boot == 5 and s.n_finite == 4
    assert s.p_value == pytest.approx(2 / 5)
    assert s.to_dict()["point"] == 0.15
