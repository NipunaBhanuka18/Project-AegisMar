"""ML-05 stage 4: single final evaluation on the held-out test days (ML-03 v1.2 §10, step 6).

Nothing is fitted or tuned here. Models, thresholds and the B0 grid point come from the frozen
stage 3 output (``thresholds.json`` and ``models/``), and every frozen artefact is checked by
SHA-256 before anything else happens.

Guards (all modes):
1. Frozen artefacts: ``thresholds.json``, ``metadata.json`` and the three model pickles match the
   SHA-256 values recorded at the freeze.
2. Frozen code: ``features.py``, ``rules.py``, ``models.py`` and ``evaluation.py`` are identical to
   the freeze commit (working tree compared, so uncommitted edits are caught too).
3. DEV inputs: same file SHA-256 as stage 3, and the rebuilt DEV partition has the frozen hash.
4. Reproduction check: clean DEV-val windows rescored with the frozen models (and B0 at the frozen
   grid point) must equal the stage 3 clean predictions exactly. This proves the rebuilt F10
   medians and the loaded models are the frozen ones, without touching any test-day data.

Modes:
- ``rehearsal`` (default): ``--test-input`` must NOT be a test day (the firewall is enforced); used
  to dry-run the whole pipeline, e.g. on D0B. Results are labelled REHEARSAL and are not findings.
- ``final``: requires ``--confirm-final-evaluation``, a clean git tree, the ``ml05-freeze-v1`` tag
  on the freeze commit, an empty output directory, and exactly the two test days with their
  recorded file SHA-256. This is the only code path that lifts the test-day firewall.

Evaluation (ML-03 v1.2): perturbations are injected into every test-day vessel. The primary
population is vessels whose MMSI is not in DEV-train (section 3.5); the secondary is all vessels.
Headline configs x seeds 1000-1009 and sweeps x seeds 1000-1002, per day and pooled. Primary
metric PR-AUC on eligible-context windows; P/R/F1 at the frozen thresholds; the test-day optimum
only as a labelled oracle bound; clean false alarms on all windows; attribution; negative control;
section 7 diagnostics; and the section 8 hypothesis tests (paired vessel-cluster bootstrap,
B = 2000, seed 42, Holm-Bonferroni).

Usage (rehearsal on D0B; touches no test data):
    uv run python experiments/anomaly/ml05_test_evaluation.py --mode rehearsal \
        --dev-input data/processed/lalb_20250101_v1_1/cleaned_ais.parquet \
                    data/processed/lalb_20250108/cleaned_ais.parquet \
        --test-input data/processed/lalb_20250108/cleaned_ais.parquet \
        --output experiments/outputs/anomaly/ml05_rehearsal --smoke

Final (only with the Track B lead's explicit go-ahead):
    uv run python experiments/anomaly/ml05_test_evaluation.py --mode final \
        --confirm-final-evaluation \
        --dev-input data/processed/lalb_20250101_v1_1/cleaned_ais.parquet \
                    data/processed/lalb_20250108/cleaned_ais.parquet \
        --test-input data/processed/lalb_20250114_v1_1/cleaned_ais.parquet \
                     data/processed/lalb_20250122_v1_1/cleaned_ais.parquet \
        --output experiments/outputs/anomaly/ml05_test_final --workers 3
"""

from __future__ import annotations

import argparse
import json
import math
import pickle
import platform
import subprocess
import sys
import time
from collections import defaultdict
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
import sklearn

from aegismar.anomaly.evaluation import (
    EXPECTED_FACTORS,
    HEADLINE_CONFIGS,
    HEADLINE_SEEDS,
    LABEL_POSITIVE,
    SWEEP_CONFIGS,
    SWEEP_SEEDS,
    TEST_DAYS,
    Injection,
    PerturbationConfig,
    TestDayFirewallError,
    alerts,
    attribution_accuracy,
    best_f1_threshold,
    check_test_day_firewall,
    cluster_bootstrap,
    confusion_at,
    eligible_context_windows,
    eligible_rows,
    event_recall,
    label_windows,
    merge_incidents,
    perturb_dataset,
    pr_auc,
    preexisting_flagged_rows,
    roc_auc,
    split_vessels,
    vessel_attributes,
)
from aegismar.anomaly.features import (
    FEATURE_SPEC_VERSION,
    FeatureResult,
    detect_outage_windows,
    extract_features,
    fit_expected_intervals,
    prepare_observations,
)
from aegismar.anomaly.final_evaluation import (
    FREEZE_TAG,
    BootstrapSummary,
    FrozenArtefactError,
    check_output_unused,
    hypothesis_decisions,
    paired_cluster_bootstrap,
    sha256_file,
    verify_file_hashes,
)
from aegismar.anomaly.models import (
    B0_GRID,
    NoiseLabels,
    b0_window_scores,
    build_dataset,
    clustering_inputs_equal,
    grid_points,
    noise_labels_for_grid,
    remap_noise_labels,
    with_source_rows,
)
from aegismar.ingestion import compute_content_fingerprint

EVALUATION_PROTOCOL = "ml-03-v1.2"
CLEAN = "CLEAN"
POOLED = "pooled"
METHOD_COLUMN = {"R1": "r1", "R1_lin": "r1_lin", "M1": "m1", "M2": "m2", "B0": "b0"}

