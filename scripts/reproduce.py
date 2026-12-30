"""W8-02 one-command reproduction: environment, quality gates, dataset check, benchmarks, charts.

Run from the repository root::

    uv run --extra report python scripts/reproduce.py                  # default steps
    uv run --extra report python scripts/reproduce.py --charts-only    # only rebuild the charts
    uv run --extra report python scripts/reproduce.py --reingest --run-w3-02 --run-w8-01

Default steps (all read-only on tracked files and on ``data/``):

1. ``uv lock --check`` and ``uv sync --locked --extra report``.
2. Quality gates, identical to CI: ``ruff check``, ``ruff format --check``, ``mypy src tests``,
   ``pytest --cov=aegismar --cov-fail-under=85``.
3. Dataset check: ``aegismar fingerprint --json`` on the canonical v1.1 Parquet must report file
   SHA-256 ``bdde2581...af48``, fingerprint ``d8a619f7...c2cf`` and 143,124 rows.
4. Charts: ``scripts/w8_02_figures.py`` rebuilds the seven W8-02 figures from the cited result
   records (it refuses records whose SHA-256 differs from the ones the reports cite).

Opt-in steps:

* ``--reingest``: re-ingest the raw CSV into a NEW folder and require a byte-identical Parquet.
* ``--run-w3-02`` (about 38 min) and ``--run-w8-01`` (about 36 min to 2 h): run the locked
  benchmarks into a NEW folder. Neither ever overwrites an existing record or the cited
  records; new records are not charted (use ``w8_02_figures.py --allow-other-records``).
* ``--release-check``: verify the tree is ready for the ``v0.1.0`` tag (clean tree, on ``main``,
  in sync with ``origin/main``, tag not yet present). It prints the tag command; it never tags.

The immutable datasets under ``data/raw/`` and ``data/processed/`` are only ever read.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

RAW_CSV = Path("data/raw/sample_lalb_20250101.csv")
CANONICAL_PARQUET = Path("data/processed/lalb_20250101_v1_1/cleaned_ais.parquet")
ANOMALY_EXPORT = Path("experiments/outputs/ml05_export/vessel_anomaly_v1_20250101.geojson")
DEFAULT_REPRO_DIR = Path("experiments/outputs/w8_02_repro")
EXPECTED_FILE_SHA256 = "bdde2581302270a9e2c99a1a7aa1819a0bd1a24fbf6384458cfd8a81229eaf48"
EXPECTED_FINGERPRINT = "d8a619f7d27314ae8418eff5da8e1c5c96004d038c2fce8f5ee868ed90fec2cf"
EXPECTED_ROWS = 143124
RELEASE_TAG = "v0.1.0"
EXIT_OK = 0
EXIT_USAGE_ERROR = 1
EXIT_STEP_FAILED = 2

GATES: tuple[tuple[str, ...], ...] = (
    ("uv", "run", "ruff", "check", "."),
    ("uv", "run", "ruff", "format", "--check", "."),
    ("uv", "run", "mypy", "src", "tests"),
    ("uv", "run", "pytest", "--cov=aegismar", "--cov-fail-under=85", "-q"),
)


@dataclass
class StepResult:
    name: str
    ok: bool
    detail: str


def _run(cmd: Sequence[str]) -> subprocess.CompletedProcess[str]:
    print(f"$ {' '.join(cmd)}", flush=True)
    return subprocess.run(list(cmd), text=True, capture_output=True, check=False)


def _stream(cmd: Sequence[str]) -> int:
    print(f"$ {' '.join(cmd)}", flush=True)
    return subprocess.run(list(cmd), check=False).returncode


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _fresh_path(path: Path) -> str | None:
    """Return an error message if ``path`` already exists (the script never overwrites)."""
    if path.exists():
        return f"{path} already exists; choose another --repro-dir (nothing is overwritten)"
    return None


def step_sync() -> StepResult:
    lock = _run(("uv", "lock", "--check"))
    if lock.returncode != 0:
        return StepResult("environment", False, f"uv lock --check failed: {lock.stderr.strip()}")
    code = _stream(("uv", "sync", "--locked", "--extra", "report"))
    return StepResult("environment", code == 0, f"uv lock --check ok; uv sync exit {code}")


def step_gates() -> StepResult:
    failed = [" ".join(cmd) for cmd in GATES if _stream(cmd) != 0]
    detail = "all 4 gates passed" if not failed else f"failed: {failed}"
    return StepResult("quality gates", not failed, detail)


def step_fingerprint() -> StepResult:
    if not CANONICAL_PARQUET.is_file():
        return StepResult("dataset fingerprint", False, f"missing {CANONICAL_PARQUET}")
    proc = _run(
        (
            sys.executable,
            "-m",
            "aegismar",
            "fingerprint",
            "--input",
            str(CANONICAL_PARQUET),
            "--json",
        )
    )
    if proc.returncode != 0:
        return StepResult("dataset fingerprint", False, proc.stderr.strip())
    report = json.loads(proc.stdout)
    checks = {
        "file_sha256": str(report.get("file_sha256")) == EXPECTED_FILE_SHA256,
        "content_fingerprint_sha256": (
            str(report.get("content_fingerprint_sha256")) == EXPECTED_FINGERPRINT
        ),
        "row_count": int(report.get("row_count", -1)) == EXPECTED_ROWS,
        "canonical_order_verified": str(report.get("canonical_order_verified")) == "True",
    }
    failed = [name for name, ok in checks.items() if not ok]
    detail = (
        f"file {EXPECTED_FILE_SHA256[:8]}..., fingerprint {EXPECTED_FINGERPRINT[:8]}..., "
        f"{EXPECTED_ROWS:,} rows"
        if not failed
        else f"mismatch: {failed}"
    )
    return StepResult("dataset fingerprint", not failed, detail)


def step_reingest(repro_dir: Path) -> StepResult:
    out = repro_dir / "ingest"
    if (err := _fresh_path(out)) is not None:
        return StepResult("re-ingest", False, err)
    code = _stream(
        (sys.executable, "-m", "aegismar", "ingest", "--input", str(RAW_CSV), "--output", str(out))
    )
    parquet = out / "cleaned_ais.parquet"
    if code != 0 or not parquet.is_file():
        return StepResult("re-ingest", False, f"aegismar ingest exit {code}")
    digest = _sha256(parquet)
    ok = digest == EXPECTED_FILE_SHA256
    return StepResult("re-ingest", ok, f"{parquet.as_posix()} sha256 {digest}")


def step_w3_02(repro_dir: Path) -> StepResult:
    output = repro_dir / "w3_02_benchmark_results.json"
    if (err := _fresh_path(output)) is not None:
        return StepResult("W3-02 benchmark", False, err)
    start = time.perf_counter()
    code = _stream(
        (
            sys.executable,
            "experiments/clustering/w3_02_benchmark.py",
            "-i",
            str(CANONICAL_PARQUET),
            "-o",
            str(output),
        )
    )
    elapsed = time.perf_counter() - start
    return StepResult("W3-02 benchmark", code == 0, f"exit {code}, {elapsed:.0f} s, {output}")


def step_w8_01(repro_dir: Path, anomalies: Path) -> StepResult:
    output = repro_dir / "w8_01_benchmark_results.json"
    work = repro_dir / "w8_01_work"
    for path in (output, work):
        if (err := _fresh_path(path)) is not None:
            return StepResult("W8-01 benchmark", False, err)
    if not anomalies.is_file():
        return StepResult("W8-01 benchmark", False, f"anomaly export not found: {anomalies}")
    start = time.perf_counter()
    code = _stream(
        (
            sys.executable,
            "experiments/benchmarks/w8_01_benchmark.py",
            "--anomalies",
            str(anomalies),
            "--output",
            str(output),
            "--work-dir",
            str(work),
        )
    )
    elapsed = time.perf_counter() - start
    shutil.rmtree(work, ignore_errors=True)
    return StepResult("W8-01 benchmark", code == 0, f"exit {code}, {elapsed:.0f} s, {output}")


def step_charts() -> StepResult:
    code = _stream((sys.executable, "scripts/w8_02_figures.py"))
    return StepResult("charts", code == 0, f"scripts/w8_02_figures.py exit {code}")


def step_release_check() -> StepResult:
    problems: list[str] = []
    status = _run(("git", "status", "--porcelain"))
    if status.returncode != 0 or status.stdout.strip():
        problems.append("working tree is not clean")
    branch = _run(("git", "branch", "--show-current")).stdout.strip()
    if branch != "main":
        problems.append(f"on branch {branch!r}, not 'main'")
    head = _run(("git", "rev-parse", "HEAD")).stdout.strip()
    remote = _run(("git", "rev-parse", "origin/main"))
    if remote.returncode != 0 or remote.stdout.strip() != head:
        problems.append("HEAD differs from origin/main (run 'git fetch' and 'git pull' first)")
    if _run(("git", "tag", "--list", RELEASE_TAG)).stdout.strip():
        problems.append(f"tag {RELEASE_TAG} already exists")
    if problems:
        return StepResult("release check", False, "; ".join(problems))
    return StepResult(
        "release check",
        True,
        f"ready: git tag -a {RELEASE_TAG} {head[:7]} -m 'AegisMar {RELEASE_TAG}' "
        f"&& git push origin {RELEASE_TAG} (not run)",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="reproduce", description=__doc__.splitlines()[0])
    add = parser.add_argument
    add("--charts-only", action="store_true", help="Only rebuild the W8-02 charts")
    add("--skip-sync", action="store_true", help="Skip uv lock --check / uv sync")
    add("--skip-gates", action="store_true", help="Skip ruff, mypy and pytest")
    add("--skip-fingerprint", action="store_true", help="Skip the canonical dataset check")
    add("--no-charts", action="store_true", help="Do not rebuild the charts")
    add("--reingest", action="store_true", help="Re-ingest the raw CSV into a new folder")
    add("--run-w3-02", action="store_true", help="Run the W3-02 benchmark (about 38 min)")
    add("--run-w8-01", action="store_true", help="Run the W8-01 benchmark (36 min to 2 h)")
    add("--anomalies", default=str(ANOMALY_EXPORT), help="vessel_anomaly_v1 export for W8-01")
    add("--repro-dir", default=str(DEFAULT_REPRO_DIR), help="New folder for opt-in outputs")
    add("--release-check", action="store_true", help=f"Check readiness for tag {RELEASE_TAG}")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if not Path("pyproject.toml").is_file() or not Path("src/aegismar").is_dir():
        print("Error: run from the repository root", file=sys.stderr)
        return EXIT_USAGE_ERROR
    repro_dir = Path(args.repro_dir)
    results: list[StepResult] = []
    if args.charts_only:
        results.append(step_charts())
    else:
        if not args.skip_sync:
            results.append(step_sync())
        if not args.skip_gates:
            results.append(step_gates())
        if not args.skip_fingerprint:
            results.append(step_fingerprint())
        if args.reingest:
            results.append(step_reingest(repro_dir))
        if args.run_w3_02:
            results.append(step_w3_02(repro_dir))
        if args.run_w8_01:
            results.append(step_w8_01(repro_dir, Path(args.anomalies)))
        if not args.no_charts:
            results.append(step_charts())
        if args.release_check:
            results.append(step_release_check())

    print("\nSummary:")
    for result in results:
        print(f"  [{'PASS' if result.ok else 'FAIL'}] {result.name}: {result.detail}")
    return EXIT_OK if all(r.ok for r in results) else EXIT_STEP_FAILED


if __name__ == "__main__":
    sys.exit(main())
