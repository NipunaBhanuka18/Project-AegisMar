# Milestone Schedule & Tracking

> **Project AegisMar: Explainable Maritime Traffic Intelligence & Vessel Behavior Anomaly Detection Platform**

**Document Version:** 2.16 (2026-12-09: W8-01 completed: primary run at `main` `e324f74`, clean, AC power (operator-reported); next gate W8-02; 2026-12-07: W8-01 harness implemented and first full run recorded on `feat/bench-w8-01-benchmarks`, pending review; real `vessel_anomaly_v1` export received and verified; 2026-12-07: W7-02 completed, PR #29 `cf445b9` merged; next gate W8-01; Track B anomaly export still awaited; 2026-12-06: W7-02 implemented on `feat/clu-w7-02-e2e-pipeline`; 2026-12-06: W7-01 closed out, PR #26 and dashboard polish PR #27 merged; Track B anomaly export awaited; 2026-12-05: W7-01 dashboard implemented; 2026-12-05: ML-01 and ML-05 completed, `vessel_anomaly_v1` agreed and exported (PR #24); 2026-12-05: W6-01 completed; 2026-12-05: W5-01 completed; 2026-12-04: W4-02 completed; ML-03 v1.1/v1.2 amendments recorded; ML-05 evaluation completed)  
**Status:** Collaborative Dual-Track Milestone Architecture  
**Research Tracks & Capacity:**  
- **Track A (Maritime Traffic & Geospatial Clustering Lead):** NipunaBhanuka18 (200 Hours across 8 Weeks, 25 Hours/Week)  
- **Track B (Vessel Behavior ML Track Lead):** Kishakya *(independent parallel schedule)*  
**Status Key:** `Planned` | `In Progress` | `Completed` | `Deferred`  

---

## 1. Track A Milestone Tracking Board (Maritime Traffic & Platform Foundation)

**Lead:** NipunaBhanuka18  
**Scope:** AIS Data Engineering, BallTree/H3 ST-DBSCAN Clustering, Stay-Point & Anchorage Intelligence, Analytical Storage, FastAPI Serving, Web Map UI, and Benchmarking.

| Milestone ID | Target Week | Target Deliverable | Est. Hours | Status | Dependencies |
|---|---|---|---|---|---|
| **W1-01** | Week 1 | Repository Initialization & Documentation Foundation | 10 h | **Completed** | None |
| **W1-02A** | Week 1 | NOAA AIS Dataset Selection & Schema Investigation | 5 h | **Completed** | W1-01 |
| **W1-02B** | Week 1 | Production AIS Ingestion, Sentinel Handling & Parquet Storage | 10 h | **Completed** | W1-02A |
| **W2-01** | Week 2 | Ingestion Corrections, BallTree Reference ST-DBSCAN & Brute-Force Oracle | 15 h | **Completed** | W1-02B |
| **DOC-01** | Week 2+ | Evidence-Backed Research & Engineering Documentation | 10 h | **Completed** | W2-01 |
| **DOC-01A** | Week 2+ | Research Documentation Accuracy & Collaborator Readiness | 4 h | **Completed** | DOC-01 |
| **W3-01** | Week 3 | H3 Candidate Optimization & Completeness Verification | 15 h | **Completed** | W2-01 |
| **W3-01A** | Week 3 | H3 Completeness Audit, Correctness Hardening & PR Preparation | 6 h | **Completed** | W3-01 |
| **W3-01B** | Week 3 | H3 Correctness Contract Finalization | 4 h | **Completed** | W3-01A |
| **W3-02A** | Week 3 | Dataset Provenance & Deterministic Fingerprinting | — | **Completed** | W3-01B |
| **W3-02** | Week 3 | Comparative H1 Benchmarking (BallTree vs. H3) | 10 h | **Completed** | W3-01B, W3-02A |
| **W4-01** | Week 4 | Stay-Point Extraction & Berth Polygon Exclusion | 15 h | **Completed** | W3-02 |
| **W4-02** | Week 4 | Anchorage Dwell Metrics & Utilization Analytics | 10 h | **Completed** | W4-01 |
| **W5-01** | Week 5 | DuckDB In-Process Analytics & Contract Integration | 15 h | **Completed** | W3-02, W4-02 |
| **W6-01** | Week 6 | Read-Only FastAPI Service Implementation | 10 h | **Completed** | W5-01 |
| **W7-01** | Week 7 | Interactive Geospatial Web Map Dashboard | 15 h | **Completed** (PR #26) | W6-01 |
| **W7-02** | Week 7 | End-to-End Pipeline Integration & Verification | 10 h | **Completed** (PR #29) | W7-01 |
| **W8-01** | Week 8 | Automated Benchmark Execution (10k, 50k, 100k, full) | 15 h | **Completed** (PR #31) | W7-02 |
| **W8-02** | Week 8 | Reproducibility Package, Final Audit & Thesis Report | 10 h | **Completed** (2026-12-30) | W8-01 |

> **Week 3 (Track A) complete — 2026-11-28.** W3-01, W3-01A, W3-01B, W3-02A and W3-02 are complete. Next gate: Week 4, W4-01 (stay-point extraction and berth polygon exclusion), then W4-02 (anchorage dwell and utilization analytics).

> **Week 4 (Track A) complete — 2026-12-04.** W4-01 and W4-02 are complete. Next gate: W5-01 (DuckDB in-process analytics and contract integration).

> **W5-01 (Track A) complete — 2026-12-05.** DuckDB analytical storage and consumer-side `vessel_anomaly_v1` validation are implemented. Next gate: W6-01 (read-only FastAPI service).

> **W6-01 (Track A) complete — 2026-12-05.** The read-only FastAPI service and `aegismar serve` are implemented over the W5-01 store. Next gate: W7-01 (interactive geospatial web map dashboard).

> **W7-01 (Track A) complete — 2026-12-05 (merged in PR #26 `14c56c1`; basemap, rendering, contract-copy and theme polish merged in PR #27 `91db33d`; both 2026-12-06).** The real `vessel_anomaly_v1` export is still awaited from Track B, and W7-02 regenerates the W2-01 clusters from v1.1. The zero-build-step map dashboard is served by `aegismar serve` at `/`. Next gate: W7-02 (end-to-end pipeline integration and verification).

> **W7-02 (Track A) complete — 2026-12-07 (merged in PR #29 `cf445b9`; `main` CI run 47855650558 passed).** The pipeline runs end to end from the raw CSV to the dashboard, the W2-01 clusters are regenerated from v1.1 with the input hash recorded, and full-scale parity and API timings are recorded in [`w7-02-e2e-verification.md`](w7-02-e2e-verification.md). The real `vessel_anomaly_v1` export is still awaited from Track B; W8-01 does not depend on it. Next gate: W8-01 (automated benchmark execution).

> **W8-01 (Track A) complete — 2026-12-09.** The harness was merged in PR #31 (`e324f74`). The evidence-grade run was made from that clean merge commit on AC power (operator-reported) on 2026-12-09: 2,167.57 s, exit 0, all 8 integrity checks passed. H3 r8 vs BallTree (total time, Holm-adjusted) is 0.886× at 10k, parity at 50k (not significant), 1.141× at 100k and **1.266×** at full scale, with exactness preserved. An earlier battery-powered run on another host is kept for comparison: it shows the crossover scale depends on the host. See [`w8-01-benchmark-results.md`](w8-01-benchmark-results.md). **W8-02 completed — see [`docs/04-development/w8-02-evaluation-report.md`](w8-02-evaluation-report.md) for the report, the seven figures and the one-command reproduction script.** No further Track A gates planned; the `v0.1.0` tag is gated on a post-PR-#34 release check on a clean tree.

---

## 2. Track B Milestone Tracking Board (Vessel Behavior ML & Anomaly Detection)

**Lead:** Kishakya  
**Scope:** Vessel Trajectory Feature Engineering, Explainable Rule-Based Kinematic Scoring, Unsupervised Anomaly Modeling (Isolation Forest / LOF), Controlled Perturbation Evaluation, and Explainable GeoJSON Incident Export.  
**Schedule Governance:** Independent parallel schedule; milestones advance based on Kishakya's availability without hard week-number deadlines.

| Milestone ID | Target Phase | Target Deliverable | Est. Hours | Status | Dependencies |
|---|---|---|---|---|---|
| **ML-01** | Phase 1 | Domain Literature, AIS Schema & Telemetry Review | 10 h | **Completed** (data profiling, PR #2; [literature review](../03-research/ml-01-literature-review.md)) | None (Cleaned Parquet available) |
| **ML-02** | Phase 2 | Vessel Trajectory Kinematic Feature Specification | 15 h | **Completed** | ML-01 (profiling) |
| **ML-03** | Phase 3 | Baseline Models & Evaluation Protocol Freezing | 15 h | **Completed** | ML-02 |
| **ML-04** | Phase 4 | Feature Engineering Module & Baseline Experiments | 20 h | **Completed** (PR #6) | ML-03, `cleaned_ais.parquet` |
| **ML-05** | Phase 5 | Anomaly Model Evaluation & `vessel_anomaly_v1` Export | 20 h | **Completed** (evaluation on the test days, PR #12; `vessel_anomaly_v1` export, PR #24; [contract](../03-research/vessel-anomaly-v1-contract.md)) | ML-04 |

---

## 3. Milestone Detail Specifications — Track A (Platform & Clustering)

### Milestone W1-01: Repository Initialization & Documentation Foundation
- **Goal:** Establish a robust, reproducible Git repository, CPython 3.11 environment, testing/linting/typing quality gates, and exhaustive documentation architecture.
- **Estimated Hours:** 10 Hours
- **Status:** **Completed** (Implementation & audit verified; initial commit and GitHub push authorized)
- **Planned Deliverables:**
  - `.python-version` pinned to 3.11.9
  - Strict `.gitignore` protecting raw data and caches
  - `pyproject.toml` with `hatchling`, Ruff, Pytest, and Mypy
  - Locked `uv.lock`
  - Complete `docs/` hierarchy (`01-project`, `02-architecture`, `03-research`, `04-development`, `05-guides`)
  - Root `README.md` and `CHANGELOG.md`
  - Smoke test suite (`tests/test_smoke.py`)
- **Acceptance Checks:**
  - [x] `uv sync --locked` succeeds without error
  - [x] `pytest` passes 100% (`test_package_import`, `test_python_runtime_version`)
  - [x] `ruff check .` and `ruff format --check .` exit cleanly (0 errors)
  - [x] `mypy src tests` passes in strict mode
  - [x] Documentation index links resolve properly (15 relative links, 2 heading anchors)
  - [x] Dry-run staging audit confirms zero credentials, datasets, or caches tracked

### Milestone W1-02A: NOAA AIS Dataset Selection & Schema Investigation
- **Goal:** Investigate official NOAA 2025 AIS distribution, empirically compare candidate study regions (Los Angeles / Long Beach vs Delaware Bay), profile source schema and sentinels, and select primary research sector.
- **Estimated Hours:** 5 Hours
- **Status:** **Completed**
- **Dependencies:** W1-01
- **Deliverables:**
  - Acquired authentic 2025 NOAA extract (`ais-2025-01-01.csv.zst`, 192.82 MB, preserved in `data/raw/`)
  - Comparative profiling across LA/LB (143k pings) and Delaware Bay (42k pings)
  - Formal selection of Los Angeles / Long Beach (San Pedro Bay) as primary research sector
  - Detailed schema evolution findings (2025 snake_case, coordinate order, sentinel nullification)
  - Anchorage and berth reference data feasibility framework
  - Updated `datasets.md`, `srs.md`, `milestones.md`, and `development-log.md`
- **Acceptance Checks:**
  - [x] Official NOAA 2025 bulk source identified and verified
  - [x] Download size within limits (<500 MB); raw bytes preserved in ignored directory
  - [x] Real schema documented without speculation
  - [x] Selection of LA/LB supported by empirical data density and anchorage geometry

### Milestone W1-02B: Production AIS Ingestion, Sentinel Handling & Parquet Storage
- **Goal:** Build the production AIS parser, sentinel/null coercion engine, coordinate/speed validator, and columnar Parquet storage writer.
- **Estimated Hours:** 10 Hours
- **Status:** **Completed**
- **Dependencies:** W1-02A
- **Deliverables:**
  - `src/aegismar/common/constants.py` & `types.py` (canonical types, sentinels, domain bounds, and quality flags)
  - `src/aegismar/spatial/haversine.py` (spherical geodesic metric functions)
  - `src/aegismar/ingestion/schema.py` (dual 2025/legacy schema adapter and Arrow canonical schema)
  - `src/aegismar/ingestion/cleaner.py` (record validation, sentinel nullification, duplicate consolidation, conflict detection, implied speed calculation)
  - `src/aegismar/ingestion/storage.py` (Arrow table conversion, zstd Parquet writer, manifest manager, metadata inspector)
  - `src/aegismar/ingestion/pipeline.py` (in-memory batch CSV-to-Parquet pipeline runner with SHA-256 computation and overwrite protection)
  - `src/aegismar/cli.py` & `__main__.py` (CLI entrypoints with `ingest` subcommand)
  - Unit test suite (`tests/unit/test_ingestion.py`, `tests/unit/test_cli.py`, 25 total tests, 91% coverage)
  - Production dataset ingestion: 143,156 input records parsed -> 143,124 output rows in `data/processed/lalb_20250101/cleaned_ais.parquet` (4.15 MB) + `manifest.json` in 7.19 s
- **Acceptance Checks:**
  - [x] Sentinels (`SOG 102.3`, `HDG 511`, `COG 360.0`, `Status 15`, and 2025 nulls) coerced deterministically
  - [x] Teleportation pings ($v_{\text{implied}} > 50\text{ kt}$) cleanly flagged (`IMPLIED_SPEED_VIOLATION`, 18 occurrences)
  - [x] Parquet output preserves all valid records without data loss with roundtrip schema fidelity
  - [x] Leading zero MMSIs strictly preserved as 9-character strings
  - [x] Duplicate observations consolidated and same-timestamp conflicts flagged
  - [x] All 25 unit tests pass; test coverage $\ge 90\%$; ruff and mypy exit cleanly with 0 errors

### Milestone W2-01: Ingestion Corrections, BallTree Reference ST-DBSCAN & Brute-Force Oracle
- **Goal:** Complete bounded W1-02B ingestion corrections and implement the verified `scikit-learn` Haversine `BallTree` reference ST-DBSCAN engine, injectable neighborhood provider architecture, independent brute-force oracle, and exploratory LA/LB baseline.
- **Estimated Hours:** 15 Hours
- **Status:** **Completed**
- **Dependencies:** W1-02B
- **Deliverables:**
  - Ingestion corrections: strict integer-format `sanitize_mmsi`, full-record deduplication & `TIMESTAMP_METADATA_CONFLICT` preservation, zero fictitious movement on same-timestamp conflicts, ambiguous/duplicate header rejection in `schema.py`, accurate in-memory batch documentation.
  - `src/aegismar/clustering/config.py` (`STDBSCANConfig`, `QualityFilterPolicy` with strict validation & radian conversion).
  - `src/aegismar/clustering/types.py` (`ClusteringInputDataset`, `NeighborhoodGraph` CSR, `NeighborhoodProvider` protocol, `STDBSCANResult`, Parquet loader with canonical total ordering).
  - `src/aegismar/clustering/balltree_neighbors.py` (`BallTreeNeighborhoodProvider` with `metric="haversine"`, `[lat_rad, lon_rad]` radians, chunked batch queries, exact integer-microsecond temporal filter, exact Haversine pruning).
  - `src/aegismar/clustering/st_dbscan.py` (provider-agnostic deterministic core-first ST-DBSCAN `stdbscan-core-first-v1.0` with nearest-core border tie-breaking).
  - `src/aegismar/clustering/export.py` (Parquet, summary JSON, compact GeoJSON preview, and offline SVG static map exporter) + CLI `aegismar cluster`.
  - `src/aegismar/spatial/oracle.py` (isolated $O(N^2)$ `BruteForceNeighborhoodOracle` with $N \le 5{,}000$ safety cap and `verify_provider_against_oracle`).
  - Test suites (`tests/unit/test_st_dbscan.py`, `tests/unit/test_oracle.py`, updated `test_ingestion.py` & `test_cli.py`): 52 passing tests, 95% total coverage ($\ge 95\%$ across clustering & oracle modules).
  - Exploratory LA/LB baseline (`experiments/outputs/w2_01_lalb_balltree/`): 143,116 analyzed rows (8 `TIMESTAMP_POSITION_CONFLICT` excluded), 241 clusters, 136,276 core, 934 border, 5,906 noise; 13.68 s uninstrumented wall time (38.01 s / 225.83 MB peak heap under `tracemalloc`); 100% oracle match on 1,000-row real subset; 100% deterministic across repeated runs.
  - Public portfolio visualization (`W2-CLOSE`): Genuine screenshot of the recorded LA/LB exploratory BallTree ST-DBSCAN preview saved at `docs/assets/w2-balltree-clustering.png` and embedded in `README.md` with explicit exploratory/non-anchorage caveats.
- **Acceptance Checks:**
  - [x] All 5 W1-02B ingestion corrections implemented with regression tests
  - [x] `BallTree` neighborhoods, core/border/noise roles, and cluster labels match brute-force oracle 100% across all synthetic, dateline, high-latitude, randomized, and real 1,000-row LA/LB fixtures
  - [x] Cluster accounting verified: `core + border + noise == analyzed`
  - [x] Full LA/LB baseline deterministic across repeated runs with artifacts exported to gitignored directory
  - [x] `uv sync --locked`, `pytest` (52 passed, 95% coverage), `ruff check`, `ruff format --check`, and `mypy src tests` exit cleanly with 0 errors
  - [x] Week 2 closure (`W2-CLOSE`) verified: public visualization published, research baseline recorded prior to Week 3 H3 optimization

### Milestone DOC-01: Evidence-Backed Research & Engineering Documentation
- **Goal:** Establish a professional, evidence-backed research and engineering knowledge base for collaborative AI research, linking all factual claims to concrete code, test, and artifact evidence.
- **Estimated Hours:** 10 Hours
- **Status:** **Completed**
- **Dependencies:** W2-01
- **Deliverables:**
  - `docs/START-HERE.md`: Central executive and collaborator onboarding guide (14 sections).
  - `docs/02-architecture/decisions/`: ADR register and 10 formal Architecture Decision Records (`ADR-001` through `ADR-010`).
  - `docs/03-research/evidence-register.md`: Comprehensive claims verification matrix reconciling 14 claims with hashes, commits, and parameters.
  - `docs/03-research/vessel-behavior-ml.md` (v1.1): Critical scientific corrections (AIS gaps, crabbing angles, non-probabilistic IF scores, synthetic documentation examples).
  - `docs/01-project/collaboration-plan.md` & `docs/05-guides/ml-research-onboarding.md`: Reconciled governance (One team, two complementary lead areas, flexible pace) and experimental guidelines.
  - `README.md`: Prominent tip linking to `START-HERE.md` and expanded documentation index.
- **Acceptance Checks:**
  - [x] Zero code modifications to working clustering, ingestion, or spatial logic (`src/`, `tests/`)
  - [x] All relative markdown links and paths verified across all repository documents
  - [x] 10 formal ADRs documented with context, alternatives, rationale, and evidence links
  - [x] Evidence register reconciles 14 claims with explicit categories and verification statuses
  - [x] ML proposal updated with domain corrections and synthetic documentation labeling
  - [x] All 5 automated quality gates pass: `uv sync --locked`, `pytest`, `ruff check`, `ruff format --check`, and strict `mypy`

### Milestone DOC-01A: Research Documentation Accuracy & Collaborator Readiness
- **Goal:** Conduct a rigorous documentation audit, reconcile claim accounting in the Evidence Register (exactly 15 claims), align Parquet compression statements with `zstd` implementation, remove unverified CI claims, qualify domain statements, and verify practical onboarding.
- **Estimated Hours:** 4 Hours
- **Status:** **Completed**
- **Dependencies:** DOC-01
- **Deliverables:**
  - `docs/03-research/evidence-register.md`: Audited all 15 claims and added explicit Claim Accounting & Evidentiary Category Totals matrix (10 automated, 2 observed, 1 assistant reported, 2 hypothesized); qualified `CLM-CLU-02` (runtime determinism) and `CLM-CLU-05` (uninstrumented dev log vs instrumented summary JSON); aligned Parquet reference to `zstd`.
  - `docs/START-HERE.md`: Corrected Parquet compression to `zstd`, qualified CI/CD claims to local pytest suite, qualified domain claims (reception gaps, potential hazards, alert fatigue literature), toned down microservice serialization phrasing, distinguished uninstrumented vs `tracemalloc` metrics, and embedded the complete 11-step collaborator onboarding checklist.
  - `README.md`: Qualified explainability motivation and dark-vessel scope exclusions.
  - `docs/03-research/vessel-behavior-ml.md`: Qualified black-box opacity motivation and heuristic kinematic baseline bounds.
  - `docs/01-project/collaboration-plan.md`: Reconciled quality enforcement to pre-commit quality gates.
  - `docs/02-architecture/decisions/`: ADR-001 (toned down serialization phrasing) and ADR-002 (qualified cross-machine floating point reproducibility).
  - `CHANGELOG.md` & `docs/04-development/development-log.md`: Reconciled historical Snappy references to `zstd`.
- **Acceptance Checks:**
  - [x] Evidence Register claim count reconciled to exact 15 claims with verified category breakdown
  - [x] All Parquet compression references aligned to `zstd` matching codebase implementation
  - [x] CI/CD claims qualified to local pre-commit quality gates
  - [x] Overbroad domain and architectural claims qualified with evidence-based nuance
  - [x] Practical 11-step collaborator onboarding checklist verified
  - [x] Zero code modifications under `src/` or `tests/`
  - [x] All 5 automated quality gates pass cleanly

### Milestone W3-01: H3 Candidate Optimization & Completeness Verification
- **Goal:** Install Uber H3 (4.x), implement `H3NeighborhoodProvider` plugging into the shared `run_st_dbscan` engine, and verify 100% eligible-neighbor completeness against the brute-force oracle and BallTree reference across cell boundaries, pentagons, dateline, and high latitudes.
- **Estimated Hours:** 15 Hours
- **Status:** **Completed**
- **Dependencies:** W2-01
- **Deliverables:**
  - `src/aegismar/clustering/h3_neighbors.py`: `H3NeighborhoodProvider` implementing `NeighborhoodProvider` protocol with conservative mathematical $k$-ring coverage (`compute_safe_k_ring`), discrete cell grouping, active candidate cell precomputation (`grid_disk`), `np.searchsorted` temporal candidate slicing, exact spherical Haversine distance verification, and defense-in-depth pentagon fallback.
  - `src/aegismar/clustering/config.py`: Extended `STDBSCANConfig` with `provider`, `h3_resolution` (7, 8, 9; default 8), `h3_k_ring`, and `h3_enable_fallback` with strict validation.
  - `src/aegismar/clustering/types.py`: Added `provider_metrics` to `STDBSCANResult` and `summary_dict()`.
  - `src/aegismar/clustering/st_dbscan.py`: Added `run_h3_st_dbscan` convenience runner and metric collection.
  - `src/aegismar/cli.py`: Extended `cluster` CLI command with `--provider`, `--h3-resolution`, and `--h3-k-ring` options while preserving 100% backward compatibility.
  - Dependency Management: Added `h3>=4.0.0` via `uv` (`h3==4.5.1` locked in `uv.lock`).
  - Unit Test Suite: Authored `tests/unit/test_h3_neighbors.py` covering all 20 required fixture categories (boundaries, thresholds, pentagons, dateline, high latitudes, empty inputs, config errors, filter policies, fallback logging).
  - Empirical Real-Data Parity: Clustered 143,116 real San Pedro Bay observations (`data/processed/lalb_20250101/cleaned_ais.parquet`), achieving 100.00% label and role identity with the BallTree reference (241 clusters, 136,276 core, 934 border, 5,906 noise).
- **Acceptance Checks:**
  - [x] Zero missing neighbors against brute-force oracle ($\text{Recall} = 1.0$) across all synthetic, boundary, and extreme fixtures
  - [x] 100% role and cluster label identity with BallTree reference on synthetic datasets and 143,116 real LA/LB observations
  - [x] H3 resolutions 7, 8, and 9 verified with conservative safe $k$-ring candidate lower bounds
  - [x] Inclusive temporal candidate windowing verified with `np.searchsorted`
  - [x] Defense-in-depth pentagon fallback mechanism verified and instrumented with diagnostic logging
  - [x] CLI `--provider h3` verified with backward compatibility for default BallTree behavior
  - [x] Full quality gates pass: 77 tests pass, 93% total coverage (89% in `h3_neighbors.py`), ruff clean, mypy clean

### Milestone W3-01A: H3 Completeness Audit, Correctness Hardening & Pull Request Preparation
- **Goal:** Audit H3 spherical clearance geometry, eliminate unsupported global analytical claims in favor of Option B (empirical candidate lower bounds with observable, fail-closed fallback), reject unsafe user $k$-ring configurations, harden discrete expansion and pentagon fallback semantics, author 7 new adversarial test fixtures, verify bit-for-bit graph parity on the authentic NOAA San Pedro Bay dataset, and prepare feature branch pull request.
- **Estimated Hours:** 6 Hours
- **Status:** **Completed**
- **Dependencies:** W3-01
- **Deliverables:**
  - Audited clearance geometry: clarified Snyder projection distortion, edge length variance ($\sim 1.4\times$), pentagon face distortion, and formulated Option B support policy in `src/aegismar/clustering/h3_neighbors.py` and `ADR-009`.
  - Rejection of undersized $k$-rings: `H3NeighborhoodProvider` and `STDBSCANConfig` raise `ValueError` when user-configured `k_ring < safe_k`.
  - Fail-closed discrete expansion: `h3.grid_disk` failures mark cells for BallTree fallback with recorded `fallback_reasons` when fallback is enabled; raise `RuntimeError` immediately when fallback is disabled. Silent self-cell downgrades eliminated.
  - Hardened near-pentagon fallback: precomputes whether any cell in `grid_disk(c, k)` is a pentagon (`near_pentagon`); routes near-pentagon cells to BallTree fallback when `fallback_on_pentagons` is enabled, or fails closed with `RuntimeError` if fallback is disabled.
  - Sub-timing instrumentation: separated `cell_mapping_time_seconds`, `candidate_precomputation_time_seconds`, `candidate_retrieval_time_seconds`, `temporal_filtering_time_seconds`, `distance_filtering_time_seconds`, and `fallback_reasons`.
  - 7 new adversarial unit test fixtures in `tests/unit/test_h3_neighbors.py` (fixtures 21–27): undersized $k$-ring rejection, forced `grid_disk` failure fallback, forced failure with disabled fallback, near-pentagon hexagon fallback, sub-meter vertex boundary pairs, multi-region oracle parity (Equator, English Channel, Arctic), and clearance boundary transitions.
  - Verified 100% bit-for-bit CSR graph parity (`indptr` and `indices`) across all 143,116 analyzed observations (13,188,256 edges) of `data/processed/lalb_20250101/cleaned_ais.parquet` against BallTree reference, observing 1.34x graph query speedup and 0 fallbacks.
  - Quality gates: 86 passing tests in 5.71 s, 93% total repository coverage, ruff clean, mypy clean (27 source files).
- **Acceptance Checks:**
  - [x] Clearance mathematics and planar regular hexagon apothem claims audited; Option B formalized
  - [x] Undersized user $k$-ring overrides strictly rejected with `ValueError`
  - [x] Fail-closed `grid_disk` exception handling verified; silent self-cell downgrades eliminated
  - [x] Near-pentagon fallback logic verified on regular hexagons adjacent to pentagons
  - [x] Performance instrumentation audited and sub-timings separated
  - [x] 7 adversarial test fixtures pass (fixtures 21–27; 34 tests in module, 86 in repository)
  - [x] 100% bit-for-bit CSR graph parity verified on 143,116 authentic NOAA AIS observations (13,188,256 edges)
  - [x] All quality gates (pytest, ruff, mypy) pass cleanly in local workspace

### Milestone W3-01B: H3 Correctness Contract Finalization
- **Goal:** Finalize the empirical correctness contract for the H3 provider, replace unsupported ring extrapolations and approximations with fail-closed rejection or fallback, require explicit opt-in for experimental modes, provide an explicit dataset-scoped parity verification command, and update research documentation.
- **Estimated Hours:** 4 Hours
- **Status:** **Completed**
- **Dependencies:** W3-01A
- **Deliverables:**
  - Audited correctness contract: qualified module docstrings, functions, and documentation to reflect empirical calibration on resolutions 7, 8, 9 rather than global mathematical theorems.
  - Fail-closed handling for unsupported configurations: `compute_safe_k_ring` and `H3NeighborhoodProvider` strictly reject uncalibrated resolutions or radii exceeding empirical tables with `ValueError` (when fallback disabled) or route to BallTree fallback (when enabled).
  - Explicit experimental opt-in: `allow_uncalibrated=True` / `h3_allow_uncalibrated` permits approximate estimation, logging clear warnings and tagging metadata as `experimental_uncalibrated`.
  - Precise fallback categorization: documented and tested the 3 actual runtime triggers (API failures, pentagons/near-pentagons, unsupported configurations), explicitly removing claims of automated omitted-candidate detection.
  - Dataset-scoped parity verification: implemented `verify_dataset_h3_balltree_parity` and added `aegismar verify-parity` CLI subcommand with dataset SHA-256 verification and detailed parity reporting.
  - Targeted unit test suite (`tests/unit/test_h3_neighbors.py`, `tests/unit/test_cli.py`): added fixtures 28–32 covering unsupported resolutions, radii limits, experimental opt-in, contract metadata, and CLI parity verification (total 92 tests in repository, 100% pass).
  - Rerun full-dataset verification on canonical San Pedro Bay dataset (`cleaned_ais.parquet`, SHA-256: `4a7ca719dc2a3d9959cc4166edff773ca09156d8d914e54d0ab5f851ece5e88b`): confirmed 100% bit-for-bit parity across all 143,116 analyzed observations (13,188,256 edges, 0 fallbacks).
- **Acceptance Checks:**
  - [x] Uncalibrated resolutions and excessive radii strictly rejected or routed to BallTree fallback
  - [x] Experimental opt-in (`allow_uncalibrated=True`) correctly tracked and logged
  - [x] Fallback triggers documented and separated from omission detection
  - [x] CLI `verify-parity` command operational and validated on historical dataset
  - [x] All 92 automated tests pass; repository code coverage reaches 94%
  - [x] All documentation updated to eliminate unproven global theorems

### Milestone W3-02A: Dataset Provenance & Deterministic Fingerprinting
- **Goal:** Make dataset identity verifiable before benchmarking by separating the file-byte SHA-256 from an order-sensitive, versioned, writer-independent logical content fingerprint. `manifest.json` is the authoritative provenance record; no new Parquet footer metadata is added ([ADR-011](../02-architecture/decisions/ADR-011-dataset-provenance-and-content-fingerprinting.md)).
- **Estimated Hours:** Not separately estimated (inserted gate ahead of W3-02)
- **Status:** **Completed** (PR #8, merged 2026-11-25 as `7d2d114`)
- **Dependencies:** W3-01B
- **Deliverables:**
  - `src/aegismar/ingestion/provenance.py` (logical fingerprint `aegismar-logical-v1`, canonical-order verification), with related changes to `schema.py` (`CANONICAL_ROW_ORDER`, `SCHEMA_CONTRACT_VERSION`), `pipeline.py`, `common/types.py` and `cli.py`
  - Read-only `aegismar fingerprint` CLI subcommand
  - Tests: `tests/unit/test_provenance.py`, `tests/unit/test_ingestion.py` (`test_21`–`test_24`), `tests/unit/test_cli.py` (`test_cli_fingerprint_*`)
  - Follow-up (PR #11): canonical v1.1 regenerated into `data/processed/lalb_20250101_v1_1/`, reproduced byte-for-byte on two workstations, and reconciled in [evidence-register.md §2.1](../03-research/evidence-register.md)
- **Acceptance Checks:**
  - [x] File SHA-256 and logical fingerprint recorded separately in `manifest.json`
  - [x] Canonical row order `(mmsi, timestamp_utc, source_row)` verified
  - [x] Historical v1.0 file left untouched; v1.1 written to a separate directory

### Milestone W3-02: Comparative H1 Benchmarking (BallTree vs. H3)
- **Goal:** Formally benchmark runtime (build, query, pruning, clustering), peak memory, neighbor recall/precision, and Adjusted Rand Index between `BallTreeNeighborhoodProvider` and `H3NeighborhoodProvider` across dataset scales (10k, 50k, 100k, full LA/LB).
- **Estimated Hours:** 10 Hours
- **Status:** **Completed** (harness and protocol: PR #10; full run executed 2026-11-28 at `379ec16`)
- **Dependencies:** W3-01B, W3-02A
- **Deliverables:**
  - Harness [`src/aegismar/clustering/benchmark.py`](../../src/aegismar/clustering/benchmark.py) and runner [`experiments/clustering/w3_02_benchmark.py`](../../experiments/clustering/w3_02_benchmark.py), with a `detailed_timing` toggle that makes official trials free of instrumentation
  - Locked [W3-02 Benchmark Protocol](../03-research/w3-02-benchmark-protocol.md)
  - Executed [W3-02 Benchmark Results](../03-research/w3-02-benchmark-results.md) on canonical v1.1 (`bdde2581...`), recorded as `CLM-CLU-07` in the evidence register
- **Acceptance Checks:**
  - [x] Exact parity at 10k / 50k / 100k / full for H3 r7, r8 and r9 vs. BallTree, and a 2,000-row brute-force oracle check (recall = precision = ARI = 1.0, 0 fallbacks)
  - [x] 1 warm-up + 10 counterbalanced paired trials per block and scale with `detailed_timing=False`; all trial-integrity checks passed
  - [x] Descriptive 95% CIs and paired speedups reported; zero fabricated numbers
  - **Headline (single host, descriptive):** H3 r8 is 0.773× at 10k, 0.908× at 50k and 1.004× at 100k (parity), and 1.150× faster at full scale by total time. r7 and r9 are slower than BallTree at all tested scales.

### Milestone W4-01: Stay-Point Extraction & Berth Polygon Exclusion
- **Goal:** Detect vessel dwell periods and exclude terminal berths using spatial polygon clipping.
- **Estimated Hours:** 15 Hours
- **Status:** **Completed** (2026-12-03; design and decisions in [ADR-012](../02-architecture/decisions/ADR-012-staypoint-extraction-and-berth-anchorage-geometry.md))
- **Dependencies:** W3-02
- **Delivered:**
  - [`src/aegismar/staypoint/`](../../src/aegismar/staypoint/): `geometry.py` (pure NumPy point-in-polygon and spherical distances), `berth.py` (layered 2025-01-01 anchorage classifier and berth exclusion), `extractor.py` (per-vessel stay-point extraction)
  - [`data/reference/`](../../data/reference/): allowlisted anchorage and berth-infrastructure GeoJSONs plus provenance `README.md`, built by [`scripts/build_w4_reference_geometry.py`](../../scripts/build_w4_reference_geometry.py)
  - [`experiments/staypoint/w4_01_geometry_clearance.py`](../../experiments/staypoint/w4_01_geometry_clearance.py): pure-geometry clearance check (`CLM-STY-02`)
  - Unit and repository-guard tests (`CLM-STY-01`)
- **Acceptance Checks:** "Berthed vessels are 100% excluded" is split into two separate claims (ADR-012, Verification):
  - [x] **(a) Deterministic geometric exclusion:** every stay-point within `berth_buffer_m` of the supplied berth geometry is `BERTHED` and excluded from anchorage candidates (`CLM-STY-01`)
  - [ ] **(b) Real-world berth completeness:** bounded by source coverage (2014 POLA lines, current-vintage ENC, Long Beach gaps); audited post-hoc, never tuned, and not claimed by (a). Empirical v1.1 stay-point results will be registered from a clean committed SHA (W4-02).

### Milestone W4-02: Anchorage Dwell Metrics & Utilization Analytics
- **Goal:** Aggregate stay-points into geographic anchorage basins and compute unique-vessel dwell statistics.
- **Estimated Hours:** 10 Hours
- **Status:** **Completed** (2026-12-04; per [ADR-012](../02-architecture/decisions/ADR-012-staypoint-extraction-and-berth-anchorage-geometry.md))
- **Dependencies:** W4-01
- **Delivered:**
  - [`src/aegismar/staypoint/analytics.py`](../../src/aegismar/staypoint/analytics.py): designated-anchorage utilization metrics and candidate informal waiting-zone clustering over W4-01 stay-points (W4-01 classifications are never changed)
  - `aegismar anchorages` subcommand in [`src/aegismar/cli.py`](../../src/aegismar/cli.py): writes `anchorage_metrics.json`, `designated_anchorages.geojson`, `candidate_informal_zones.geojson` and `stay_points.geojson` with input, reference and config provenance; refuses to replace existing outputs without `--overwrite`
  - [`tests/unit/test_staypoint_analytics.py`](../../tests/unit/test_staypoint_analytics.py): synthetic unit and CLI end-to-end tests
- **Method:**
  - `ANCHORED_DESIGNATED` stays are counted only in their `primary_anchorage_zone`. `deep_draft_subzone` and `special_anchorage_overlay` are separate flag rollups and are never added to zone totals; `BERTHED` stays are excluded and summarized separately.
  - Per zone: stay count, `count(distinct mmsi)`, per-stay and per-vessel dwell hours (mean, median, min, max, p90, total; per-vessel sums one MMSI's stays), MMSI-level vessel-type mix, and day-truncated / near-boundary stay counts (kept, so their dwell is a lower bound).
  - `CANDIDATE_INFORMAL_WAITING_ZONE`: haversine DBSCAN over `STATIONARY_UNDESIGNATED` centroids (`informal_eps_m = 500`, `informal_min_stays = 3`), kept only with `informal_min_unique_vessels = 2` or more distinct MMSIs. Stays outside a qualifying cluster stay `STATIONARY_UNDESIGNATED`. Parameters are initial hypotheses and are never tuned on AIS output (ADR-012 Decision 1.4).
  - **Caveat:** candidate zones are unconfirmed hypotheses. They can be recreational marinas, moorings or berths missing from the berth layer (the berth-coverage gaps behind claim (b) of W4-01), and need independent verification.
- **Acceptance Checks:**
  - [x] Anchorage dwell hours and vessel counts are aggregated by `MMSI` (unique-vessel deduplication, per-vessel dwell and no sub-zone/overlay double counting are covered by synthetic tests)
  - [ ] Empirical v1.1 anchorage results registered in the evidence register from a clean committed SHA (pending; together with the W4-01 claim (b) berth-completeness audit)

### Milestone W5-01: DuckDB In-Process Analytics & Contract Integration
- **Goal:** Integrate in-process DuckDB analytical query layer over Parquet partitions, generate precomputed GeoJSON layers, and establish contract ingestion validation for the provisional `vessel_anomaly_v1` GeoJSON schema.
- **Estimated Hours:** 15 Hours
- **Status:** **Completed** (2026-12-05; PR #21, merged as `9a4d191`)
- **Dependencies:** W3-02, W4-02
- **Delivered:**
  - [`src/aegismar/storage/duckdb_engine.py`](../../src/aegismar/storage/duckdb_engine.py) (`AegisMarDuckDB`): in-memory or file-backed DuckDB connection manager (session time zone `UTC`, no runtime extension install or load); `ais_observations` view over canonical Parquet (`read_parquet`, schema-checked, no bulk copy); validated `stay_points`, `designated_anchorages` and `candidate_informal_zones` tables from the W4-02 GeoJSONs; cluster assignments with a precomputed noise-free `clusters` table; analytical summary queries; read-only GeoJSON FeatureCollection builders for clusters, anchorages and anomalies (file export refuses to overwrite by default)
  - Consumer-side `vessel_anomaly_v1` validator and optional loader: empty fixed-schema `vessel_anomalies` table when no export exists; fail-closed `ValueError` on invalid payloads; `observation_source_rows` unnested and joined to `ais_observations` on `(mmsi, source_row)`; stay-points linked on `(mmsi, timestamp_utc BETWEEN start_ts_utc AND end_ts_utc)`. Track B code is not imported (ADR-010)
  - [`tests/unit/test_duckdb_engine.py`](../../tests/unit/test_duckdb_engine.py): lifecycle, schema, join, additivity, contract-validation, GeoJSON and latency tests
- **Acceptance Checks:**
  - [x] Analytical queries execute in $< 50\text{ ms}$ over 100k precomputed records (local run over 120k synthetic rows: median `~10–12 ms` for the AIS summary, vessel activity and cluster summary queries)
  - [x] Storage layer ingests spatial layers and validates `vessel_anomaly_v1` contract payloads (consumer-side checks against the provisional contract on `feat/ml-05-anomaly-export`)
  - [ ] `vessel_anomaly_v1` fields signed off by both track leads (ADR-010; pending Track B review)

### Milestone W6-01: Read-Only FastAPI Service Implementation
- **Goal:** Implement stateless, read-only HTTP API serving precomputed analytical layers from DuckDB.
- **Estimated Hours:** 10 Hours
- **Status:** **Completed** (2026-12-05; PR #22, merged as `c32d5e9`)
- **Dependencies:** W5-01
- **Delivered:**
  - [`src/aegismar/api/main.py`](../../src/aegismar/api/main.py): `create_app` factory over `AegisMarDuckDB` (injected store, or one built at startup from factory settings or `AEGISMAR_API_*` environment variables: a DuckDB file opened `read_only`, or W4-02 / cluster / anomaly artifacts loaded into memory; sources are never written). GET-only endpoints `/health`, `/api/v1/clusters`, `/api/v1/anchorages` and `/api/v1/anomalies` returning GeoJSON FeatureCollections; anchorage totals add `primary_zone_totals` zones only (`flag_only_not_additive` zones are never summed)
  - `aegismar serve` in [`src/aegismar/cli.py`](../../src/aegismar/cli.py) (default `127.0.0.1:8000`)
  - [`tests/unit/test_api.py`](../../tests/unit/test_api.py): `TestClient` tests for health, GeoJSON payloads, filters, `405` on write methods, `422` on invalid query parameters, `503` on missing or invalid layers, lifecycle and source immutability
  - Dependencies: `fastapi` and `uvicorn` (runtime); `httpx` (`dev`, required by `TestClient`)
- **Acceptance Checks:**
  - [x] API returns valid GeoJSON FeatureCollections; zero state mutation endpoints exist (write methods return `405`)
  - [x] Optional anomaly layer: an absent export serves a valid empty `vessel_anomaly_v1` collection; an export that fails validation returns `503`
  - [ ] `vessel_anomaly_v1` fields signed off by both track leads (ADR-010; pending Track B review)

### Milestone W7-01: Interactive Geospatial Web Map Dashboard
- **Goal:** Build the browser-based map interface for geospatial layer inspection and anomaly triage.
- **Estimated Hours:** 15 Hours
- **Status:** **Completed** (2026-12-05; merged in PR #26 `14c56c1` and polish PR #27 `91db33d` on 2026-12-06; `main` CI run 47619277466 passed)
- **Dependencies:** W6-01
- **Delivered:**
  - [`src/aegismar/ui/`](../../src/aegismar/ui/): zero-build-step dashboard (`index.html`, `app.js`, `styles.css`; vanilla JS, no npm or bundler) with Leaflet 1.9.4 vendored under `ui/vendor/leaflet/` (BSD-2-Clause `LICENSE` included; npm tarball SHA-512 checked against the registry, file SHA-256 pinned in tests), so it works without a CDN. The OpenStreetMap basemap is optional and is the only remote request
  - Reads `/health`, `/api/v1/clusters`, `/api/v1/anchorages` and `/api/v1/anomalies` with GET only; layer toggles for clusters, designated anchorages, candidate informal waiting zones, anomalies; basemap selector (OpenStreetMap or none, with automatic fallback to none after repeated tile errors) and a "zoom to data" control; cluster footprint (hull/centroid), minimum anomaly score and anomaly `motion_state` filters; anchorage totals that add `primary_zone_totals` zones only
  - Feature inspection side panel with all properties, per-feature caveats and a factor-contribution breakdown for anomaly incidents (primary factor highlighted). Properties are rendered as text, never as HTML
  - Caveats for `flag_only_not_additive` zones (dashed outline, never summed), unconfirmed `CANDIDATE_INFORMAL_WAITING_ZONE` candidates, and the agreed `vessel_anomaly_v1` contract (ECDF scores, not probabilities; mostly stationary incidents; development-day demo data; an explicit "no export loaded" notice); unavailable layers show the API's `503` reason
  - [`src/aegismar/api/main.py`](../../src/aegismar/api/main.py): `create_app(ui=True)` serves `GET /` (index with a same-origin Content-Security-Policy) and read-only static assets under `/ui`; `/health` and `/api/v1/*` are unchanged. `aegismar serve --no-ui` serves the API only
  - [`tests/unit/test_ui.py`](../../tests/unit/test_ui.py): asset serving, security headers, no external scripts, pinned Leaflet, `405` on write methods, no path traversal, identical API payloads with and without the UI, CLI wiring, basemap referrer and fallback, contract copy, `motion_state` values, and (local only) real-artifact coordinates
- **Acceptance Checks:**
  - [x] Layer toggles, feature inspection and factor decompositions for anomaly incidents (checked in a headless browser against a live `aegismar serve` on synthetic data)
  - [ ] Map renders 100k+ points smoothly: not yet measured. The dashboard draws one hull or centroid per cluster (not raw points) with Leaflet's canvas renderer. W7-02 rendered the full-scale v1.1 outputs (241 clusters from 143,124 rows) in headless Chrome; smoothness on a real browser and GPU is still not measured
  - [x] Empty anomaly layer: without `--anomalies` the API serves a valid empty collection and the dashboard shows the "no export loaded" notice
  - [x] Browser retest of basemap off, the dark/light toggle and the outer maritime background (user-reported, 2026-12-06)
  - [x] Anomaly layer on the real 2025-01-01 export: received from Track B on 2026-12-07 (702 incidents, GeoJSON SHA-256 `56c8c63f…6743`, 0 consumer and producer violations) and served over the API ([W8-01 results §5](w8-01-benchmark-results.md#5-vessel_anomaly_v1-export-track-b-2025-01-01)); the dashboard was not re-checked in a browser
  - Deferred: a vessel-track layer (no track endpoint exists in the W6-01 API)
  - Carried into W7-02: the local W2-01 cluster artifact predates v1.1 (2025-01-01) and records no input hash; W7-02 regenerates it from v1.1

### Milestone W7-02: End-to-End Pipeline Integration & Verification
- **Goal:** Verify seamless data flow from raw AIS CSV through Parquet, clustering, stay-points, DuckDB, FastAPI, and UI dashboard.
- **Estimated Hours:** 10 Hours
- **Status:** **Completed** (2026-12-07; merged in PR #29 `cf445b9`; `main` CI run 47855650558 passed)
- **Dependencies:** W7-01
- **Planned Deliverables:**
  - End-to-end integration test suite (`tests/integration/test_pipeline.py`)
  - Verification checklist and offline static map artifact validation
- **Delivered:**
  - `tests/integration/test_pipeline.py`: a deterministic synthetic day run through `ingest` → `cluster` (BallTree and H3) → `anchorages` → API and dashboard. Covers `--anomalies` omitted (empty layer) and a contract-valid `vessel_anomaly_v1` fixture, plus offline static-map checks
  - `aegismar cluster` records the input SHA-256, logical fingerprint, row count and `max_rows` in `clustering_summary.json`
  - [`w7-02-e2e-verification.md`](w7-02-e2e-verification.md): full-scale (143,124-row) evidence and checklist. Raw CSV re-ingest is byte-identical to v1.1. The W2-01 clusters were regenerated from v1.1 (241 clusters; equal to the earlier artifact). H3 r8 parity PASS. The W4-02 outputs reproduce byte for byte. API and headless-dashboard timings are recorded
- **Acceptance Checks:**
  - [x] Pipeline executes end-to-end deterministically (integration test; full-scale re-ingest and anchorage outputs byte-identical)
  - [x] UI renders correctly from local API (headless Chrome over the full-scale artifacts, basemap blocked)
  - [x] Anomaly layer on the real 2025-01-01 `vessel_anomaly_v1` export: received 2026-12-07 (SHA-256 `56c8c63f…6743`, 702 incidents / 208 vessels, 0 violations) and served by `aegismar serve --anomalies` over the v1.1 artifacts ([W8-01 results §5](w8-01-benchmark-results.md#5-vessel_anomaly_v1-export-track-b-2025-01-01))

### Milestone W8-01: Automated Benchmark Execution (10k, 50k, 100k)
- **Goal:** Execute automated multi-trial performance benchmarks evaluating Hypothesis H1 across standardized dataset scales.
- **Estimated Hours:** 15 Hours
- **Status:** **Completed** (2026-12-09; harness merged in PR #31 `e324f74`; evidence-grade run from that clean commit on AC power, operator-reported)
- **Dependencies:** W7-02
- **Planned Deliverables:**
  - Multi-trial automated benchmark harness emitting structured JSON records
  - Empirical tables and charts comparing BallTree vs. H3 runtime, memory, and indexing overhead
- **Delivered:**
  - `src/aegismar/benchmarking/w8_01.py` and `experiments/benchmarks/w8_01_benchmark.py`: one run times the v1.1 pipeline stages (`ingest`, `fingerprint`, `cluster`, `anchorages`, store build; 1 warm-up + 10 trials, output hashes checked every run, `tracemalloc` pass), the read-only API (50 requests per route, median/p95/min/max) and H1 through the unchanged locked W3-02 harness with an exact paired sign-flip p-value (confirmatory family: r8 total time at every scale, Holm-adjusted)
  - `tests/integration/test_w8_01_benchmark.py`: statistics, configuration guards, a synthetic end-to-end run and the runner
  - [`w8-01-benchmark-results.md`](w8-01-benchmark-results.md): the primary run (2026-12-09, `main` `e324f74`, `git_dirty: false`, Intel host, AC power as reported by the operator; 2,167.57 s; all 8 integrity checks passed). H3 r8 vs BallTree, total time, per-trial speedup with Holm p: 0.886× at 10k (p 0.0078), 0.992× at 50k (p 0.0938, not significant), **1.141×** at 100k (p 0.0078) and **1.266×** at full scale (p 0.0078). ARI = 1.0 and 0 fallbacks at every scale
  - The 2026-12-07 run (AMD host, battery, `b64ef4f` + uncommitted harness, 7,807 s) is kept as a secondary comparison. There, H3 r8 also wins at full scale (1.067×) but the crossover lies above 100k. H1 timings therefore depend on the host (results §4.5)
- **Acceptance Checks:**
  - [x] 10 trials per scale (10k, 50k, 100k, full), each with identical outputs across runs and parity with BallTree
  - [x] p-values (exact paired sign-flip, Holm-adjusted confirmatory family) and 95% confidence intervals recorded
  - [x] Zero fabricated numbers: every figure in the results doc is copied from the git-ignored result records
  - [x] Evidence-grade run from a clean committed SHA on AC power (2026-12-09, `e324f74`, `git_dirty: false`; AC power operator-reported, not recorded in the JSON or log)
  - Charts: moved to W8-02. W8-01 delivers tables only

### Milestone W8-02: Reproducibility Package, Final Audit & Thesis Report
- **Goal:** Package the complete repository for one-command independent verification, conduct code audit, and finalize thesis documentation.
- **Estimated Hours:** 10 Hours
- **Status:** **Completed** (2026-12-30)
- **Dependencies:** W8-01
- **Delivered:**
  - One-command reproduction script [`scripts/reproduce.py`] (unchanged from its authored state; opt-in steps write only into new folders under `experiments/outputs/`).
  - Final empirical evaluation report [`docs/04-development/w8-02-evaluation-report.md`] synthesizing W3-02, W7-02, ML-05 and W8-01 with provenance notes and deferred items.
  - Seven evaluation figures [`docs/assets/w8-02/fig1_*.png` … `fig7_*.png`] rebuilt by [`scripts/w8_02_figures.py`] from digest-validated result records (primary W8-01 record `28310eaa…dd3ab8`; secondary `6bafac70…bffc`; W3-02 record `a7ef7909…dcaeb`).
- **Acceptance Checks:**
  - [x] `uv run ruff check .` → clean (`[]`), 2026-12-30.
  - [x] `uv run ruff format --check .` → `127 files already formatted`, 2026-12-30.
  - [x] `uv run mypy src tests` → `mypy: No issues found`, 2026-12-30.
  - [x] `uv run pytest --cov=aegismar --cov-fail-under=85 -q` → `Pytest: 689 passed`; coverage floor 85% enforced, 2026-12-30.
  - [ ] Full from-scratch reproduction via `scripts/reproduce.py` opt-in steps (`--reingest`, `--run-w3-02`, `--run-w8-01`) — deliberately not executed: those steps rewrite `data/processed/` outputs and new `experiments/outputs/` records, and benchmark re-runs require explicit task-prompt approval (CLAUDE.md guardrail 2). The verified gate run above is the state of this close-out; cited records and figures already exist and were not regenerated.

---

## 4. Milestone Detail Specifications — Track B (Vessel Behavior ML & Anomaly Detection)

**Lead:** Kishakya  
**Governance:** Track B operates on an independent parallel schedule with flexible pacing. Milestones advance based on Kishakya's availability and research goals without rigid week-number constraints.

### Milestone ML-01: Domain Literature & AIS Telemetry Review
- **Goal:** Review maritime anomaly detection literature and existing `docs/03-research/vessel-behavior-ml.md`. Profile canonical AIS telemetry fields (`cleaned_ais.parquet`) and understand sensor sentinels/limits.
- **Estimated Hours:** 10 Hours
- **Status:** **Completed** — data profiling completed (2026-11-23); literature review completed (2026-12-04)
- **Dependencies:** Cleaned Parquet available (`data/processed/lalb_20250101/cleaned_ais.parquet`)
- **Planned Deliverables:**
  - Literature review notes and telemetry field profiling summary
  - Confirmed kinematic feature candidate list
- **Delivered so far:**
  - `experiments/anomaly/ml01_profile_dataset.py` (PR #2): reproducible profile JSON/Markdown recording git commit and input SHA-256 (reporting cadence, SOG distribution, field availability by class/group, segmentation, kinematic ranges, feed-wide silences)
  - Independent reproduction of the D0 dataset from NOAA via the new `scripts/slice_noaa_bbox.py` (143,156 sample rows; SHA-256 `42e4f766...` matches the documented sample)
  - Feature candidate list confirmed and formalized in ML-02
  - [`docs/03-research/ml-01-literature-review.md`](../03-research/ml-01-literature-review.md): 25 references (AIS data limits, surveys, method families, evaluation without labels, explainability) mapped to Track B design choices
- **Acceptance Checks:**
  - [x] Telemetry limits, sentinels, and reception gap realities documented with measured evidence (ML-02 §2, C1–C10)
  - [x] Literature review notes written ([ML-01 literature review](../03-research/ml-01-literature-review.md))

### Milestone ML-02: Vessel Trajectory Kinematic Feature Specification
- **Goal:** Formulate mathematical definitions for kinematic acceleration, angular course rates, drift angles, and transponder reporting intervals. Define windowing parameters (sliding time window vs. fixed-ping strides).
- **Estimated Hours:** 15 Hours
- **Status:** **Completed** (2026-11-23; PR #3)
- **Dependencies:** ML-01 (profiling)
- **Deliverables:**
  - [`docs/03-research/ml-02-feature-spec.md`](../03-research/ml-02-feature-spec.md) v1.0: 13 pair features (F1–F13), 13 window aggregates (W1–W13), guards G1–G8, feed-wide outage detection, decisions D1–D6 accepted
  - `experiments/anomaly/ml02_drift_breakdown.py`: COG–heading disparity breakdown supporting the lateral-drift / near-reversal split
- **Acceptance Checks:**
  - [x] Every feature has an exact formula, unit, guard and null rule
  - [x] Every guard is justified by measured ML-01 evidence rather than assumption
  - [x] Verification cases for ML-04 unit tests defined (ML-02 §11)

### Milestone ML-03: Baseline Models & Evaluation Protocol Freezing
- **Goal:** Formalize rule-based heuristic scoring thresholds and Isolation Forest architecture. Specify vessel-disjoint (70/30 MMSI) and chronological holdout splits. Parameterize synthetic perturbation types (speed jumps, crabbing, coverage dropouts).
- **Estimated Hours:** 15 Hours
- **Status:** **Completed** (2026-11-23; PR #4)
- **Dependencies:** ML-02
- **Deliverables:**
  - [`docs/03-research/ml-03-evaluation-protocol.md`](../03-research/ml-03-evaluation-protocol.md) v1.0 (frozen): development day D0 = 2025-01-01 with a stratified vessel-disjoint 70/30 split (seed 42); held-out test days T1 = 2025-01-14 and T2 = 2025-01-22 behind a test-day firewall; perturbation types A1/A2/B/C1/C2 with severity sweeps; baselines B0 (tuned ST-DBSCAN noise), R1 (ECDF-calibrated rules), M1 (Isolation Forest), M2 (LOF); metrics and cluster-bootstrap decision rules; decisions D7–D14 accepted
  - T1/T2 downloaded, sliced and ingested with integrity checks only (2026-11-23): `lalb_20250114` 121,742 rows / 348 vessels; `lalb_20250122` 119,750 rows / 356 vessels
  - **Amendments before any test-day inspection (PR #13):** v1.1 (2026-11-25, D15–D18) adds the second development day D0B = 2025-01-08 (DEV = D0 ∪ D0B, joint MMSI-grouped split), relaxes the eligibility rules and removes the 120-min gap configurations; v1.2 (2026-11-27, D19) makes eligible-context windows the primary evaluation population and the B0 negative control mandatory. v1.2 is the frozen protocol used by ML-05.
- **Acceptance Checks:**
  - [x] Data leakage prevented: vessel-disjoint partition, validation-only threshold selection, test-day firewall
  - [x] Perturbations parameterized, with severity sweeps and recorded seeds
  - [x] Protocol frozen before any test-day inspection

### Milestone ML-04: Feature Engineering Module & Baseline Experiments
- **Goal:** Implement `src/aegismar/anomaly/features.py` exactly as specified in ML-02 v1.0, with comprehensive unit tests (`tests/unit/test_anomaly.py`, including the ML-02 §11 verification cases). Build the D0 vessel partition (ML-03 §3.2) and extract development-day features, logging reproducible experiment artifacts. Test days stay behind the ML-03 firewall.
- **Estimated Hours:** 20 Hours
- **Status:** **Completed** (PR #6, merged 2026-11-25 as `95b7e50`)
- **Dependencies:** ML-03
- **Planned Deliverables:**
  - `src/aegismar/anomaly/features.py` and `tests/unit/test_anomaly.py`
  - Baseline feature extraction experiment logged under `experiments/outputs/anomaly/`
- **Acceptance Checks:**
  - Unit tests pass with $\ge 90\%$ code coverage; feature vectors conform to expected dimensions

### Milestone ML-05: Anomaly Model Evaluation & `vessel_anomaly_v1` Export
- **Goal:** Implement rule-based scorer and Isolation Forest model. Evaluate PR-AUC, precision, recall, and false alarm rates against density noise baselines. Export explainable incident GeoJSON adhering to `vessel_anomaly_v1`.
- **Estimated Hours:** 20 Hours
- **Status:** **Completed** — evaluation completed (PR #12; single final test-day evaluation run 2026-12-04); `vessel_anomaly_v1` export completed (PR #24; contract agreed by both track leads 2026-12-05)
- **Dependencies:** ML-04
- **Deliverables (completed):**
  - `src/aegismar/anomaly/rules.py` (R1 rule scorer with primary-factor attribution) and `src/aegismar/anomaly/models.py` (M1 Isolation Forest, M2 LOF, B0 ST-DBSCAN noise baseline)
  - `src/aegismar/anomaly/evaluation.py` (perturbation harness, eligibility, labels, metrics, vessel bootstrap) and `src/aegismar/anomaly/final_evaluation.py` (freeze guards, ML-03 §8 decision rules)
  - Stage 3 validation (`experiments/anomaly/ml05_validation_run.py`); thresholds and models frozen at `9ee56b4`, tag `ml05-freeze-v1`
  - Stage 4 single final evaluation on T1/T2 (`experiments/anomaly/ml05_test_evaluation.py`); results in [`ml-05-evaluation-results.md`](../03-research/ml-05-evaluation-results.md): **H-ML1 supported** (ΔF1 R1 − B0 = 0.415, one-sided 95% lower bound 0.385), **H-ML2 not established** (ΔPR-AUC M1 − R1 = −0.075)
  - `src/aegismar/anomaly/export.py` and `experiments/anomaly/ml05_export_incidents.py` (PR #24): R1 incidents exported as `vessel_anomaly_v1` GeoJSON for 2025-01-01 (702 incidents, 208 vessels), validated by the producer and by the W5-01 consumer; contract reference in [`vessel-anomaly-v1-contract.md`](../03-research/vessel-anomaly-v1-contract.md) (ADR-010 §9)
- **Acceptance Checks:**
  - [x] Rule-based and ML models evaluated on held-out splits (test days 2025-01-14 and 2025-01-22, vessels not in DEV-train)
  - [x] Incident outputs validate against `vessel_anomaly_v1` schema (2025-01-01 export: 0 violations in the producer validator and in the W5-01 consumer validator; 702 incidents loaded)
  - [x] Factor attributions provide physical explanations for 100% of alerts (every exported R1 incident, 702 of 702, has a non-null `primary_factor` with its score and the `observed_*` physical values; M1/M2 are not exported because they have no explanation of their own)