# SHA-256 of the frozen stage 3 artefacts (EXP-ML05-DEV-VALIDATION, commit 9ee56b4).
FROZEN_COMMIT = "9ee56b4f834dc8b485c61661e7d95f469d92bece"
FROZEN_SHA256 = {
    "thresholds.json": "2f166d344ac2ed97b6f445aa64358341648e91fb79a97d4fce2e1ecfc6f07dd6",
    "metadata.json": "29f6bdd628e064d471f55c12bc5009ba77c73596540804c623500d61f36bade4",
    "models/r1.pkl": "1d509d25d9a5eb29973c4ac439246b50947d31579dc612b310f17a42660a15ec",
    "models/m1_isolation_forest.pkl": (
        "ae22c9caa973dd09f86d366e2ee94bb5f6f5543428553f368e4886f3bd64acc8"
    ),
    "models/m2_lof.pkl": "8436f78e316484938379b1ba704f692ea5799f3bbdad242689bad920d02ff609",
}
FROZEN_CODE = tuple(
    f"src/aegismar/anomaly/{m}.py" for m in ("features", "rules", "models", "evaluation")
)
# Test days re-ingested 2026-12-04 from clean main 384a6f8 (ML-03 section 3.4: integrity only).
TEST_INPUT_SHA256 = {
    date(2025, 1, 14): "5b13767f2a48b4fdff76179049375611cf42a17ce24e8294579a01a7718b42f2",
    date(2025, 1, 22): "44d5eda18a64af873c13053df383fb806349e34aecc77abfc0dc4afafae816c5",
}


@dataclass(frozen=True)
class Task:
    config: PerturbationConfig | None  # None = clean copy
    seed: int
    day: int
    headline: bool
    sweep: bool

    @property
    def label(self) -> str:
        return CLEAN if self.config is None else self.config.label


def build_tasks(n_days: int) -> list[Task]:
    """Same copies as stage 3: one clean copy, headline x 10 seeds, sweeps x 3 seeds, per day."""
    keys: dict[tuple[str, int, int], Task] = {}
    for day in range(n_days):
        keys[(CLEAN, 0, day)] = Task(None, 0, day, False, False)
        for cfg in HEADLINE_CONFIGS:
            for seed in HEADLINE_SEEDS:
                keys[(cfg.label, seed, day)] = Task(cfg, seed, day, True, False)
        for cfg in SWEEP_CONFIGS:
            for seed in SWEEP_SEEDS:
                old = keys.get((cfg.label, seed, day))
                keys[(cfg.label, seed, day)] = Task(
                    cfg, seed, day, bool(old and old.headline), True
                )
    return sorted(keys.values(), key=lambda t: (t.day, t.label, t.seed))


def transceiver_by_vessel(table: pa.Table) -> dict[str, str]:
    """Most frequent non-empty transceiver class per MMSI ("" if never reported)."""
    counts: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for m, c in zip(
        table.column("mmsi").to_pylist(),
        table.column("transceiver_class").to_pylist(),
        strict=True,
    ):
        counts[m][c or ""] += 1
    out: dict[str, str] = {}
    for m, by in counts.items():
        named = {k: v for k, v in by.items() if k}
        out[m] = max(sorted(named), key=lambda k: named[k]) if named else ""
    return out


# --------------------------------------------------------------------------- worker side
_CTX: dict[str, Any] = {}


def _init_worker(context_path: str) -> None:
    with open(context_path, "rb") as f:
        ctx = pickle.load(f)
    ctx["tables"] = [pq.read_table(p) for p in ctx["paths"]]
    ctx["clean_datasets"] = [build_dataset(t) for t in ctx["tables"]]
    _CTX.update(ctx)


def score_windows(
    feats: FeatureResult, ctx: dict[str, Any]
) -> dict[str, np.ndarray[Any, np.dtype[Any]]]:
    windows = feats.windows
    r1 = ctx["r1"].score(windows)
    return {
        "r1": r1.composite,
        "r1_lin": r1.linear,
        "primary_factor": np.asarray(r1.primary_factor, dtype=object),
        "m1": ctx["m1"].score(windows),
        "m2": ctx["m2"].score(windows),
    }


