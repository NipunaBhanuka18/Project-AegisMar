"""W8-02 charts: build the seven evaluation-report figures from the benchmark result records.

Every plotted value is read from the git-ignored JSON result records; nothing is typed in by
hand. The records are checked against the SHA-256 digests cited in the W8-01 / W8-02 reports
before any figure is drawn, so a figure can only be regenerated from the exact evidence the
report cites (pass ``--allow-other-records`` to chart a new run instead).

Usage (needs the optional ``report`` extra)::

    uv sync --extra report --locked
    uv run python scripts/w8_02_figures.py

Records (defaults):

* primary W8-01 run (``e324f74``, required): ``experiments/outputs/w8_01_benchmark_results.json``
* secondary W8-01 run (2026-12-07, optional):
  ``experiments/outputs/w8_01/w8_01_benchmark_results.json``
* W3-02 run (``379ec16``, optional): ``experiments/outputs/w3_02_benchmark_results.json``

Figures are written to ``docs/assets/w8-02/`` as PNG with fixed DPI and no timestamp metadata,
so the same records and the same matplotlib version give byte-identical files.

The data-extraction functions do not import matplotlib, so they can be tested without the
``report`` extra.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

DEFAULT_PRIMARY = Path("experiments/outputs/w8_01_benchmark_results.json")
DEFAULT_SECONDARY = Path("experiments/outputs/w8_01/w8_01_benchmark_results.json")
DEFAULT_W3_02 = Path("experiments/outputs/w3_02_benchmark_results.json")
DEFAULT_OUT_DIR = Path("docs/assets/w8-02")

# SHA-256 of the records cited in docs/04-development/w8-01-benchmark-results.md and
# docs/04-development/w8-02-evaluation-report.md.
EXPECTED_SHA256 = {
    "primary": "28310eaa375d91c8b1a514080008830d6a67691d2332454b708333bb10dd3ab8",
    "secondary": "6bafac705bfbb2394147fd44de9ea326db86084879b8178c47e960f89493bffc",
    "w3_02": "a7ef7909cc420e285294a439a3910d2c0bfaa5fa335140d071f443633a9dcaeb",
}

SCALES = ("10000", "50000", "100000", "full")
SCALE_TICKS = ("10k", "50k", "100k", "full\n(143,116)")
H1_BLOCKS = (
    ("primary_h3_r8", "H3 r8 (primary)"),
    ("sensitivity_h3_r7", "H3 r7 (sensitivity)"),
    ("sensitivity_h3_r9", "H3 r9 (sensitivity)"),
)
COMPONENTS = (
    ("build_time_s", "index build"),
    ("query_and_prune_time_s", "query + prune"),
    ("clustering_time_s", "clustering"),
)
MEMORY_PROVIDERS = ("balltree", "h3_r7", "h3_r8", "h3_r9")
DIAG_PROVIDERS = ("balltree", "h3_r7", "h3_r8", "h3_r9")
FIGURE_FILES = (
    "fig1_h1_speedup_by_resolution.png",
    "fig2_h1_host_dependence.png",
    "fig3_r8_cost_breakdown.png",
    "fig4_full_scale_candidates_and_cells.png",
    "fig5_peak_memory_by_scale.png",
    "fig6_pipeline_stage_timings.png",
    "fig7_api_latency.png",
)
EXIT_OK = 0
EXIT_USAGE_ERROR = 1
EXIT_CHECKS_FAILED = 2


class RecordError(ValueError):
    """A result record is missing, unexpected or fails its integrity checks."""


# --------------------------------------------------------------------------- record handling


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_record(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise RecordError(f"{path}: top-level JSON is not an object")
    return data


def validate_w8_01_record(record: Mapping[str, Any], *, require_clean: bool) -> None:
    """Refuse a W8-01 record that did not complete, failed a check or (optionally) was dirty."""
    if record.get("benchmark") != "w8_01_pipeline_api_h1":
        raise RecordError(f"not a W8-01 record: benchmark={record.get('benchmark')!r}")
    if record.get("status") != "completed":
        raise RecordError(f"W8-01 record status is {record.get('status')!r}")
    failed = [name for name, ok in record.get("checks", {}).items() if ok is not True]
    if failed or not record.get("checks"):
        raise RecordError(f"W8-01 integrity checks not all true: {failed or 'none recorded'}")
    if require_clean and record["environment"]["runtime"]["git_dirty"] is not False:
        raise RecordError("primary W8-01 record was produced from a dirty git tree")


def validate_w3_02_record(record: Mapping[str, Any]) -> None:
    if record.get("benchmark") != "w3_02_balltree_vs_h3":
        raise RecordError(f"not a W3-02 record: benchmark={record.get('benchmark')!r}")
    if record.get("status") != "completed":
        raise RecordError(f"W3-02 record status is {record.get('status')!r}")
    if record["phase_1_correctness"].get("all_parity_checks_passed") is not True:
        raise RecordError("W3-02 parity checks did not all pass")
    if record["phase_2_timed_trials"].get("all_trial_integrity_checks_passed") is not True:
        raise RecordError("W3-02 trial-integrity checks did not all pass")


# --------------------------------------------------------------------------- data extraction


@dataclass(frozen=True)
class SpeedupPoint:
    scale: str
    mean: float
    ci_low: float
    ci_high: float
    p_exact: float
    p_holm: float | None


def h1_speedups(
    record: Mapping[str, Any], block: str, metric: str = "total_time_s"
) -> list[SpeedupPoint]:
    """Per-trial speedup (BallTree / H3) with 95% CI and p-values for one block, by scale."""
    by_scale = {
        c["scale_label"]: c
        for c in record["h1_significance"]["comparisons"]
        if c["block"] == block and c["metric"] == metric
    }
    missing = [s for s in SCALES if s not in by_scale]
    if missing:
        raise RecordError(f"{block}/{metric}: no comparison for scales {missing}")
    points = []
    for scale in SCALES:
        c = by_scale[scale]
        low, high = c["per_trial_speedup_ci95"]
        points.append(
            SpeedupPoint(
                scale=scale,
                mean=float(c["per_trial_speedup_mean"]),
                ci_low=float(low),
                ci_high=float(high),
                p_exact=float(c["p_value_exact_sign_flip"]),
                p_holm=None if c["p_value_holm"] is None else float(c["p_value_holm"]),
            )
        )
    return points


def w3_02_section(record: Mapping[str, Any]) -> Mapping[str, Any]:
    """The W3-02 harness record: the record itself (W3-02) or the one embedded in W8-01."""
    embedded = record.get("h1_w3_02_record")
    return embedded if isinstance(embedded, Mapping) else record


def r8_ratio_of_means(record: Mapping[str, Any]) -> dict[str, float]:
    """H3 r8 total-time ratio-of-means speedup (BallTree mean / H3 mean) by scale."""
    section = w3_02_section(record)
    for block in section["phase_2_timed_trials"]["blocks"]:
        if block["block"] != "primary_h3_r8":
            continue
        out: dict[str, float] = {}
        for scale in block["scales"]:
            paired = scale["paired_comparison"]
            paired = paired.get("total_time_s", paired)
            out[scale["scale_label"]] = float(paired["ratio_of_means_speedup"])
        missing = [s for s in SCALES if s not in out]
        if missing:
            raise RecordError(f"primary_h3_r8 ratio of means missing scales {missing}")
        return {s: out[s] for s in SCALES}
    raise RecordError("no primary_h3_r8 block in phase_2_timed_trials")


def component_means(record: Mapping[str, Any]) -> dict[str, dict[str, dict[str, float]]]:
    """Mean seconds per component for BallTree and H3 r8: ``{scale: {provider: {metric: s}}}``."""
    out: dict[str, dict[str, dict[str, float]]] = {s: {"balltree": {}, "h3_r8": {}} for s in SCALES}
    wanted = {m for m, _ in COMPONENTS}
    for c in record["h1_significance"]["comparisons"]:
        if c["block"] != "primary_h3_r8" or c["metric"] not in wanted:
            continue
        if c["scale_label"] not in out:
            continue
        out[c["scale_label"]]["balltree"][c["metric"]] = float(c["balltree_mean_s"])
        out[c["scale_label"]]["h3_r8"][c["metric"]] = float(c["h3_mean_s"])
    for scale, providers in out.items():
        for provider, metrics in providers.items():
            if set(metrics) != wanted:
                raise RecordError(f"component means incomplete for {scale}/{provider}")
    return out


def full_scale_diagnostics(record: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """Phase-4 diagnostics at full scale: ``{provider: run}`` for BallTree and H3 r7/r8/r9."""
    section = w3_02_section(record)
    for scale in section["phase_4_stage_diagnostics"]["scales"]:
        if scale["scale_label"] == "full":
            runs = {run["provider"]: dict(run) for run in scale["runs"]}
            missing = [p for p in DIAG_PROVIDERS if p not in runs]
            if missing:
                raise RecordError(f"full-scale diagnostics missing providers {missing}")
            return {p: runs[p] for p in DIAG_PROVIDERS}
    raise RecordError("no full-scale entry in phase_4_stage_diagnostics")


def peak_memory_mib(record: Mapping[str, Any]) -> dict[str, dict[str, float]]:
    """``tracemalloc`` peak (MiB) by provider and scale: ``{provider: {scale: mib}}``."""
    section = w3_02_section(record)
    out: dict[str, dict[str, float]] = {p: {} for p in MEMORY_PROVIDERS}
    for scale in section["phase_3_peak_memory"]["scales"]:
        for run in scale["runs"]:
            if run["provider"] in out:
                out[run["provider"]][scale["scale_label"]] = float(run["peak_tracemalloc_mib"])
    for provider, values in out.items():
        missing = [s for s in SCALES if s not in values]
        if missing:
            raise RecordError(f"peak memory missing for {provider} at {missing}")
    return out


def stage_timings(record: Mapping[str, Any]) -> list[tuple[str, float, float, float]]:
    """``(stage, median, min, max)`` seconds for each pipeline stage, in run order."""
    return [
        (
            s["stage"],
            float(s["wall_time_s"]["median"]),
            float(s["wall_time_s"]["min"]),
            float(s["wall_time_s"]["max"]),
        )
        for s in record["pipeline_stages"]
    ]


def api_latencies(record: Mapping[str, Any]) -> list[tuple[str, float, float, float]]:
    """``(path, median, p95, max)`` milliseconds for each API route, in record order."""
    return [
        (
            e["path"],
            float(e["latency_ms"]["median"]),
            float(e["latency_ms"]["p95"]),
            float(e["latency_ms"]["max"]),
        )
        for e in record["api"]["endpoints"].values()
    ]


def run_label(record: Mapping[str, Any]) -> str:
    runtime = record["environment"]["runtime"]
    dirty = " (dirty)" if runtime["git_dirty"] else ""
    return f"{runtime['git_commit_sha'][:7]}{dirty}, {record['started_at_utc'][:10]}"


# --------------------------------------------------------------------------- plotting


def _plt() -> Any:
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError as exc:  # pragma: no cover - depends on the optional extra
        raise SystemExit(
            "matplotlib is not installed. Run: uv sync --extra report --locked"
        ) from exc
    plt.rcParams.update(
        {
            "figure.dpi": 100,
            "savefig.dpi": 150,
            "font.size": 9,
            "axes.titlesize": 10,
            "axes.spines.top": False,
            "axes.spines.right": False,
        }
    )
    return plt


def _save(plt: Any, fig: Any, path: Path) -> None:
    fig.tight_layout()
    # No Software/date metadata: identical inputs give byte-identical PNGs.
    fig.savefig(path, format="png", metadata={"Software": None})
    plt.close(fig)


def plot_fig1(plt: Any, primary: Mapping[str, Any], path: Path) -> None:
    fig, ax = plt.subplots(figsize=(7.0, 4.6))
    offsets = (-0.12, 0.0, 0.12)
    markers = ("o", "s", "^")
    for (block, label), dx, marker in zip(H1_BLOCKS, offsets, markers, strict=True):
        pts = h1_speedups(primary, block)
        xs = [i + dx for i in range(len(pts))]
        ys = [p.mean for p in pts]
        err = [[p.mean - p.ci_low for p in pts], [p.ci_high - p.mean for p in pts]]
        ax.errorbar(xs, ys, yerr=err, marker=marker, capsize=3, linewidth=1.2, label=label)
        if block == "primary_h3_r8":
            for x, p in zip(xs, pts, strict=True):
                ax.annotate(
                    f"{p.mean:.3f}x\nHolm p={p.p_holm:.4f}",
                    (x, p.ci_high),
                    textcoords="offset points",
                    xytext=(0, 6),
                    ha="center",
                    fontsize=7,
                )
    ax.axhline(1.0, color="black", linestyle="--", linewidth=0.8, label="parity (1.0)")
    ax.set_xticks(range(len(SCALES)), SCALE_TICKS)
    ax.set_xlabel("scale (rows)")
    ax.set_ylabel("per-trial speedup, BallTree / H3 (>1: H3 faster)")
    ax.set_title(f"H1: total-time speedup with 95% CI ({run_label(primary)})")
    handles, labels = ax.get_legend_handles_labels()
    fig.tight_layout(rect=(0, 0.08, 1, 1))
    fig.legend(handles, labels, loc="lower center", ncol=4, fontsize=8)
    fig.savefig(path, format="png", metadata={"Software": None})
    plt.close(fig)


def plot_fig2(
    plt: Any,
    series: Sequence[tuple[str, Mapping[str, float]]],
    path: Path,
) -> None:
    fig, ax = plt.subplots(figsize=(7.0, 4.0))
    for (label, values), marker in zip(series, ("o", "s", "^"), strict=False):
        ys = [values[s] for s in SCALES]
        ax.plot(range(len(SCALES)), ys, marker=marker, linewidth=1.4, label=label)
        ax.annotate(
            f"{ys[-1]:.3f}x",
            (len(SCALES) - 1, ys[-1]),
            textcoords="offset points",
            xytext=(8, -3),
            fontsize=7,
        )
    ax.axhline(1.0, color="black", linestyle="--", linewidth=0.8)
    ax.set_xticks(range(len(SCALES)), SCALE_TICKS)
    ax.set_xlim(-0.3, len(SCALES) - 0.4)
    ax.set_xlabel("scale (rows)")
    ax.set_ylabel("H3 r8 speedup, ratio of means (>1: H3 faster)")
    ax.set_title("H1 host dependence: H3 r8 vs BallTree, total time")
    ax.legend(loc="upper left", fontsize=8)
    _save(plt, fig, path)


def plot_fig3(plt: Any, primary: Mapping[str, Any], path: Path) -> None:
    means = component_means(primary)
    fig, axes = plt.subplots(1, len(SCALES), figsize=(9.0, 3.8))
    colors = ("#4c72b0", "#dd8452", "#55a868")
    for ax, scale, tick in zip(axes, SCALES, SCALE_TICKS, strict=True):
        bottoms = [0.0, 0.0]
        for (metric, label), color in zip(COMPONENTS, colors, strict=True):
            heights = [means[scale]["balltree"][metric], means[scale]["h3_r8"][metric]]
            ax.bar(["BallTree", "H3 r8"], heights, bottom=bottoms, color=color, label=label)
            bottoms = [b + h for b, h in zip(bottoms, heights, strict=True)]
        for x, total in enumerate(bottoms):
            ax.annotate(f"{total:.3f} s", (x, total), ha="center", va="bottom", fontsize=7)
        ax.set_title(tick.replace("\n", " "))
        ax.set_ylim(0, max(bottoms) * 1.15)
    axes[0].set_ylabel("mean seconds (10 trials)")
    handles, labels = axes[0].get_legend_handles_labels()
    fig.suptitle(f"H3 r8 cost breakdown by scale ({run_label(primary)})", fontsize=10)
    fig.tight_layout(rect=(0, 0.07, 1, 1))
    fig.legend(handles, labels, loc="lower center", ncol=len(COMPONENTS), fontsize=8)
    fig.savefig(path, format="png", metadata={"Software": None})
    plt.close(fig)


def plot_fig4(plt: Any, primary: Mapping[str, Any], path: Path) -> None:
    diag = full_scale_diagnostics(primary)
    labels = ("BallTree", "H3 r7", "H3 r8", "H3 r9")
    candidates = [diag[p]["candidates_evaluated"] / 1e6 for p in DIAG_PROVIDERS]
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(9.0, 3.8))
    bars = ax1.bar(labels, candidates, color=("#4c72b0", "#8172b3", "#dd8452", "#55a868"))
    for bar, value in zip(bars, candidates, strict=True):
        ax1.annotate(
            f"{value:,.1f} M",
            (bar.get_x() + bar.get_width() / 2, value),
            ha="center",
            va="bottom",
            fontsize=7,
        )
    ax1.set_ylabel("candidate pairs evaluated (millions)")
    ax1.set_title("Candidates evaluated, full scale")
    h3 = DIAG_PROVIDERS[1:]
    cells = [diag[p]["unique_occupied_cells"] for p in h3]
    rings = [diag[p]["h3_k_ring"] for p in h3]
    bars = ax2.bar(
        [f"{lab}\n(k-ring {k})" for lab, k in zip(labels[1:], rings, strict=True)],
        cells,
        color=("#8172b3", "#dd8452", "#55a868"),
    )
    for bar, value in zip(bars, cells, strict=True):
        ax2.annotate(
            f"{value:,}",
            (bar.get_x() + bar.get_width() / 2, value),
            ha="center",
            va="bottom",
            fontsize=7,
        )
    ax2.set_ylabel("occupied H3 cells")
    ax2.set_title("Occupied H3 cells, full scale")
    fig.suptitle(
        f"Phase-4 diagnostics, full scale (instrumented runs; {run_label(primary)})", fontsize=10
    )
    _save(plt, fig, path)


def plot_fig5(plt: Any, primary: Mapping[str, Any], path: Path) -> None:
    memory = peak_memory_mib(primary)
    labels = {"balltree": "BallTree", "h3_r7": "H3 r7", "h3_r8": "H3 r8", "h3_r9": "H3 r9"}
    fig, ax = plt.subplots(figsize=(7.0, 4.0))
    for provider, marker in zip(MEMORY_PROVIDERS, ("o", "v", "s", "^"), strict=True):
        ys = [memory[provider][s] for s in SCALES]
        ax.plot(range(len(SCALES)), ys, marker=marker, linewidth=1.2, label=labels[provider])
    ax.set_xticks(range(len(SCALES)), SCALE_TICKS)
    ax.set_xlabel("scale (rows)")
    ax.set_ylabel("tracemalloc peak (MiB)")
    ax.set_title(f"Peak Python-tracked memory: index + graph + clustering ({run_label(primary)})")
    ax.legend(fontsize=8)
    _save(plt, fig, path)


def plot_fig6(plt: Any, primary: Mapping[str, Any], path: Path) -> None:
    rows = stage_timings(primary)
    fig, ax = plt.subplots(figsize=(7.0, 3.6))
    ys = range(len(rows))
    medians = [r[1] for r in rows]
    err = [[r[1] - r[2] for r in rows], [r[3] - r[1] for r in rows]]
    ax.barh(ys, medians, color="#4c72b0")
    ax.errorbar(medians, ys, xerr=err, fmt="none", ecolor="black", capsize=3, linewidth=1)
    for y, (_, median, low, high) in zip(ys, rows, strict=True):
        ax.annotate(
            f"{median:.3f} s  [{low:.3f}-{high:.3f}]",
            (high, y),
            textcoords="offset points",
            xytext=(6, -3),
            fontsize=7,
        )
    ax.set_yticks(list(ys), [r[0] for r in rows])
    ax.invert_yaxis()
    ax.set_xscale("log")
    ax.set_xlim(min(r[2] for r in rows) * 0.5, max(r[3] for r in rows) * 6)
    ax.set_xlabel("wall time, seconds (log scale): median bar, min-max whisker")
    ax.set_title(f"Pipeline stages, 10 trials ({run_label(primary)})")
    _save(plt, fig, path)


def plot_fig7(plt: Any, primary: Mapping[str, Any], path: Path) -> None:
    rows = api_latencies(primary)
    fig, ax = plt.subplots(figsize=(7.5, 4.2))
    height = 0.26
    series = (("median", 1, "#4c72b0"), ("p95", 2, "#dd8452"), ("max", 3, "#c44e52"))
    for offset, (label, index, color) in zip((-height, 0.0, height), series, strict=True):
        ax.barh(
            [i + offset for i in range(len(rows))],
            [r[index] for r in rows],
            height=height,
            color=color,
            label=label,
        )
    for i, row in enumerate(rows):
        ax.annotate(
            f"{row[1]:.2f} / {row[2]:.2f} / {row[3]:.2f} ms",
            (row[3], i),
            textcoords="offset points",
            xytext=(6, -3),
            fontsize=7,
        )
    ax.set_yticks(range(len(rows)), [r[0] for r in rows])
    ax.invert_yaxis()
    ax.set_xscale("log")
    ax.set_xlim(1, max(r[3] for r in rows) * 25)
    ax.set_xlabel("latency, ms (log scale; in-process ASGI, 50 requests per route)")
    ax.set_title(f"Read-only API latency ({run_label(primary)})")
    ax.legend(fontsize=8, loc="lower right")
    _save(plt, fig, path)


# --------------------------------------------------------------------------- CLI


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="w8_02_figures", description="Build the W8-02 evaluation-report charts."
    )
    parser.add_argument("--primary", default=str(DEFAULT_PRIMARY), help="Primary W8-01 record")
    parser.add_argument(
        "--secondary", default=str(DEFAULT_SECONDARY), help="Secondary W8-01 record (optional)"
    )
    parser.add_argument("--w3-02", default=str(DEFAULT_W3_02), help="W3-02 record (optional)")
    parser.add_argument("--out-dir", default=str(DEFAULT_OUT_DIR), help="Figure directory")
    parser.add_argument(
        "--allow-other-records",
        action="store_true",
        help="Chart records whose SHA-256 differs from the ones cited in the reports",
    )
    return parser


def _check_digest(name: str, path: Path, allow_other: bool) -> str:
    digest = sha256_file(path)
    expected = EXPECTED_SHA256[name]
    if digest != expected and not allow_other:
        raise RecordError(
            f"{name} record {path} has SHA-256 {digest}, but the reports cite {expected}. "
            "Pass --allow-other-records to chart a different run."
        )
    return digest


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    primary_path = Path(args.primary)
    secondary_path = Path(args.secondary)
    w3_path = Path(args.w3_02)
    out_dir = Path(args.out_dir)
    if not primary_path.is_file():
        print(f"Error: primary record not found: {primary_path}", file=sys.stderr)
        return EXIT_USAGE_ERROR

    try:
        digests = {"primary": _check_digest("primary", primary_path, args.allow_other_records)}
        primary = load_record(primary_path)
        validate_w8_01_record(primary, require_clean=True)
        host_series: list[tuple[str, Mapping[str, float]]] = []
        if w3_path.is_file():
            digests["w3_02"] = _check_digest("w3_02", w3_path, args.allow_other_records)
            w3 = load_record(w3_path)
            validate_w3_02_record(w3)
            runtime = w3["provenance"]["environment"]["runtime"]
            host_series.append(
                (
                    f"W3-02 ({runtime['git_commit_sha'][:7]}, {w3['started_at_utc'][:10]}, "
                    "AMD host)",
                    r8_ratio_of_means(w3),
                )
            )
        if secondary_path.is_file():
            digests["secondary"] = _check_digest(
                "secondary", secondary_path, args.allow_other_records
            )
            secondary = load_record(secondary_path)
            validate_w8_01_record(secondary, require_clean=False)
            host_series.append(
                (
                    f"W8-01 secondary ({run_label(secondary)}, AMD, battery)",
                    r8_ratio_of_means(secondary),
                )
            )
        host_series.append(
            (f"W8-01 primary ({run_label(primary)}, Intel, AC)", r8_ratio_of_means(primary))
        )
    except (RecordError, KeyError, TypeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return EXIT_CHECKS_FAILED

    plt = _plt()
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = [out_dir / name for name in FIGURE_FILES]
    plot_fig1(plt, primary, paths[0])
    plot_fig2(plt, host_series, paths[1])
    plot_fig3(plt, primary, paths[2])
    plot_fig4(plt, primary, paths[3])
    plot_fig5(plt, primary, paths[4])
    plot_fig6(plt, primary, paths[5])
    plot_fig7(plt, primary, paths[6])

    print("Records:")
    for name, digest in digests.items():
        print(f"  {name}: sha256 {digest}")
    print("H3 r8 per-trial speedup (total time):")
    for p in h1_speedups(primary, "primary_h3_r8"):
        print(f"  {p.scale:>6}: {p.mean:.4f} [{p.ci_low:.4f}, {p.ci_high:.4f}] Holm p={p.p_holm}")
    print("Figures:")
    for path in paths:
        print(f"  {path.as_posix()}  sha256 {sha256_file(path)}")
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
