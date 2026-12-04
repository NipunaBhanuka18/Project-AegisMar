"""Single final test-day evaluation support (ML-03 v1.2 sections 3.4, 8 and 10 step 6).

This module holds the pieces of the ML-05 stage 4 evaluation that are not part of the frozen
scoring pipeline (``features``, ``rules``, ``models``, ``evaluation``):

- integrity guards for the frozen artefacts (SHA-256 of thresholds and fitted models);
- the paired vessel-cluster bootstrap with several statistics evaluated on the same resamples;
- the section 8 decision rules: one-sided bootstrap lower bounds, bootstrap p-values and
  Holm-Bonferroni across the two hypothesis tests.
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

FloatArr = NDArray[np.float64]
IntArr = NDArray[np.int64]

FREEZE_TAG: str = "ml05-freeze-v1"  # ML-03 section 10 step 5
HOLM_ALPHA: float = 0.05
ONE_SIDED_CONFIDENCE: float = 0.95
H_ML1_MARGIN: float = 0.15  # 15 percentage points of F1
H_ML2_ATTRIBUTION_MIN: float = 0.90


class FrozenArtefactError(RuntimeError):
    """A frozen artefact, input or code file differs from what was frozen; refuse to evaluate."""


def sha256_file(path: Path | str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def verify_file_hashes(root: Path | str, expected: Mapping[str, str]) -> None:
    """Raise :class:`FrozenArtefactError` unless every ``root/relative`` file has its hash."""
    base = Path(root)
    problems: list[str] = []
    for rel, digest in sorted(expected.items()):
        p = base / rel
        if not p.is_file():
            problems.append(f"{rel}: missing")
            continue
        actual = sha256_file(p)
        if actual != digest:
            problems.append(f"{rel}: sha256 {actual} != frozen {digest}")
    if problems:
        raise FrozenArtefactError("frozen artefacts changed: " + "; ".join(problems))


def check_output_unused(output: Path | str) -> None:
    """The final evaluation runs once: refuse an output directory that already has content."""
    out = Path(output)
    if out.exists() and any(out.iterdir()):
        raise FrozenArtefactError(
            f"{out} is not empty; the final evaluation is run once (ML-03 section 3.3)."
        )


def paired_cluster_bootstrap(
    groups: Sequence[str],
    statistics: Mapping[str, Callable[[IntArr], float]],
    n_boot: int = 2000,
    seed: int = 42,
) -> dict[str, FloatArr]:
    """Vessel-cluster bootstrap applying every statistic to the same resamples (ML-03 section 8).

    Uses the same resampling scheme and random stream as
    :func:`aegismar.anomaly.evaluation.cluster_bootstrap`, so a single statistic gives an
    identical distribution.
    """
    ids = np.asarray(groups, dtype=object)
    uniq, inverse = np.unique(ids, return_inverse=True)
    rows_of = [np.flatnonzero(inverse == g) for g in range(uniq.size)]
    rng = np.random.default_rng(seed)
    out = {name: np.empty(n_boot, dtype=np.float64) for name in statistics}
    for b in range(n_boot):
        pick = rng.integers(0, uniq.size, size=uniq.size)
        idx = np.concatenate([rows_of[int(g)] for g in pick])
        for name, stat in statistics.items():
            out[name][b] = stat(idx)
    return out


def one_sided_lower_bound(boot: FloatArr, confidence: float = ONE_SIDED_CONFIDENCE) -> float:
    """Percentile lower bound: the ``1 - confidence`` quantile of the finite replicates."""
    finite = boot[np.isfinite(boot)]
    if finite.size == 0:
        return math.nan
    return float(np.percentile(finite, 100.0 * (1.0 - confidence)))


def bootstrap_p_value(boot: FloatArr) -> float:
    """One-sided p-value for H0: statistic <= 0, as (1 + #{replicates <= 0}) / (B + 1)."""
    finite = boot[np.isfinite(boot)]
    if finite.size == 0:
        return math.nan
    return float((1 + int((finite <= 0).sum())) / (finite.size + 1))


def holm_bonferroni(p_values: Mapping[str, float], alpha: float = HOLM_ALPHA) -> dict[str, bool]:
    """Holm step-down rejections at family-wise level ``alpha``; NaN p-values never reject."""
    names = sorted(p_values, key=lambda k: math.inf if math.isnan(p_values[k]) else p_values[k])
    m = len(names)
    rejected = dict.fromkeys(p_values, False)
    for i, name in enumerate(names):
        p = p_values[name]
        if math.isnan(p) or p > alpha / (m - i):
            break
        rejected[name] = True
    return rejected


@dataclass(frozen=True)
class BootstrapSummary:
    point: float
    lower_bound_95: float
    p_value: float
    n_boot: int
    n_finite: int

    @classmethod
    def of(cls, point: float, boot: FloatArr) -> BootstrapSummary:
        return cls(
            point,
            one_sided_lower_bound(boot),
            bootstrap_p_value(boot),
            int(boot.size),
            int(np.isfinite(boot).sum()),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "point": self.point,
            "one_sided_95_lower_bound": self.lower_bound_95,
            "bootstrap_p_value": self.p_value,
            "n_boot": self.n_boot,
            "n_finite_replicates": self.n_finite,
        }


def hypothesis_decisions(
    h_ml1_delta_f1: BootstrapSummary,
    h_ml2_delta_pr_auc: BootstrapSummary,
    m1_attribution: BootstrapSummary,
    alpha: float = HOLM_ALPHA,
) -> dict[str, Any]:
    """Apply the ML-03 section 8 decision rules to the bootstrap summaries.

    - H-ML1: H0 (delta F1 <= 0) rejected under Holm; the >= 15 pp margin is claimed only if the
      one-sided 95% lower bound is >= 0.15.
    - H-ML2: H0 (delta PR-AUC <= 0) rejected under Holm, and M1's attribution accuracy has a
      one-sided 95% lower bound >= 0.90. Both are needed for the hypothesis to be supported.
    A non-rejection is reported as "not established", never as evidence of no difference.
    """
    holm = holm_bonferroni(
        {"H-ML1": h_ml1_delta_f1.p_value, "H-ML2": h_ml2_delta_pr_auc.p_value}, alpha
    )
    margin = h_ml1_delta_f1.lower_bound_95 >= H_ML1_MARGIN
    attribution_ok = m1_attribution.lower_bound_95 >= H_ML2_ATTRIBUTION_MIN

    def verdict(ok: bool) -> str:
        return "supported" if ok else "not established"

    return {
        "alpha": alpha,
        "H-ML1": {
            "delta_f1_r1_minus_b0": h_ml1_delta_f1.to_dict(),
            "holm_reject_h0": holm["H-ML1"],
            "margin_15pp_claimed": bool(holm["H-ML1"] and margin),
            "verdict": verdict(holm["H-ML1"]),
        },
        "H-ML2": {
            "delta_pr_auc_m1_minus_r1": h_ml2_delta_pr_auc.to_dict(),
            "holm_reject_h0": holm["H-ML2"],
            "m1_attribution_accuracy": m1_attribution.to_dict(),
            "attribution_criterion_met": attribution_ok,
            "verdict": verdict(holm["H-ML2"] and attribution_ok),
        },
    }