def _score_copy(task: Task) -> tuple[pa.Table, dict[str, Any]]:
    t0 = time.perf_counter()
    table: pa.Table = _CTX["tables"][task.day]
    injections: tuple[Injection, ...] = ()
    manifest: dict[str, object] = {"n_injections": 0}
    new_to_orig: dict[int, int] | None = None
    perturbed = table
    if task.config is not None:
        d = perturb_dataset(table, task.config, _CTX["vessels"][task.day], task.seed)
        perturbed, new_to_orig, injections = d.table, d.new_to_original, d.injections
        manifest = d.manifest()
    mapping = new_to_orig if new_to_orig is not None else {}

    outages = detect_outage_windows(prepare_observations(perturbed).timestamp_s)
    feats = extract_features(perturbed, _CTX["expected"], outages)
    windows = feats.windows
    labels, by_inj = label_windows(windows, mapping, injections, _CTX["masked"][task.day])
    eligible = eligible_context_windows(windows, mapping, _CTX["eligible"][task.day])
    scores = score_windows(feats, _CTX)

    clean_labels: list[NoiseLabels] = _CTX["clean_b0"][task.day]
    if new_to_orig is None:
        b0_labels, reused = clean_labels, True
    else:
        dataset = build_dataset(perturbed)
        mapped = with_source_rows(dataset, new_to_orig)
        reused = clustering_inputs_equal(_CTX["clean_datasets"][task.day], mapped)
        if reused:
            orig_to_new = {o: n for n, o in new_to_orig.items()}
            b0_labels = [remap_noise_labels(lab, orig_to_new) for lab in clean_labels]
        else:
            b0_labels = noise_labels_for_grid(dataset, [_CTX["b0_point"]])

    inj_of_window: list[list[str]] = [[] for _ in range(windows.num_rows)]
    for inj_id, ws in by_inj.items():
        for w in ws:
            inj_of_window[w].append(inj_id)

    n = windows.num_rows
    cfg = task.config
    mmsi = windows.column("mmsi").to_pylist()
    dev_train: frozenset[str] = _CTX["dev_train"]
    tclass: dict[str, str] = _CTX["transceiver"][task.day]
    cols: dict[str, Any] = {
        "day": pa.array([_CTX["days"][task.day]] * n, pa.string()),
        "config": pa.array([task.label] * n, pa.string()),
        "kind": pa.array([cfg.kind if cfg else CLEAN] * n, pa.string()),
        "magnitude": pa.array([cfg.magnitude if cfg else 0.0] * n, pa.float64()),
        "seed": pa.array([task.seed] * n, pa.int64()),
        "headline": pa.array([task.headline] * n, pa.bool_()),
        "sweep": pa.array([task.sweep] * n, pa.bool_()),
        "mmsi": windows.column("mmsi"),
        "primary": pa.array([m not in dev_train for m in mmsi], pa.bool_()),
        "transceiver_class": pa.array([tclass.get(m, "") for m in mmsi], pa.string()),
        "segment_id": windows.column("segment_id"),
        "window_start_utc": windows.column("window_start_utc"),
        "window_end_utc": windows.column("window_end_utc"),
        "motion_state": windows.column("motion_state"),
        "label": pa.array(labels.astype(np.int8), pa.int8()),
        "injection_ids": pa.array(inj_of_window, pa.list_(pa.string())),
        "r1": pa.array(scores["r1"], pa.float64(), from_pandas=True),
        "r1_lin": pa.array(scores["r1_lin"], pa.float64(), from_pandas=True),
        "primary_factor": pa.array(list(scores["primary_factor"]), pa.string()),
        "m1": pa.array(scores["m1"], pa.float64(), from_pandas=True),
        "m2": pa.array(scores["m2"], pa.float64(), from_pandas=True),
        "b0": pa.array(b0_window_scores(windows, b0_labels[0]), pa.float64(), from_pandas=True),
        "eligible_context": pa.array(eligible, pa.bool_()),
    }
    info = {
        "config": task.label,
        "seed": task.seed,
        "day": _CTX["days"][task.day],
        "n_windows": n,
        "n_injections": len(injections),
        "b0_reused_clean": reused,
        "seconds": round(time.perf_counter() - t0, 1),
        "manifest": manifest,
    }
    return pa.table(cols), info


# --------------------------------------------------------------------------- helpers
def git(*args: str) -> tuple[int, str]:
    try:
        r = subprocess.run(["git", *args], capture_output=True, text=True, check=False)
    except OSError:
        return 127, ""
    return r.returncode, r.stdout.strip()


def git_state() -> dict[str, Any]:
    _, commit = git("rev-parse", "HEAD")
    _, branch = git("rev-parse", "--abbrev-ref", "HEAD")
    code, status = git("status", "--porcelain")
    return {"commit": commit, "branch": branch, "dirty": code != 0 or status != ""}


def fcol(table: pa.Table, name: str) -> np.ndarray[Any, np.dtype[np.float64]]:
    return np.asarray(table.column(name).to_numpy(), dtype=np.float64)


def int8col(table: pa.Table, name: str) -> np.ndarray[Any, np.dtype[np.int8]]:
    return np.asarray(table.column(name).to_numpy(), dtype=np.int8)


def where(table: pa.Table, mask: np.ndarray[Any, np.dtype[np.bool_]]) -> pa.Table:
    return table.filter(pa.array(mask, pa.bool_()))


def event_recall_from_rows(
    rows: pa.Table, alert: np.ndarray[Any, np.dtype[np.bool_]]
) -> tuple[int, int]:
    by_inj: dict[str, list[int]] = defaultdict(list)
    days = rows.column("day").to_pylist()
    for w, ids in enumerate(rows.column("injection_ids").to_pylist()):
        for i in ids or []:
            by_inj[f"{days[w]}|{i}"].append(w)
    return event_recall(by_inj, int8col(rows, "label"), alert)


def per_seed_pr_auc(rows: pa.Table, c: str) -> list[float]:
    labels, s = int8col(rows, "label"), fcol(rows, c)
    seeds = np.asarray(rows.column("seed").to_numpy())
    return [pr_auc(labels[seeds == sd], s[seeds == sd]) for sd in HEADLINE_SEEDS]


def mean_sd(values: list[float]) -> tuple[float, float]:
    v = np.asarray(values, dtype=np.float64)
    v = v[np.isfinite(v)]
    if v.size == 0:
        return math.nan, math.nan
    return float(v.mean()), float(v.std(ddof=1)) if v.size > 1 else math.nan


