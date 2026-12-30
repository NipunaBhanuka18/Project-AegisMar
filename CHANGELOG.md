# Changelog

All notable changes to Project AegisMar will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

> [!NOTE]
> Project AegisMar is currently in pre-alpha research and MVP development. Documentation versioning adheres to the v2.1 solo MVP baseline, while package implementation starts at `0.1.0.dev1`.

## [Unreleased]

### Documentation - Track A W8-02 Completed: Reproducibility Package, Final Audit & Thesis Report (2026-12-30)

- **Report** ([`docs/04-development/w8-02-evaluation-report.md`](docs/04-development/w8-02-evaluation-report.md)): synthesizes W3-02 (H3 r8 0.773× at 10k, 0.908× at 50k, 1.004× at 100k parity, 1.150× at full), W7-02 (end-to-end pass; raw CSV re-ingest byte-identical to canonical v1.1), ML-05 (H-ML1 supported: ΔF1 R1 − B0 = +0.415, one-sided 95% lower bound 0.385, margin met; H-ML2 not established: ΔPR-AUC M1 − R1 = −0.075; R1 scores are ECDF relative indices, not probabilities; 92% of clean-data flagged windows stationary) and W8-01 (primary 2026-12-09 from clean `main` `e324f74`: 0.886× at 10k p 0.0078, 0.992× at 50k p 0.0938 not significant, 1.141× at 100k p 0.0078, 1.266× at full scale p 0.0078; ARI = 1.0, 0 fallbacks; host-dependent secondary AMD/battery run comparison-only). Includes provenance notes (operator-reported AC power; tracemalloc Python-only memory scope; non-comparable instrumented Phase 4 timers; single host and single dataset day) and deferred items (500k pings not run on the 143,116-row day; W4-01/W4-02 register entries; W7-01 real-browser/GPU check).
- **Figures** [`docs/assets/w8-02/fig1–fig7.png`]: rebuilt by [`scripts/w8_02_figures.py`](scripts/w8_02_figures.py) from digest-validated result records (primary W8-01 SHA-256 `28310eaa…dd3ab8`; secondary `6bafac70…bffc`; W3-02 `a7ef7909…dcaeb`).
- **Reproduction** [`scripts/reproduce.py`](scripts/reproduce.py): one-command verification (lock check, `uv sync --locked --extra report`, four quality gates, dataset fingerprint `d8a619f7…c2cf`, figure rebuild); opt-in steps (`--reingest`, `--run-w3-02`, `--run-w8-01`) write only into new folders under `experiments/outputs/` and were not executed in this session.
- **Docs reconciled:** `milestones.md` (W8-02 Completed; W8-01 scale target corrected to "10k, 50k, 100k, full"), `roadmap.md` (v2.6; 500k deferral noted; W8-02/W8-03 alignment), `PROJECT_STATE.md` (`main` advanced to `0489328` via PR #33 Remotion `video/` project; W8-02 closed out; `v0.1.0` tag gated), `README.md` (W8-02 Completed; all Track A milestones W1-01–W8-02 complete), `CHANGELOG.md`, `docs/04-development/development-log.md`.
- **Quality gates (2026-12-30, branch `feat/w8-02-closeout` rebased on `main` `0489328`):** `uv run ruff check .` clean; `uv run ruff format --check .` → `127 files already formatted`; `uv run mypy src tests` → `mypy: No issues found`; `uv run pytest --cov=aegismar --cov-fail-under=85 -q` → `Pytest: 689 passed` (coverage ≥ 85% enforced); `git status --short` / `git diff --stat` recorded — 6 modified files (`PROJECT_STATE.md`, `README.md`, `roadmap.md`, `milestones.md`, `pyproject.toml` report extra + `uv.lock`), 6 untracked W8-02 files (`w8-02-evaluation-report.md`, `docs/assets/w8-02/` 7 PNGs, `scripts/reproduce.py`, `scripts/w8_02_figures.py`, `tests/unit/test_w8_02_scripts.py`); nothing committed.
- **Tag:** `v0.1.0` is **not** tagged by this entry. Gating: after a release PR (e.g. PR #34) merges into `main`, run `scripts/reproduce.py --release-check` on a clean tree; tag only if it passes. Never force-push; never tag from a dirty tree.

### Documentation - Track A W8-01 Completed: Evidence-Grade Benchmark Results (2026-12-09)
- **Primary run** ([`docs/04-development/w8-01-benchmark-results.md`](docs/04-development/w8-01-benchmark-results.md)), run by Kishakya:
  - **Provenance:** `main` `e324f74` (PR #31 merge), `git_dirty: false`. Run on 2026-12-09, 2,167.57 s, exit 0, all 8 integrity checks passed.
  - **Host:** Windows-10-10.0.26300, Intel64 Family 6 Model 154, 16 logical CPUs, CPython 3.11.9. AC power is operator-reported; the record does not include the power state.
  - **Pipeline stages (median):** `ingest` 3.13 s, `fingerprint` 0.73 s, `cluster` 25.83 s, `anchorages` 1.86 s, store build 0.25 s.
  - **API:** start-up 0.278 s; medians from 2.46 ms (`/`) to 131.08 ms (cluster hulls); every data route returns `405` on POST.
  - **H1 (H3 r8 vs BallTree, total time, per-trial speedup with Holm p):** 0.886× at 10k (p 0.0078), 0.992× at 50k (p 0.0938, not significant), **1.141×** at 100k (p 0.0078) and **1.266×** at full scale (p 0.0078). ARI = 1.0 and 0 fallbacks at every scale. Sensitivity: r7 is slower at every scale; r9 is faster only at full scale (1.051×).
  - **References:** the W7-02 references regenerated on the primary host are byte-identical to the Track A copies. `ingest/manifest.json` is host-specific and is not compared.
- **Secondary run kept for comparison:** the 2026-12-07 run (AMD host, battery, `b64ef4f` + uncommitted harness, 7,807 s). H3 r8 also wins at full scale there (1.067×), but BallTree is still faster at 100k. The crossover scale depends on the host, and it follows the query-and-prune ratio rather than index build time.
- **Status:** W8-01 is marked **Completed** in the results doc, milestones (v2.16), testing strategy, README and PROJECT_STATE. Charts move to W8-02. Next gate: W8-02.

### Added - Track A W8-01: Automated Benchmark Harness and First Full Run (2026-12-07; merged 2026-12-08, PR #31 `e324f74`)
- **Harness** (`src/aegismar/benchmarking/w8_01.py`, runner `experiments/benchmarks/w8_01_benchmark.py`): multi-trial timing of the v1.1 pipeline stages (`ingest`, `fingerprint`, `cluster`, `anchorages`, store build) with per-run output hashing and a `tracemalloc` pass, plus in-process read-only API latency (median/p95/min/max). H1 is measured with the unchanged locked W3-02 harness, extended with an exact paired sign-flip p-value and a Holm-adjusted confirmatory family.
- **Tests** (`tests/integration/test_w8_01_benchmark.py`): statistics, configuration guards, a synthetic end-to-end run and the runner.
- **Results** ([`docs/04-development/w8-01-benchmark-results.md`](docs/04-development/w8-01-benchmark-results.md)):
  - All 8 integrity checks passed.
  - H3 r8 vs BallTree total time is 0.754× / 0.900× / 0.957× / **1.067×** at 10k / 50k / 100k / full, all Holm-significant.
  - The host ran on battery, so absolute times are about 2× slower than W3-02. A clean-SHA re-run on AC power is pending. It was done on 2026-12-09; see the entry above.
- **`vessel_anomaly_v1` export received:** the 2025-01-01 file matches the contract (SHA-256 `56c8c63f…6743`, 702 incidents / 208 vessels, 0 consumer and producer violations), and `aegismar serve --anomalies` serves it.

### Added - Track A W7-02: End-to-End Pipeline Verification (2026-12-06; merged 2026-12-07, PR #29 `cf445b9`)
- **Integration tests** (`tests/integration/test_pipeline.py`): a deterministic synthetic day runs through the CLI (`ingest` → `cluster` → `anchorages`) and then the read-only API and dashboard. The tests cover determinism, BallTree/H3 equality, the offline static map, and the anomaly layer both empty (`--anomalies` omitted) and loaded from a contract-valid `vessel_anomaly_v1` fixture.
- **Cluster provenance:** `aegismar cluster` now records the input file SHA-256, `aegismar-logical-v1` fingerprint, row count and `max_rows` in `clustering_summary.json`.
- **Full-scale evidence** ([`docs/04-development/w7-02-e2e-verification.md`](docs/04-development/w7-02-e2e-verification.md)):
  - Raw CSV re-ingest is byte-identical to canonical v1.1 (`bdde2581…af48`).
  - W2-01 clusters were regenerated from v1.1 (241 clusters) and equal the earlier artifact.
  - Full-scale H3 r8 parity PASS.
  - W4-02 outputs reproduce byte for byte.
  - API timings and a headless-dashboard render are recorded. The real Track B export is still awaited.

### Documentation - Track B Completion: `vessel_anomaly_v1` Contract Agreed, ML-01 and ML-05 Completed (2026-12-05)
- **New:** [`docs/03-research/vessel-anomaly-v1-contract.md`](docs/03-research/vessel-anomaly-v1-contract.md), the agreed Track B → Track A incident GeoJSON contract: fields, types and nullability, factor groups, metadata, score meaning (ECDF percentiles, not probabilities), the 2025-01-01 example and how to regenerate and serve it.
- **ADR-010 §9 (amendment):** both track leads signed off `vessel_anomaly_v1` on 2026-12-05; it is no longer provisional. The ML proposal §10.2 draft (v1.4) and the collaboration plan §4.2 (v1.2) now point to the contract page.
- **Evidence Register v1.5:** new claim `CLM-ANO-09` (the 2025-01-01 export passes the producer and W5-01 consumer validators with 0 violations; 702 incidents, every one with a primary factor); 28 claims.
- **Status updates:** README, START-HERE, roadmap (v2.5), milestones (v2.9; ML-01 and ML-05 acceptance checks ticked), ML onboarding guide (v1.4), system architecture §3.7 (v2.4), ML-05 results §13 and PROJECT_STATE now show **ML-01 to ML-05 completed**.

### Added - Track B ML-05: `vessel_anomaly_v1` Incident Export (2026-12-04 – 2026-12-05, PR #24)
- **Exporter** (`src/aegismar/anomaly/export.py`): merges overlapping R1-alerted windows per vessel (ML-03 §6.4 rule) into incidents with geometry, `observation_source_rows`, per-factor scores and physical values, `motion_state` and data-quality context; producer-side `validate_vessel_anomaly_v1`.
- **CLI** (`experiments/anomaly/ml05_export_incidents.py`): uses only the frozen R1 model and threshold (SHA-256 checked), keeps the test-day firewall closed, checks the frozen DEV partition, refuses an existing output and a dirty git tree.
- **2025-01-01 export** (commit `2a96f01`, clean): 37,932 windows scored, 2,009 alerted, 702 incidents (208 vessels). Validated by the Track A W5-01 consumer (0 errors, 702 rows loaded).
- **Tests:** `tests/unit/test_anomaly_export.py` (20). Suite on `main` after PR #24: 581 tests (CI: 580 passed, 1 skipped), 97.46% coverage.

### Documentation - Track B ML-01 Literature Review (2026-12-04, `9082679`)
- **New:** [`docs/03-research/ml-01-literature-review.md`](docs/03-research/ml-01-literature-review.md): 25 references on AIS data limits, surveys, method families, evaluation without labels and explainability, mapped to Track B design choices.

### Documentation - Track B ML-05 Evaluation Results (2026-12-04)
- **New:** [`docs/03-research/ml-05-evaluation-results.md`](docs/03-research/ml-05-evaluation-results.md) records the single final test-day evaluation (provenance, all ML-03 §6/§7 metrics, the §8 hypothesis tests, the negative control, limitations and reproduction commands) and summarises the stage 3 validation for comparison.
- **Evidence Register v1.4:** `CLM-ANO-01` (H-ML1) moved from *Planned / Hypothesized* to *Experimentally Observed* with the result; new claims `CLM-ANO-06` (H-ML2 not established), `CLM-ANO-07` (clean false alarms and sensitivity at the frozen thresholds) and `CLM-ANO-08` (ML-05 automated checks); new §2.2 "Track B Evaluation Datasets" with the hashes of all four Track B days; new §4 item "Detects Injected Faults vs. Detects Real Maritime Anomalies"; 27 claims in total.
- **Status updates:** README, START-HERE, roadmap (v2.4), milestones (v2.5), ML onboarding guide (v1.3), system architecture §3.7 and PROJECT_STATE now show ML-03 v1.2 and ML-05 as *In Progress* (evaluation completed, `vessel_anomaly_v1` export pending). ML-05 is **not** marked completed because the export acceptance checks are still open.
- **Evaluation Protocol §3:** the superseded-by-ML-03 note now points to v1.2 (two development days) and to the ML-05 results.
- **Research Plan / ML Proposal (v1.3):** H2 gets a dated result note; the proposal's 2026-11-22 integrity notice ("no models implemented", "untested hypotheses") is kept as the original framing with a 2026-12-04 status note below it.

### Added - Track B ML-05: Detectors, Perturbation Harness and Test-Day Evaluation (2026-11-27 – 2026-12-04, PR #12)
- **Perturbation harness** (`src/aegismar/anomaly/evaluation.py`): A1/A2/B/C1/C2 perturbations re-derived through the production cleaner, ML-03 v1.1 eligibility rules, v1.2 eligible-context windows, window labels with unknown masking, PR-AUC / F1-at-threshold / event recall / attribution metrics, vessel-cluster bootstrap and incident merging.
- **Detectors:** R1 rule scorer with primary-factor attribution (`rules.py`); M1 Isolation Forest, M2 LOF and the B0 ST-DBSCAN noise baseline (`models.py`; one cached BallTree graph per radius gives labels identical to direct runs).
- **Stage 3 validation** (`experiments/anomaly/ml05_validation_run.py`, commit `9ee56b4`): thresholds and the B0 grid point (`eps300m_minpts10`) chosen on DEV-val and frozen; tag `ml05-freeze-v1`.
- **Stage 4 single final evaluation** (`experiments/anomaly/ml05_test_evaluation.py`, `src/aegismar/anomaly/final_evaluation.py`, run 2026-12-04 at `f614fc3`): SHA-256 guards on the frozen artefacts and code, a reproduction check (identical stage 3 scores), the ML-03 §8 paired vessel bootstrap and Holm–Bonferroni. **H-ML1 supported** (ΔF1 R1 − B0 = 0.415, one-sided 95% lower bound 0.385); **H-ML2 not established** (ΔPR-AUC M1 − R1 = −0.075). Results: `docs/03-research/ml-05-evaluation-results.md`.
- **Test days re-ingested** from clean `main` (`384a6f8`) into `lalb_20250114_v1_1/` and `lalb_20250122_v1_1/` for full manifest provenance (Parquet bytes identical to the 2026-11-23 files).
- **Tests:** `tests/unit/test_anomaly.py` (62) and `tests/unit/test_anomaly_final_evaluation.py` (8); suite 369 passed, 97.29% coverage (local).

### Changed - Track B ML-03 Evaluation Protocol v1.1 and v1.2 (2026-11-25 / 2026-11-27, PR #13)
- **v1.1 (D15–D18), before any test-day inspection:** second development day D0B = 2025-01-08 (`lalb_20250108/`, 124,485 rows, 351 vessels, file SHA-256 `cef1c933…`, fingerprint `ef80646a…`, ingested at `c468fd1`); joint MMSI-grouped split of DEV = D0 ∪ D0B (334 DEV-train / 145 DEV-val vessels, partition SHA-256 `7794e245…`); eligibility relaxed (SOG 1.5 kt, several injections per segment at least 60 min apart, at least 2 reports after a gap); 120-min gap configurations removed. Reason: under v1.0 no configuration reached 20 eligible injections.
- **v1.2 (D19), before any test-day inspection:** eligible-context windows become the primary evaluation population and the B0 negative control becomes mandatory, after a smoke run showed that on all windows B0 scored far above chance on faults it cannot observe (confounding by moving vs stationary windows).
- **Eligibility diagnostics** (`experiments/anomaly/ml05_eligibility_diagnostics.py`, DEV-val, seeds 1000–1002): A1/A2 46–48 injections (24 vessels), B 22–24 (15 vessels), C 16–18 (descriptive only on DEV-val).

### Added - Track B ML-04: Trajectory Feature Extractor (2026-11-25, PR #6)
- `src/aegismar/anomaly/features.py` implements ML-02 v1.0 (pair features F1–F13, window aggregates W1–W13, guards G1–G8, feed-wide outage detection) with 34 tests in `tests/unit/test_anomaly.py`; the test-day firewall (`check_test_day_firewall`) refuses held-out days from Parquet metadata alone.
- `experiments/anomaly/ml04_extract_features.py`: D0 run `EXP-ML04-D0-FEATURES` (37,932 windows; 251 train / 111 val vessels) and, after ML-03 v1.1, the DEV run `EXP-ML04-DEV-FEATURES` over both development days (479 vessels, 234 on both days).

### Documentation - Canonical Dataset v1.1 Reconciliation (2026-11-25)
- **Decision (track leads, 2026-11-25):** the post-W2-01 cleaned dataset v1.1 (`lalb_20250101_v1_1/`, file SHA-256 `bdde2581…`, logical fingerprint `d8a619f7…`) is canonical for Track A (from W3-02) and Track B. The historical v1.0 file (`4a7ca719…`, fingerprint `570b0fb0…`) remains the immutable baseline for the W2-01 and W3-01/W3-01B clustering runs.
- **Evidence (independently reproduced on a second workstation):** ingestion at `1b573ad` reproduces v1.0 byte-for-byte and current `main` reproduces v1.1 byte-for-byte; the versions differ in exactly 12 rows of derived kinematic columns, and clustering inputs after quality filtering are bit-identical (143,116 rows).
- **Evidence Register v1.1:** new §2.1 "Canonical Dataset Versions"; new claims `CLM-ING-07`, `CLM-ING-08` and Track B claims `CLM-ANO-02` to `CLM-ANO-05` (21 claims in total); `CLM-CLU-04`/`CLM-CLU-06` annotated as historical v1.0 with identical clustering inputs.
- **ADR-011 / ADR-009:** resolution note and dataset note added. **PROJECT_STATE / CLAUDE / GEMINI:** v1.1 path recorded as canonical and immutable; stale CI and open-PR statements corrected.
- **Safety fix:** README, installation guide, START-HERE and the ML onboarding guide no longer instruct `aegismar ingest … -o data/processed/lalb_20250101 --overwrite`, which would overwrite the immutable v1.0 file; they now write to `lalb_20250101_v1_1/`.
- **ML-02 v1.0.1 (editorial):** dataset path updated to the v1.1 folder; numbers and decisions unchanged. Track B script usage examples updated likewise.

### Documentation - Track B Documentation Sync after ML-01–ML-03 (2026-11-24)
- **README / START-HERE / Roadmap / Milestones**: Track B statuses updated (ML-01 in progress: data profiling completed, literature review pending; ML-02 and ML-03 completed; ML-04 next). Current-state test figures updated to 92 tests / 94% coverage. Stale "H3 not yet implemented" statements updated. ML-02/ML-03 linked from the documentation indexes.
- **Milestones**: Removed a stale duplicate copy of the W7-02, W8-01 and W8-02 specifications that sat after the Track B section, including a misplaced dashboard acceptance bullet under ML-05. The current versions in the Track A section are unchanged.
- **ML Onboarding Guide (v1.2)**: Corrected the Haversine import example (`haversine_distance_meters`); documented the on-disk Parquet row order `(mmsi, timestamp_utc, source_row)`; replaced the undocumented "decompress and slice" step with `scripts/slice_noaa_bbox.py` plus verified expected results; added the held-out test days, feed-wide outage and reporting-cadence limitations.
- **ML Proposal (v1.2)**: Added notes marking the parts superseded by ML-02 (low-speed guard, features) and ML-03 (rule thresholds, within-day split, perturbations). Corrected the input-contract row-order statement.
- **Evaluation Protocol §3 / Collaboration Plan §4.1**: Added a pointer to ML-03 as the authoritative Track B protocol; corrected the input-contract row-order statement.
- **Evidence Register**: CLM-ANO-01 now references the frozen ML-03 decision rules; the reproduction step no longer hard-codes 52 tests.
- **Track B leadership confirmed**: Kishakya reviewed and accepted the collaboration plan; "Proposed / pending review" qualifiers removed across README, CONTRIBUTING, the PR template, vision, scope, roadmap, collaboration plan, system architecture, research plan, ML proposal, evidence register, milestones, START-HERE and the onboarding guide. ADR-010 is unchanged as a historical record of its decision date.

### Added - Track B Milestones ML-01 (partial), ML-02, ML-03 (2026-11-23)
- **ML-01 data profiling** (`experiments/anomaly/ml01_profile_dataset.py`, PR #2): reproducible profile of the cleaned dataset (reporting cadence, SOG distribution, field availability, segmentation, kinematic ranges, feed-wide silences), recording the git commit and input SHA-256. Literature review still pending.
- **ML-02 feature specification v1.0** (`docs/03-research/ml-02-feature-spec.md`, PR #3) and supporting `experiments/anomaly/ml02_drift_breakdown.py`.
- **ML-03 evaluation protocol v1.0, frozen** (`docs/03-research/ml-03-evaluation-protocol.md`, PR #4): held-out test days 2025-01-14 and 2025-01-22, stratified vessel-disjoint split, perturbation framework, baselines, metrics and statistical decision rules.
- **NOAA slicer** (`scripts/slice_noaa_bbox.py`): stream-decompresses a NOAA `.csv.zst` daily extract with pyarrow (no new dependency) and slices a bounding box byte-for-byte. Reproduces the documented 2025-01-01 sample exactly (143,156 rows, 362 vessels, SHA-256 `42e4f766…`).

### Fixed & Hardened - Milestone W3-01B: H3 Correctness Contract Finalization (2026-11-23)
- **H3 Correctness Contract Finalization**:
  - Removed all statements claiming unconditional global mathematical completeness for H3 discrete hexagonal candidate generation.
  - Formalized two-tier empirical support contract: calibrated regional indexing on resolutions 7, 8, 9 within documented clearance tables vs fail-closed rejection or BallTree fallback for uncalibrated configurations.
- **Fail-Closed Unsupported Configuration Handling**:
  - Replaced unproven ring extrapolations and approximations in `compute_safe_k_ring` with strict fail-closed validation: uncalibrated resolutions or radii exceeding empirical clearance tables raise `ValueError` unless `allow_uncalibrated=True` is explicitly specified.
  - Configured `H3NeighborhoodProvider` to route unsupported configurations cleanly to `BallTreeNeighborhoodProvider` when fallback is enabled, or fail closed with `ValueError` when fallback is disabled.
  - Added explicit experimental opt-in via `allow_uncalibrated=True` (and `STDBSCANConfig(h3_allow_uncalibrated=True)`), logging clear warnings and marking execution metadata as `completeness_contract = "experimental_uncalibrated"`.
- **Dataset-Scoped Parity Verification Command (`aegismar verify-parity`)**:
  - Implemented `verify_dataset_h3_balltree_parity` and the `aegismar verify-parity` CLI subcommand with dataset SHA-256 verification and comprehensive bit-for-bit parity reporting.
  - Validated full CSR graph parity (`indptr`, `indices`) and clustering parity across all 143,116 observations of `cleaned_ais.parquet` (SHA-256: `4a7ca719dc2a3d9959cc4166edff773ca09156d8d914e54d0ab5f851ece5e88b`) with 0 fallbacks and identical cluster accounting.
- **Targeted Test Suite Expansion**:
  - Added test fixtures 28–32 in `tests/unit/test_h3_neighbors.py` covering unsupported resolutions, radii limits, experimental opt-in, contract metadata, and parity verification.
  - Added `test_cli_verify_parity_command` in `tests/unit/test_cli.py`.
  - Expanded automated test suite to 92 passing tests at 94% repository coverage (98% in `h3_neighbors.py`).


### Fixed & Hardened - Milestone W3-01A: H3 Completeness Audit & Correctness Hardening (2026-11-23)
- **H3 Spherical Clearance Mathematics Audit**:
  - Audited planar regular hexagon apothem formulas ($k \cdot 2 r_{\text{inscribed}} = k \sqrt{3} s$) against spherical Snyder equal-area icosahedron projections; clarified edge length variance ($\sim 1.4\times$) and 12 pentagonal face distortions.
  - Eliminated unsupported global analytical theorems in favor of **Option B**: experimental H3 candidate acceleration supported by an observable, fail-closed reference fallback policy.
  - Reconciled documentation in `src/aegismar/clustering/h3_neighbors.py`, `docs/02-architecture/decisions/ADR-009-planned-h3-candidate-acceleration.md`, `docs/03-research/evaluation-protocol.md`, and `docs/03-research/evidence-register.md`.
- **Fail-Closed Safety & Validation Hardening**:
  - Configured `H3NeighborhoodProvider` and `STDBSCANConfig` to strictly reject undersized $k$-rings (`k_ring < safe_k`) with `ValueError`, preventing silent candidate omissions.
  - Hardened discrete expansion exception handling: `h3.grid_disk` failures mark cells for BallTree fallback when enabled; raise `RuntimeError` immediately when fallback is disabled. Silent self-cell downgrades eliminated.
  - Hardened near-pentagon fallback: precomputes whether any cell in `grid_disk(c, k)` is a pentagon (`near_pentagon`); routes near-pentagon hexagons to BallTree fallback when `fallback_on_pentagons` is enabled, or fails closed with `RuntimeError` if fallback is disabled.
  - Extended `STDBSCANConfig` with `h3_fallback_on_pentagons: bool = False` with strict boolean validation.
  - Granular diagnostic instrumentation: separated `cell_mapping_time_seconds`, `candidate_precomputation_time_seconds`, `candidate_retrieval_time_seconds`, `temporal_filtering_time_seconds`, `distance_filtering_time_seconds`, and `fallback_reasons`.
- **Adversarial Unit Test Suite**:
  - Added 7 new adversarial test fixtures (fixtures 21–27) to `tests/unit/test_h3_neighbors.py` covering undersized $k$-ring rejection, forced `grid_disk` failures, disabled fallback exceptions, near-pentagon hexagon fallback, sub-meter cell vertex point pairs, multi-region oracle parity (Equator, English Channel, Arctic), and clearance boundary transitions.
  - Test suite expanded to 86 tests passing at 93% total repository code coverage.
- **Empirical Parity on Authentic NOAA AIS Data**:
  - Evaluated full CSR graph parity between `BallTreeNeighborhoodProvider` and `H3NeighborhoodProvider` on all 143,116 analyzed observations (13,188,256 edges) of `data/processed/lalb_20250101/cleaned_ais.parquet`:
    - Bit-for-bit identical CSR graphs: `indptr` (100.0000% degree identity) and `indices` (100.0000% neighbor identity across all 13,188,256 edges).
    - Achieved 1.34x graph query speedup (31.28 s vs 41.98 s) with 0 fallbacks.


### Documentation & Governance - Dual-Track Roadmap & Milestone Harmonization (2026-11-23)
- **Eliminated Week 5 Anomaly Detection Ambiguity**:
  - Reconciled milestone tracking across `README.md`, `docs/01-project/roadmap.md`, `docs/04-development/milestones.md`, `docs/01-project/scope.md`, and `docs/START-HERE.md`.
  - Reassigned Track A Week 5 to **Platform Analytical Storage & Contract Integration** (`W5-01`), focusing on in-process DuckDB query layer integration and validation of the provisional `vessel_anomaly_v1` GeoJSON contract.
  - Fully transitioned Behavioral Trajectory Anomaly Detection to **Track B (Lead: Kishakya)**, governed by dedicated milestones `ML-01` through `ML-05` on an independent, flexible schedule without artificial week-number deadlines.
  - Decoupled `W6-01` (FastAPI serving) and DuckDB storage from blocking on ML model completion.
  - Updated the official Milestone Tracking Board in `milestones.md` into distinct Track A and Track B tables with explicit capacities, deliverables, and acceptance criteria.

### Added - Milestone W3-01: H3 Spatial Indexing, Neighborhood Completeness & Correctness Verification (2026-11-22)
- **H3 Discrete Hexagonal Neighborhood Provider**:
  - Implemented `H3NeighborhoodProvider` in `src/aegismar/clustering/h3_neighbors.py` conforming to the `NeighborhoodProvider` protocol.
  - Implemented `compute_safe_k_ring(resolution, eps_spatial_m)` enforcing geometric candidate lower bounds ($\ge 988\text{ m}$ for Res 7, $\ge 395\text{ m}$ for Res 8, $\ge 371\text{ m}$ for Res 9 with $k=2$) guaranteeing zero missing spatial neighbors across cell boundaries.
  - Implemented inclusive temporal candidate slicing per cell using `np.searchsorted` in $O(\log M_{\text{cell}})$, eliminating temporal edge effects.
  - Pre-filtered active candidate cells present in the dataset using `h3.grid_disk(c, k)`.
  - Added defense-in-depth fallback mechanism to `BallTreeNeighborhoodProvider` for pentagonal cells and query exceptions.
- **Engine & CLI Integration**:
  - Extended `STDBSCANConfig` with `provider` (`balltree_haversine` vs `h3_haversine`), `h3_resolution` (7, 8, 9; default 8), `h3_k_ring`, and `h3_enable_fallback`.
  - Added `provider_metrics` tracking to `STDBSCANResult` and `summary_dict()`.
  - Implemented `run_h3_st_dbscan(...)` convenience runner in `src/aegismar/clustering/st_dbscan.py`.
  - Extended CLI `cluster` subcommand with `--provider`, `--h3-resolution`, and `--h3-k-ring` options with 100% backward compatibility.
  - Pinned `h3>=4.0.0` in `pyproject.toml` and locked `h3==4.5.1` in `uv.lock`.
- **Automated Verification & Real Data Parity**:
  - Authored comprehensive test suite `tests/unit/test_h3_neighbors.py` with 20 fixture categories (same-cell, adjacent, multi-ring, cell boundaries $\delta \le 10\text{ m}$, exact thresholds, dense/sparse cells, pentagons, high latitudes, antimeridian crossing, randomized oracle parity, input permutation invariance, determinism, empty inputs, invalid configs, quality filters, and fallback logging).
  - Validated 100.00% exact parity (143,116 / 143,116 label matches, 143,116 / 143,116 role matches) on the authentic NOAA San Pedro Bay dataset (241 clusters, 136,276 core, 934 border, 5,906 noise; 0 fallbacks).
  - Raised automated test count to 77 tests passing at 93% total repository code coverage.

### Documentation & Quality - Milestone DOC-01A: Research Documentation Accuracy & Collaborator Readiness (2026-11-22)
- **Evidence Register Claim Count Reconciliation**:
  - Audited `docs/03-research/evidence-register.md` to reconcile claim accounting, formally indexing all 15 claims across the evidentiary hierarchy (10 Tested by Automated Checks, 2 Experimentally Observed, 1 Reported by Development Assistant, 2 Planned or Hypothesized).
  - Qualified `CLM-CLU-02` (runtime determinism within tested Python environment) and `CLM-CLU-05` (uninstrumented dev log timing vs instrumented summary JSON).
- **Parquet Compression Alignment**:
  - Verified codebase implementation defaults to `zstd` compression across `src/aegismar/ingestion/storage.py` and `src/aegismar/clustering/export.py`, and verified on-disk Parquet files are `ZSTD`-compressed. Corrected outdated mentions of Snappy in `docs/START-HERE.md`, `CHANGELOG.md`, and `development-log.md`.
- **Pre-Commit Quality Gate vs. CI Clarification**:
  - Replaced claims of "passing in CI/CD" with "passing in local test suite verification" since GitHub Actions workflows are not yet configured.
- **Evidence-Based Language Qualification**:
  - Qualified claims regarding cross-machine floating-point reproducibility, AIS reception gaps versus clandestine transponder deactivation, potential navigational hazards requiring operator review, and microservice serialization overhead.
- **Comprehensive Onboarding Workflow**:
  - Embedded the verified 11-step collaborator onboarding checklist into `docs/START-HERE.md` Section 13 with verified commands and relative links.

### Documentation & Research Traceability - Milestone DOC-01 (2026-11-22)
- **Research-Oriented START HERE Guide**:
  - Authored comprehensive `docs/START-HERE.md` as the primary onboarding entry point for both researchers and external evaluators. Covers maritime problem context, AIS telemetry strengths and limits, platform capabilities, dual-track structure, architecture rationale, verified measurements, baseline reproduction steps, code/experiment navigation, and next milestones.
- **Evidence-Backed Architecture Decision Records (ADRs 001–010)**:
  - Created ADR register `docs/02-architecture/decisions/README.md` and authored 9 new formal Architecture Decision Records alongside updated `ADR-001`:
    - `ADR-001`: Modular Monolith Architecture for Solo/Collaborative Research Platform
    - `ADR-002`: Historical AIS Batch Telemetry as Primary Research Data Source
    - `ADR-003`: Canonical PyArrow Schema with Explicit Quality Flags & Sentinel Nullification
    - `ADR-004`: Apache Parquet Columnar Storage with Manifest Verification
    - `ADR-005`: Scikit-Learn BallTree with Haversine Metric as Reference Neighbor Search Engine
    - `ADR-006`: Strict Dual-Threshold Spatiotemporal Neighborhood Semantics in Integer Microseconds
    - `ADR-007`: Deterministic Core-First Labeling Policy for ST-DBSCAN (`stdbscan-core-first-v1.0`)
    - `ADR-008`: Independent $O(N^2)$ Brute-Force Geodesic Test Oracle for Verification
    - `ADR-009`: Uber H3 Discrete Hexagonal Grid as Correctness-Preserving Candidate Neighbor Generator
    - `ADR-010`: Decoupled Parallel Behavioral ML Workstream with Contract-Based Integration
- **Research Evidence Register & Claims Matrix**:
  - Authored `docs/03-research/evidence-register.md`, creating a traceable claims matrix reconciling 14 specific technical claims across ingestion and BallTree clustering with dataset provenance hashes, commit SHAs, configuration parameters, and verification statuses.
  - Reconciled technical facts: clearly distinguished raw observations (143,156), cleaned observations (143,124), filtered inputs (143,116), visualized preview points (5,000), unique vessels (362 MMSIs), and density clusters (241 exploratory clusters); added explicit guardrails clarifying that density clusters are not confirmed anchorages, oracle matching is not detection accuracy, and single runs are not multi-trial benchmarks.
- **Scientific Refinement of ML Proposal**:
  - Updated `docs/03-research/vessel-behavior-ml.md` (v1.1) with domain corrections: clarified that AIS gaps stem predominantly from crane shadowing and line-of-sight limits rather than deliberate transponder disabling; noted that crabbing angles occur naturally in currents; reinforced that Isolation Forest scores are non-probabilistic isolation indices; labeled example incidents as purely synthetic documentation examples; marked the `vessel_anomaly_v1` GeoJSON contract as provisional.
- **Onboarding & Governance Alignment**:
  - Updated `docs/05-guides/ml-research-onboarding.md` and `docs/01-project/collaboration-plan.md` to reinforce the "One team, one initiative, one integrated product, two complementary lead areas" model with flexible pacing, zero bureaucratic drag, experiment logging guidelines, negative finding documentation, and AI coding assistant safety rules.
  - Updated `README.md` with prominent tip linking to `docs/START-HERE.md` and expanded documentation index.

### Documentation & Collaboration - Collaboration Foundation & ML Research Track (2026-11-22)
- **Collaborative Research Tracks**:
  - Established dual-track collaborative research architecture between Lead Researcher NipunaBhanuka18 (AIS ingestion, BallTree reference ST-DBSCAN, Uber H3 optimization, stay-point/anchorage intelligence) and proposed ML Research Collaborator Kishakya (vessel trajectory feature engineering, unsupervised kinematic anomaly detection, explainable incident generation).
  - Maintained the intact 8-week solo clustering roadmap for Track A while defining Track B as an independent parallel research track with its own schedule.
- **ML Research Proposal & Onboarding Documentation**:
  - Authored `docs/03-research/vessel-behavior-ml.md` (marked `PROPOSAL — NOT FINALIZED`), defining problem formulation, research questions (RQ-ML1, RQ-ML2), hypotheses, canonical telemetry fields, trajectory windowing, kinematic feature definitions, rule-based baseline, Isolation Forest baseline, alternative baselines (LOF, Mahalanobis), evaluation methodology (vessel-disjoint & chronological splits, synthetic perturbation limits), and open decisions for Kishakya.
  - Authored `docs/05-guides/ml-research-onboarding.md`, providing a 15-point comprehensive onboarding guide covering problem domain, completed milestones, setup via `uv`, running tests, cleaned AIS Parquet schema, reproducible data acquisition, module boundaries, branch workflow (`feat/ml-...`), AI assistant safety, experiment tracking, protected files, and initial tasks ML-01 to ML-04.
- **Shared Integration Contracts**:
  - Documented canonical AIS input contract based on 19 standardized columns in `cleaned_ais.parquet`.
  - Defined proposed `vessel_anomaly_v1` GeoJSON Feature output contract (`incident_id`, `mmsi`, timestamps, observation source rows, model id/version, non-probabilistic anomaly score, primary factor, factor contributions, data quality context).
- **Collaboration Infrastructure**:
  - Created `CONTRIBUTING.md` outlining quality gates, branching conventions, data protection, and reproducibility standards.
  - Created `.github/pull_request_template.md` providing a lightweight PR checklist for track categorization, quality checks, data protection, and experiment tracking.
  - Authored `docs/01-project/collaboration-plan.md` defining track responsibilities, module ownership, conflict resolution, and academic co-authorship principles.
- **Project Documentation Updates**:
  - Updated `README.md`, `docs/01-project/vision.md`, `docs/01-project/scope.md`, `docs/01-project/roadmap.md`, `docs/02-architecture/system-architecture.md`, and `docs/03-research/research-plan.md` with multi-engine architecture, parallel research tracks, and updated Mermaid component diagrams (zero application or scientific code changes).

### Documentation & Visualization - Milestone W2-CLOSE (2026-11-18)
- **Public Clustering Visualization**: Captured genuine headless-browser PNG screenshot of the recorded Week 2 Los Angeles / Long Beach BallTree ST-DBSCAN spatial preview at `docs/assets/w2-balltree-clustering.png` (60.4 KB, no vessel identifiers or private paths) and embedded it in `README.md` with full exploratory methodology caveats.
- **Week 2 Portfolio Finalization**: Recorded the pre-Week 3 BallTree reference baseline summary in `README.md` and finalized Week 2 closure records in `docs/04-development/milestones.md`, `docs/04-development/development-log.md`, and `CHANGELOG.md` (zero application or scientific code changes).

### Added & Fixed - Milestone W2-01 (2026-11-18)
- **Ingestion Hardening & Audit Corrections**:
  - Updated `sanitize_mmsi` (`src/aegismar/ingestion/cleaner.py`) to strictly accept integer-format MMSIs and reject malformed decimal/float/boolean inputs rather than truncating.
  - Hardened duplicate and same-timestamp conflict semantics: exact deduplication requires full-record equality; same-position differing metadata is preserved with `TIMESTAMP_METADATA_CONFLICT`; conflicting same-timestamp observations never produce fictitious zero-time movement estimates (`distance_nm`, `implied_speed_knots`, `elapsed_seconds`, `prev_source_row` set to `None`).
  - Hardened `detect_and_build_column_mapping` (`src/aegismar/ingestion/schema.py`) to reject duplicate raw headers and ambiguous mixed legacy/modern canonical mappings (e.g., `LAT` + `latitude`, `mmsi` + `MMSI`) via `SchemaAdapterError`.
  - Corrected documentation (`pipeline.py`, `brs.md`, `srs.md`, `datasets.md`) to state explicitly that MVP ingestion materializes rows in memory in Python lists prior to `zstd`-compressed Parquet serialization rather than bounded-memory streaming.
- **Reference BallTree ST-DBSCAN Engine**:
  - Added `numpy` and `scikit-learn` via `uv` (`h3` intentionally deferred to Week 3).
  - Implemented typed configuration (`src/aegismar/clustering/config.py`: `QualityFilterPolicy`, `STDBSCANConfig`), canonical data structures & Parquet loader (`src/aegismar/clustering/types.py`), and `BallTreeNeighborhoodProvider` (`src/aegismar/clustering/balltree_neighbors.py`) using `metric="haversine"` with `[lat_rad, lon_rad]` radians, chunked batch queries, exact integer-microsecond temporal filtering, and exact Haversine pruning.
  - Implemented provider-agnostic deterministic core-first ST-DBSCAN (`src/aegismar/clustering/st_dbscan.py`, policy `stdbscan-core-first-v1.0`) with ascending canonical core-index component numbering and nearest-core border tie-breaking.
  - Implemented result exporters (`src/aegismar/clustering/export.py`) writing Parquet assignments, summary JSON, compact GeoJSON preview, and offline SVG static HTML map, plus CLI subcommand `aegismar cluster`.
- **Independent Brute-Force Oracle & Test Suite**:
  - Implemented isolated $O(N^2)$ `BruteForceNeighborhoodOracle` and `verify_provider_against_oracle` (`src/aegismar/spatial/oracle.py`) with safety cap ($N \le 5{,}000$).
  - Authored all 16 critical ST-DBSCAN fixtures, randomized oracle tests, ingestion regression tests, and CLI cluster tests (`tests/unit/test_st_dbscan.py`, `tests/unit/test_oracle.py`, `tests/unit/test_ingestion.py`, `tests/unit/test_cli.py`): 52 tests passing, 95% total code coverage.
- **Exploratory Real AIS Baseline (Los Angeles / Long Beach)**:
  - Executed BallTree ST-DBSCAN on `data/processed/lalb_20250101/cleaned_ais.parquet` (`eps_spatial_m=300.0`, `eps_temporal_s=900.0`, `min_samples=5`, excluding 8 `TIMESTAMP_POSITION_CONFLICT` rows -> 143,116 analyzed): 241 clusters, 136,276 core, 934 border, 5,906 noise; 13.68 s uninstrumented wall time (38.01 s / 225.83 MB peak heap under `tracemalloc`); 100% oracle match on 1,000-row real subset; 100% deterministic across repeated runs.

### Added - Milestone W1-02B (2026-11-14)
- **AIS Ingestion & Cleaning Engine**:
  - Implemented `src/aegismar/common/` domain constants, ITU sentinels, and typed dataclasses (`CanonicalPing`, `IngestionManifest`).
  - Implemented spherical geodesic haversine metric module (`src/aegismar/spatial/haversine.py`).
  - Implemented dual-format schema adapter (`src/aegismar/ingestion/schema.py`) supporting NOAA 2025 (`snake_case`) and legacy 2018–2024 (`PascalCase`) CSV headers.
  - Implemented cleaning and validation engine (`src/aegismar/ingestion/cleaner.py`): ISO 8601 UTC timestamp parsing, 9-digit zero-padded MMSI preservation, sentinel nullification (`102.3`, `360.0`, `511`, `15`), duplicate consolidation, same-timestamp coordinate conflict flagging, deterministic trajectory sorting, and implied speed calculation ($>50\text{ kt}$).
  - Implemented columnar storage writer (`src/aegismar/ingestion/storage.py`) writing zstd-compressed Parquet files and cryptographic `manifest.json`.
  - Implemented end-to-end pipeline runner (`src/aegismar/ingestion/pipeline.py`) with source SHA-256 computation and overwrite protection.
  - Added `tzdata` dependency for cross-platform IANA timezone support.
- **CLI Interface**:
  - Added CLI entrypoint `aegismar ingest` (`src/aegismar/cli.py`, `src/aegismar/__main__.py`) supporting `--input`, `--output`, `--speed-threshold`, and `--overwrite`.
- **Unit Testing & Test Fixtures**:
  - Added synthetic CSV test fixtures (`tests/fixtures/synthetic_2025_sample.csv`, `synthetic_legacy_sample.csv`).
  - Authored comprehensive test suites: 16 ingestion unit tests (`test_ingestion.py`) and 7 CLI tests (`test_cli.py`). Total 25 tests passing with 91% code coverage.
- **Production Dataset Ingestion**:
  - Ingested authentic Los Angeles / Long Beach sample (`sample_lalb_20250101.csv`): 143,156 input rows scanned, 143,124 output rows generated in 7.19s, 32 duplicates consolidated, 8 coordinate conflicts flagged, 18 implied speed violations flagged into `data/processed/lalb_20250101/cleaned_ais.parquet` (4.15 MB) and `manifest.json`.

### Added - Milestone W1-02A (2026-11-14)
- **NOAA 2025 Dataset Investigation**: Acquired genuine nationwide sample `ais-2025-01-01.csv.zst` (192.82 MB, preserved in `data/raw/`), identified NOAA 2025 schema evolution (snake_case, coordinate order swap, sentinel nullification).
- **Study Region Selection**: Empirically profiled candidate regions and selected Los Angeles / Long Beach (San Pedro Bay) with 143,156 records across 362 vessels; documented anchorage/berth disambiguation framework in `docs/03-research/datasets.md`.
- **Requirements & Documentation Alignment**: Clarified schema adaptability in `docs/01-project/srs.md` and neutralized speculative claims in `README.md`.

### Added - Milestone W1-01 (2026-11-14)
- **Repository Setup**: Initialized Git repository structure with Python-first modular monolith layout (`src/aegismar`).
- **Toolchain & Packaging**: Configured `pyproject.toml` using `hatchling` build backend and pinned CPython `3.11.9` with `uv` package manager.
- **Quality Gates**: Configured Ruff (linting and formatting), Mypy (strict static type checking), and Pytest with initial smoke tests (`tests/test_smoke.py`).
- **Data Protection**: Established strict `.gitignore` rules preventing tracking of raw/processed AIS datasets, caches, virtual environments, and benchmark outputs, while preserving test fixtures.
- **Documentation Architecture**:
  - `docs/01-project/`: Vision, BRS (Draft v2.1), SRS (Draft v2.1), Scope breakdown, and 8-week Roadmap.
  - `docs/02-architecture/`: System Architecture and ADR-001 (Modular Monolith Decision).
  - `docs/03-research/`: Research Plan (H3 vs BallTree ST-DBSCAN), Evaluation Protocol, and Dataset Strategy.
  - `docs/04-development/`: Milestones, Development Log, and Testing Strategy.
  - `docs/05-guides/`: Developer Installation Guide.
  - Root `README.md` linking the entire documentation tree.