def headline_block(rows: pa.Table, kind: str, thresholds: dict[str, float]) -> dict[str, Any]:
    """ML-03 section 6 metrics for one population, day selection and headline config."""
    labels = int8col(rows, "label")
    known = labels >= 0
    entry: dict[str, Any] = {
        "eligible_context_windows": int(known.sum()),
        "positives": int((labels == LABEL_POSITIVE).sum()),
        "prevalence": float((labels == LABEL_POSITIVE).sum() / max(1, known.sum())),
        "vessels": len(set(rows.column("mmsi").to_pylist())),
    }
    factors = rows.column("primary_factor").to_pylist()
    for m, c in METHOD_COLUMN.items():
        s = fcol(rows, c)
        mean, sd = mean_sd(per_seed_pr_auc(rows, c))
        alert = alerts(s, thresholds[m])
        det, tot = event_recall_from_rows(rows, alert)
        e: dict[str, Any] = {
            "pr_auc_mean": mean,
            "pr_auc_sd": sd,
            "pr_auc_pooled_seeds": pr_auc(labels, s),
            "roc_auc": roc_auc(labels, s),
            "at_frozen_threshold": confusion_at(labels, s, thresholds[m]).to_dict(),
            "oracle_upper_bound_not_a_result": best_f1_threshold(labels, s).to_dict(),
            "event_recall": [det, tot],
        }
        if m != "B0":
            e["attribution"] = list(attribution_accuracy(labels, alert, factors, kind))
        entry[m] = e
    return entry


def negative_control(rows: pa.Table) -> dict[str, Any]:
    labels, b0 = int8col(rows, "label"), fcol(rows, "b0")

    def ratio(idx: np.ndarray[Any, np.dtype[np.int64]]) -> float:
        lab = labels[idx]
        prev = (lab == LABEL_POSITIVE).sum() / max(1, (lab >= 0).sum())
        return pr_auc(lab, b0[idx]) / prev if prev else math.nan

    boot = cluster_bootstrap(rows.column("mmsi").to_pylist(), ratio)
    point = ratio(np.flatnonzero(labels >= 0))
    lo, hi = np.nanpercentile(boot, [2.5, 97.5])
    return {
        "b0_pr_auc_over_prevalence": point,
        "bootstrap_95ci": [float(lo), float(hi)],
        "interval_excludes_1": bool(lo > 1.0 or hi < 1.0),
    }


def clean_false_alarms(
    clean_rows: pa.Table,
    vessel_hours: float,
    attrs: dict[str, tuple[str, bool]],
    thresholds: dict[str, float],
) -> dict[str, Any]:
    starts = [v.timestamp() for v in clean_rows.column("window_start_utc").to_pylist()]
    ends = [v.timestamp() for v in clean_rows.column("window_end_utc").to_pylist()]
    mmsis = clean_rows.column("mmsi").to_pylist()
    cdays = clean_rows.column("day").to_pylist()
    states = clean_rows.column("motion_state").to_pylist()
    out: dict[str, Any] = {"vessel_hours": vessel_hours, "windows": clean_rows.num_rows}
    for m, c in METHOD_COLUMN.items():
        alert = alerts(fcol(clean_rows, c), thresholds[m])
        groups: dict[tuple[str, str], list[int]] = defaultdict(list)
        by_group: dict[str, int] = defaultdict(int)
        by_state: dict[str, int] = defaultdict(int)
        for w in np.flatnonzero(alert):
            groups[(cdays[w], mmsis[w])].append(int(w))
            by_group[attrs[mmsis[w]][0]] += 1
            by_state[str(states[w])] += 1
        incidents = sum(
            merge_incidents([starts[w] for w in ws], [ends[w] for w in ws])
            for ws in groups.values()
        )
        out[m] = {
            "incidents": incidents,
            "per_1000_vessel_hours": 1000.0 * incidents / vessel_hours
            if vessel_hours
            else math.nan,
            "flagged_windows": int(alert.sum()),
            "flagged_windows_by_vessel_group": dict(by_group),
            "flagged_windows_by_motion_state": dict(by_state),
        }
    return out


def segment_vessel_hours(feats: FeatureResult, keep: Callable[[str], bool]) -> float:
    obs, seg = feats.observations, feats.segments
    total = 0.0
    for s in np.unique(seg[seg >= 0]):
        idx = np.flatnonzero(seg == s)
        if keep(str(obs.mmsi[idx[0]])):
            total += (obs.timestamp_s[idx[-1]] - obs.timestamp_s[idx[0]]) / 3600.0
    return total


def hypothesis_tests(rows: pa.Table, thresholds: dict[str, float]) -> dict[str, Any]:
    """ML-03 section 8 on primary, pooled-day, headline, eligible-context windows."""
    labels = int8col(rows, "label")
    known = labels >= 0
    rows, labels = where(rows, known), labels[known]
    y = labels == LABEL_POSITIVE
    r1, b0, m1 = fcol(rows, "r1"), fcol(rows, "b0"), fcol(rows, "m1")
    a_r1, a_b0, a_m1 = (
        alerts(r1, thresholds["R1"]),
        alerts(b0, thresholds["B0"]),
        alerts(m1, thresholds["M1"]),
    )
    kinds = rows.column("kind").to_pylist()
    factor_ok = np.asarray(
        [
            f in EXPECTED_FACTORS[k]
            for f, k in zip(rows.column("primary_factor").to_pylist(), kinds, strict=True)
        ],
        dtype=bool,
    )

    def f1(a: np.ndarray[Any, np.dtype[np.bool_]], idx: Any) -> float:
        yy, aa = y[idx], a[idx]
        tp = int((yy & aa).sum())
        denom = 2 * tp + int((~yy & aa).sum()) + int((yy & ~aa).sum())
        return 2 * tp / denom if denom else math.nan

    def d_f1(idx: Any) -> float:
        return f1(a_r1, idx) - f1(a_b0, idx)

    def d_pr(idx: Any) -> float:
        return pr_auc(labels[idx], m1[idx]) - pr_auc(labels[idx], r1[idx])

    def attribution(idx: Any) -> float:
        tp = y[idx] & a_m1[idx]
        return float(factor_ok[idx][tp].mean()) if tp.any() else math.nan

    everything = np.arange(rows.num_rows)
    boot = paired_cluster_bootstrap(
        rows.column("mmsi").to_pylist(),
        {"d_f1": d_f1, "d_pr": d_pr, "attribution": attribution},
    )
    decisions = hypothesis_decisions(
        BootstrapSummary.of(d_f1(everything), boot["d_f1"]),
        BootstrapSummary.of(d_pr(everything), boot["d_pr"]),
        BootstrapSummary.of(attribution(everything), boot["attribution"]),
    )
    decisions["population"] = {
        "description": "primary (MMSI not in DEV-train), evaluation days pooled, headline configs "
        "and seeds pooled, eligible-context windows with known labels",
        "windows": int(rows.num_rows),
        "positives": int(y.sum()),
        "vessels": len(set(rows.column("mmsi").to_pylist())),
    }
    return decisions


# --------------------------------------------------------------------------- guards
def refuse(code: int, message: str) -> int:
    print(f"Refusing: {message}", file=sys.stderr)
    return code


def reproduction_check(
    clean_dev: list[FeatureResult],
    dev_tables: list[pa.Table],
    dev_days: list[str],
    val: frozenset[str],
    ctx: dict[str, Any],
    frozen_dir: Path,
) -> dict[str, Any]:
    """Rescore clean DEV-val windows and compare with the stage 3 clean predictions."""
    stage3 = pq.read_table(
        frozen_dir / "predictions.parquet",
        filters=[("config", "=", CLEAN)],
        columns=["day", "mmsi", "window_start_utc", "r1", "r1_lin", "m1", "m2"]
        + [f"b0_{ctx['b0_name']}"],
    )
    ours: list[pa.Table] = []
    for feats, table, day in zip(clean_dev, dev_tables, dev_days, strict=True):
        windows = feats.windows
        keep = np.asarray([m in val for m in windows.column("mmsi").to_pylist()])
        s = score_windows(feats, ctx)
        b0 = b0_window_scores(
            windows, noise_labels_for_grid(build_dataset(table), [ctx["b0_point"]])[0]
        )
        ours.append(
            pa.table(
                {
                    "day": pa.array([day] * int(keep.sum()), pa.string()),
                    "mmsi": where(windows, keep).column("mmsi"),
                    "window_start_utc": where(windows, keep).column("window_start_utc"),
                    **{
                        k: pa.array(s[k][keep], pa.float64(), from_pandas=True)
                        for k in ("r1", "r1_lin", "m1", "m2")
                    },
                    "b0": pa.array(b0[keep], pa.float64(), from_pandas=True),
                }
            )
        )
    mine = pa.concat_tables(ours)
    # segment_id is not part of the key: stage 3 numbered segments within the DEV-val rows only,
    # while here the whole day is segmented. A vessel's segments never overlap in time, so
    # (day, mmsi, window start) identifies a window; uniqueness is checked below.
    keys = [("day", "ascending"), ("mmsi", "ascending"), ("window_start_utc", "ascending")]
    a = mine.take(pc.sort_indices(mine, keys))
    b = stage3.take(pc.sort_indices(stage3, keys))
    result: dict[str, Any] = {"windows_rescored": a.num_rows, "stage3_windows": b.num_rows}
    unique = a.group_by([k for k, _ in keys]).aggregate([]).num_rows == a.num_rows
    result["window_keys_unique"] = unique
    same_keys = (
        unique
        and a.num_rows == b.num_rows
        and all(a.column(k).equals(b.column(k)) for k, _ in keys)
    )
    result["window_keys_identical"] = same_keys
    if same_keys:
        for k, other in (
            ("r1", "r1"),
            ("r1_lin", "r1_lin"),
            ("m1", "m1"),
            ("m2", "m2"),
            ("b0", f"b0_{ctx['b0_name']}"),
        ):
            x, z = fcol(a, k), fcol(b, other)
            result[f"{k}_identical"] = bool(np.array_equal(x, z, equal_nan=True))
    result["passed"] = bool(
        same_keys and all(v for k, v in result.items() if k.endswith("_identical"))
    )
    return result


# --------------------------------------------------------------------------- main
def main() -> int:  # noqa: C901 - linear pipeline, kept in one place for auditability
    ap = argparse.ArgumentParser(description="ML-05 stage 4 single final test-day evaluation")
    ap.add_argument("--mode", choices=("rehearsal", "final"), default="rehearsal")
    ap.add_argument("--confirm-final-evaluation", action="store_true")
    ap.add_argument("--dev-input", type=Path, nargs="+", required=True)
    ap.add_argument("--test-input", type=Path, nargs="+", required=True)
    ap.add_argument(
        "--frozen-dir", type=Path, default=Path("experiments/outputs/anomaly/ml05_validation")
    )
    ap.add_argument("--output", type=Path, required=True)
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument(
        "--smoke", action="store_true", help="rehearsal only: clean copy + seed 1000 per headline"
    )
    args = ap.parse_args()
    started = time.perf_counter()
    final = args.mode == "final"
    experiment_id = "EXP-ML05-TEST-FINAL" if final else "EXP-ML05-TEST-REHEARSAL"

    # ---- guards that need no data
    if final and not args.confirm_final_evaluation:
        return refuse(2, "--mode final needs --confirm-final-evaluation (ML-03 section 3.4)")
    if final and args.smoke:
        return refuse(2, "--smoke is not allowed in final mode")
    try:
        verify_file_hashes(args.frozen_dir, FROZEN_SHA256)
        if final:
            check_output_unused(args.output)
        elif (args.output / "metrics.json").exists():
            raise FrozenArtefactError(f"{args.output} already holds results")
    except FrozenArtefactError as exc:
        return refuse(3, str(exc))
    code, diff = git("diff", "--name-only", FROZEN_COMMIT, "--", *FROZEN_CODE)
    if code != 0 or diff:
        return refuse(3, f"frozen code differs from {FROZEN_COMMIT[:7]}: {diff or 'git error'}")
    gstate = git_state()
    if final:
        if gstate["dirty"]:
            return refuse(3, "final mode needs a clean git working tree")
        code, tagged = git("rev-parse", f"{FREEZE_TAG}^{{commit}}")
        if code != 0 or tagged != FROZEN_COMMIT:
            return refuse(3, f"tag {FREEZE_TAG} missing or not on {FROZEN_COMMIT[:7]}")

    frozen = json.loads((args.frozen_dir / "thresholds.json").read_text(encoding="utf-8"))
    frozen_meta = json.loads((args.frozen_dir / "metadata.json").read_text(encoding="utf-8"))
    if frozen.get("evaluation_protocol") != EVALUATION_PROTOCOL:
        return refuse(3, "frozen thresholds were made under a different protocol")

    # ---- DEV inputs (never test days)
    dev_days: list[str] = []
    for p in args.dev_input:
        try:
            dev_days.append(",".join(d.isoformat() for d in check_test_day_firewall(p)))
        except TestDayFirewallError as exc:
            return refuse(2, str(exc))
    dev_sha = [sha256_file(p) for p in args.dev_input]
    if dev_sha != [i["file_sha256"] for i in frozen_meta["inputs"]]:
        return refuse(3, "DEV inputs differ from the stage 3 inputs")

    # ---- test inputs: firewall enforced in rehearsal, lifted only in final mode
    test_days: list[str] = []
    for p in args.test_input:
        try:
            covered = check_test_day_firewall(p, override=final)
        except TestDayFirewallError as exc:
            return refuse(2, f"{exc} Use --mode final only with the explicit go-ahead.")
        if final:
            if len(covered) != 1 or covered[0] not in TEST_INPUT_SHA256:
                return refuse(2, f"{p} is not exactly one test day")
            if sha256_file(p) != TEST_INPUT_SHA256[covered[0]]:
                return refuse(3, f"{p} differs from the integrity-checked test-day file")
        test_days.append(",".join(d.isoformat() for d in covered))
    if final and sorted(test_days) != sorted(d.isoformat() for d in TEST_DAYS):
        return refuse(2, "final mode needs exactly the two test days T1 and T2")

    # ---- rebuild DEV partition and F10 medians, load frozen models
    dev_tables = [pq.read_table(p) for p in args.dev_input]
    partition = split_vessels(dev_tables)
    if partition.partition_hash != frozen["partition_sha256"]:
        return refuse(3, f"DEV partition hash {partition.partition_hash} differs from frozen")
    dev_train, val = frozenset(partition.train), frozenset(partition.val)
    expected = fit_expected_intervals([prepare_observations(t) for t in dev_tables], dev_train)
    models = {
        k: pickle.loads((args.frozen_dir / "models" / f).read_bytes())
        for k, f in (("r1", "r1.pkl"), ("m1", "m1_isolation_forest.pkl"), ("m2", "m2_lof.pkl"))
    }
    b0_name = frozen["b0_selected_grid_point"]
    b0_point = dict(zip(grid_points(), B0_GRID, strict=True))[b0_name]
    thresholds: dict[str, float] = {m: float(v) for m, v in frozen["thresholds"].items()}
    ctx: dict[str, Any] = {**models, "b0_point": b0_point, "b0_name": b0_name}

    clean_dev = [extract_features(t, expected_intervals=expected) for t in dev_tables]
    repro = reproduction_check(clean_dev, dev_tables, dev_days, val, ctx, args.frozen_dir)
    print(f"[{time.perf_counter() - started:.0f}s] reproduction check: {repro}", flush=True)
    if not repro["passed"]:
        return refuse(4, "frozen pipeline does not reproduce the stage 3 clean predictions")

    # ---- score the evaluation days (perturbations injected into every vessel)
    test_tables = [pq.read_table(p) for p in args.test_input]
    out = args.output
    out.mkdir(parents=True, exist_ok=True)
    context = {
        "paths": [str(p) for p in args.test_input],
        "days": test_days,
        "vessels": [sorted(set(t.column("mmsi").to_pylist())) for t in test_tables],
        "dev_train": dev_train,
        "expected": expected,
        **ctx,
        "clean_b0": [noise_labels_for_grid(build_dataset(t), [b0_point]) for t in test_tables],
        "masked": [preexisting_flagged_rows(t) for t in test_tables],
        "eligible": [eligible_rows(t) for t in test_tables],
        "transceiver": [transceiver_by_vessel(t) for t in test_tables],
    }
    context_path = out / "_worker_context.pkl"
    context_path.write_bytes(pickle.dumps(context))
    tasks = build_tasks(len(test_tables))
    if args.smoke:
        tasks = [t for t in tasks if t.config is None or (t.headline and t.seed == 1000)]
    results: list[pa.Table] = []
    infos: list[dict[str, Any]] = []
    with ProcessPoolExecutor(
        args.workers, initializer=_init_worker, initargs=(str(context_path),)
    ) as ex:
        futures = {ex.submit(_score_copy, t): t for t in tasks}
        for k, fut in enumerate(as_completed(futures), start=1):
            tab, info = fut.result()
            results.append(tab)
            infos.append(info)
            print(
                f"[{time.perf_counter() - started:.0f}s] {k}/{len(tasks)} {info['day']} "
                f"{info['config']} s{info['seed']} inj={info['n_injections']} "
                f"b0_reused={info['b0_reused_clean']} ({info['seconds']}s)",
                flush=True,
            )
    context_path.unlink()

    preds = pa.concat_tables(results)
    order = pc.sort_indices(
        preds,
        [(c, "ascending") for c in ("day", "config", "seed", "window_start_utc", "mmsi")],
    )
    preds = preds.take(order)
    pq.write_table(preds, out / "predictions.parquet", compression="zstd")
    with open(out / "perturbations.jsonl", "w", encoding="utf-8") as f:
        for info in sorted(infos, key=lambda i: (i["day"], i["config"], i["seed"])):
            f.write(json.dumps(info) + "\n")
    print(f"[{time.perf_counter() - started:.0f}s] predictions written", flush=True)

    # ---- metrics (ML-03 v1.2 sections 6 and 7)
    day_sel = {**{d: [d] for d in test_days}, POOLED: test_days}
    primary = np.asarray(preds.column("primary").to_numpy(zero_copy_only=False), dtype=bool)
    day_col = np.asarray(preds.column("day").to_pylist(), dtype=object)
    cfg_col = np.asarray(preds.column("config").to_pylist(), dtype=object)
    headline = np.asarray(preds.column("headline").to_numpy(zero_copy_only=False), dtype=bool)
    sweep = np.asarray(preds.column("sweep").to_numpy(zero_copy_only=False), dtype=bool)
    elig = np.asarray(preds.column("eligible_context").to_numpy(zero_copy_only=False), dtype=bool)
    moving = np.asarray(preds.column("motion_state").to_pylist(), dtype=object) == "moving"
    pops = {"primary": primary, "secondary": np.ones_like(primary)}

    metrics: dict[str, Any] = {
        "mode": args.mode,
        "headline": {},
        "secondary_pr_auc": {},
        "negative_control": {},
        "sweep_event_recall": {},
        "clean_false_alarms": {},
        "transceiver_class": {},
        "unscored_share_clean": {},
    }
    for pop, pmask in pops.items():
        metrics["headline"][pop] = {}
        metrics["negative_control"][pop] = {}
        for sel, ds in day_sel.items():
            dmask = np.isin(day_col, ds)
            block: dict[str, Any] = {}
            nc: dict[str, Any] = {}
            for cfg in HEADLINE_CONFIGS:
                cmask = pmask & dmask & headline & (cfg_col == cfg.label)
                rows = where(preds, cmask & elig)
                block[cfg.label] = headline_block(rows, cfg.kind, thresholds)
                if cfg.kind in ("A1", "B"):
                    nc[cfg.label] = negative_control(rows)
                if sel == POOLED:
                    sec: dict[str, Any] = {}
                    for name, extra in (
                        ("all_windows", np.ones_like(cmask)),
                        ("moving_only", moving),
                    ):
                        r = where(preds, cmask & extra)
                        lab = int8col(r, "label")
                        sec[name] = {
                            "prevalence": float(
                                (lab == LABEL_POSITIVE).sum() / max(1, (lab >= 0).sum())
                            ),
                            **{m: pr_auc(lab, fcol(r, c)) for m, c in METHOD_COLUMN.items()},
                        }
                    metrics["secondary_pr_auc"].setdefault(pop, {})[cfg.label] = sec
            metrics["headline"][pop][sel] = block
            metrics["negative_control"][pop][sel] = nc
        metrics["sweep_event_recall"][pop] = {}
        for cfg in SWEEP_CONFIGS:
            rows = where(preds, pmask & sweep & (cfg_col == cfg.label))
            metrics["sweep_event_recall"][pop][cfg.label] = {
                m: list(event_recall_from_rows(rows, alerts(fcol(rows, c), thresholds[m])))
                for m, c in METHOD_COLUMN.items()
            }
        # transceiver-class stratification (section 7), pooled days
        strat: dict[str, Any] = {}
        tcls = np.asarray(preds.column("transceiver_class").to_pylist(), dtype=object)
        for cfg in HEADLINE_CONFIGS:
            strat[cfg.label] = {}
            for cls in sorted(set(tcls[pmask & headline])):
                rows = where(
                    preds, pmask & headline & elig & (cfg_col == cfg.label) & (tcls == cls)
                )
                lab = int8col(rows, "label")
                strat[cfg.label][cls or "unknown"] = {
                    "windows": int((lab >= 0).sum()),
                    "positives": int((lab == LABEL_POSITIVE).sum()),
                    **{m: pr_auc(lab, fcol(rows, c)) for m, c in METHOD_COLUMN.items()},
                }
        metrics["transceiver_class"][pop] = strat
        clean_mask = pmask & (cfg_col == CLEAN)
        unscored: dict[str, Any] = {}
        for cls in sorted(set(tcls[clean_mask])):
            rows = where(preds, clean_mask & (tcls == cls))
            unscored[cls or "unknown"] = {
                "windows": rows.num_rows,
                "r1_unscored_share": float(np.isnan(fcol(rows, "r1")).mean())
                if rows.num_rows
                else math.nan,
                "m1_unscored_share": float(np.isnan(fcol(rows, "m1")).mean())
                if rows.num_rows
                else math.nan,
            }
        metrics["unscored_share_clean"][pop] = unscored

    # clean false alarms on all windows of the unperturbed test days (section 6.4)
    attrs = vessel_attributes(test_tables)
    clean_test = [extract_features(t, expected_intervals=expected) for t in test_tables]
    for pop in pops:

        def keep(m: str, pop: str = pop) -> bool:
            return pop == "secondary" or m not in dev_train

        metrics["clean_false_alarms"][pop] = {}
        for sel, ds in day_sel.items():
            hours = sum(
                segment_vessel_hours(f, keep)
                for f, d in zip(clean_test, test_days, strict=True)
                if d in ds
            )
            rows = where(preds, pops[pop] & np.isin(day_col, ds) & (cfg_col == CLEAN))
            metrics["clean_false_alarms"][pop][sel] = clean_false_alarms(
                rows, hours, attrs, thresholds
            )

    # ---- diagnostics (section 7)
    diagnostics: dict[str, Any] = {"per_day": {}, "injections": defaultdict(dict)}
    for d, t in zip(test_days, test_tables, strict=True):
        vessels = set(t.column("mmsi").to_pylist())
        clean_rows = where(preds, (day_col == d) & (cfg_col == CLEAN))
        prim = np.asarray(clean_rows.column("primary").to_numpy(zero_copy_only=False), dtype=bool)
        diagnostics["per_day"][d] = {
            "rows": t.num_rows,
            "vessels": len(vessels),
            "primary_vessels_not_in_dev_train": len(vessels - dev_train),
            "familiar_vessels_in_dev_train": len(vessels & dev_train),
            "familiar_vessels_in_dev_val": len(vessels & val),
            "clean_windows": clean_rows.num_rows,
            "clean_windows_primary": int(prim.sum()),
        }
    for info in infos:
        man = info["manifest"]
        if info["config"] != CLEAN:
            diagnostics["injections"][info["day"]][f"{info['config']}|s{info['seed']}"] = {
                "eligible_segments": man.get("eligible_segments"),
                "realised": info["n_injections"],
            }
    diagnostics["b0_selected_grid_point"] = b0_name
    diagnostics["b0_grid_dev_val_f1"] = frozen["b0_grid_dev_val_f1"]
    diagnostics["reproduction_check"] = repro
    metrics["diagnostics"] = diagnostics

    # ---- hypothesis tests (section 8)
    h_rows = where(preds, primary & headline & elig)
    metrics["hypotheses"] = hypothesis_tests(h_rows, thresholds)
    print(
        f"[{time.perf_counter() - started:.0f}s] hypotheses: "
        f"H-ML1 {metrics['hypotheses']['H-ML1']['verdict']}, "
        f"H-ML2 {metrics['hypotheses']['H-ML2']['verdict']}",
        flush=True,
    )
    (out / "metrics.json").write_text(
        json.dumps(metrics, indent=2, default=float), encoding="utf-8"
    )

    meta = {
        "experiment_id": experiment_id,
        "mode": args.mode,
        "is_finding": final,
        "generated_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "git": gstate,
        "freeze": {
            "commit": FROZEN_COMMIT,
            "tag": FREEZE_TAG,
            "frozen_dir": str(args.frozen_dir),
            "frozen_sha256": FROZEN_SHA256,
            "thresholds": thresholds,
            "b0_selected_grid_point": b0_name,
        },
        "evaluation_protocol": EVALUATION_PROTOCOL,
        "feature_spec": FEATURE_SPEC_VERSION,
        "dev_inputs": [
            {"path": str(p), "day": d, "file_sha256": s}
            for p, d, s in zip(args.dev_input, dev_days, dev_sha, strict=True)
        ],
        "test_inputs": [
            {
                "path": str(p),
                "day": d,
                "file_sha256": sha256_file(p),
                "content_fingerprint_sha256": compute_content_fingerprint(
                    p
                ).content_fingerprint_sha256,
            }
            for p, d in zip(args.test_input, test_days, strict=True)
        ],
        "partition_sha256": partition.partition_hash,
        "headline_seeds": list(HEADLINE_SEEDS),
        "sweep_seeds": list(SWEEP_SEEDS),
        "n_tasks": len(tasks),
        "smoke": args.smoke,
        "workers": args.workers,
        "runtime_seconds": round(time.perf_counter() - started, 1),
        "environment": {
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "numpy": np.__version__,
            "pyarrow": pa.__version__,
            "scikit_learn": sklearn.__version__,
        },
    }
    (out / "metadata.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(f"Done in {meta['runtime_seconds']}s -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
