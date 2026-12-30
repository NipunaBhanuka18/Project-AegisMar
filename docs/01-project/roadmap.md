# Eight-Week Development Roadmap

> **Project AegisMar: Explainable Maritime Traffic Intelligence & Vessel Behavior Anomaly Detection Platform**

**Document Version:** 2.6 (2026-12-30: W8-02 completed — reproducibility package, final audit and thesis report delivered (`docs/04-development/w8-02-evaluation-report.md`); W8-01 evidence-grade run confirmed host-dependent; 500k-ping scale deferred to a future dataset day; tag `v0.1.0` gated on a post-PR-#34 release check on a clean tree; 2026-12-05: ML-01 and ML-05 completed, `vessel_anomaly_v1` agreed and exported; 2026-12-04: ML-03 v1.2 recorded)  
**Status:** Approved Roadmap (Collaborative Dual-Track Architecture)  
**Track A Capacity:** 200 Hours (8 Weeks @ 25 Hours/Week) — Lead: NipunaBhanuka18  
**Track B Capacity:** Independent Parallel Track — Lead: Kishakya *(independent flexible schedule)*  

---

## 1. Roadmap Architecture

The development lifecycle operates across two complementary, decoupled research tracks:
- **Track A (Platform, Clustering & Spatial Intelligence — Lead: NipunaBhanuka18)**:
  1. **Foundations (Weeks 1–2)**: Ingestion, sentinel filtering, spatial indexing, and test oracles.
  2. **Core Research Algorithms (Weeks 3–4)**: ST-DBSCAN clustering, H3 candidate acceleration, stay-points, and anchorages.
  3. **Platform Storage & Serving (Weeks 5–6)**: DuckDB in-process analytics, contract integration, and read-only FastAPI service.
  4. **Geospatial UI & Research Defense (Weeks 7–8)**: Interactive map, benchmarking, reproducibility package, and final thesis documentation.
- **Track B (Parallel Behavioral ML Anomaly Research Track — Lead: Kishakya)**:
  - Operates on an independent schedule decoupled from Track A's critical path.
  - Consumes cleaned Parquet datasets via the canonical schema and exports incident predictions via the `vessel_anomaly_v1` GeoJSON contract.
  - Governed by milestones `ML-01` through `ML-05` with flexible pacing.

---

## 2. Weekly Milestone Breakdown — Track A (Platform & Clustering)

### Week 1: Repository Setup, Data Architecture & Ingestion Engine
- **Capacity**: 25 Hours
- **Primary Goal**: Establish an immutable repository baseline and implement deterministic AIS ingestion with sentinel masking.
- **Key Deliverables**:
  - `W1-01`: Repository initialization, Python 3.11 environment, testing/linting/typing gates, documentation tree.
  - `W1-02`: AIS schema parsing, coordinate boundary filtering, sentinel value coercion, and Parquet storage writer.
- **Dependencies**: None.
- **Acceptance Gate**: 100% passing unit tests on synthetic corrupted AIS pings; strict mypy and ruff compliance; clean Parquet round-trip.

### Week 2: Ingestion Hardening & BallTree Reference ST-DBSCAN Engine
- **Capacity**: 25 Hours
- **Primary Goal**: Complete bounded W1-02B ingestion corrections and implement the verified Haversine BallTree reference ST-DBSCAN engine with an independent brute-force test oracle.
- **Key Deliverables**:
  - `W2-01`: Ingestion corrections (strict MMSI validation, full-record duplicate/conflict semantics, ambiguous header rejection, accurate memory documentation), `scikit-learn` Haversine `BallTree` neighborhood engine, provider-agnostic deterministic core-first ST-DBSCAN, independent $O(N^2)$ brute-force test oracle, 16 critical test fixtures, and exploratory baseline run on the LA/LB dataset.
- **Dependencies**: Week 1 cleaned Parquet dataset.
- **Acceptance Gate**: BallTree neighborhood sets, core/border/noise roles, and final cluster labels match the independent brute-force oracle 100% across all synthetic and randomized test fixtures; real LA/LB dataset baseline executes deterministically.

### Week 3: H3 Candidate Optimization, Completeness Testing & Comparative H1 Benchmarks
- **Capacity**: 25 Hours
- **Primary Goal**: Implement the correctness-preserving Uber H3 neighborhood provider plugging into the shared ST-DBSCAN core, verify completeness across cell boundaries and pentagons, and execute comparative H1 benchmarks against the BallTree reference.
- **Status (2026-11-28)**: **Completed.**
- **Key Deliverables** (IDs aligned with the [milestone board](../04-development/milestones.md)):
  - `W3-01` / `W3-01A` / `W3-01B` *(Completed)*: Uber H3 candidate generation engine (`H3NeighborhoodProvider`) with exact geodesic and temporal pruning. Completeness was verified across cell boundaries, pentagons, the dateline and high latitudes against the brute-force oracle and BallTree reference, and the empirical Option B correctness contract was finalized.
  - `W3-02A` *(Completed, PR #8)*: Dataset provenance and deterministic logical content fingerprinting ([ADR-011](../02-architecture/decisions/ADR-011-dataset-provenance-and-content-fingerprinting.md)).
  - `W3-02` *(Completed)*: Quantitative comparative H1 benchmark: neighbor recall and precision, ARI, build / query / clustering wall time, and peak memory. See the [protocol](../03-research/w3-02-benchmark-protocol.md) and [results](../03-research/w3-02-benchmark-results.md).
- **Dependencies**: Week 2 BallTree ST-DBSCAN reference engine and oracle.
- **Acceptance Gate**: Cluster labels between H3-accelerated and BallTree engines achieve exact concordance with 100% eligible-neighbor recall on correctness tests and empirically measured runtime comparisons.
  - *Met:* exact parity at every scale. On one host, H3 r8 is 1.150× faster than BallTree at full scale (143,116 rows) and slower below 100k.

### Week 4: Stay-Point Extraction & Anchorage Intelligence
- **Capacity**: 25 Hours
- **Primary Goal**: Detect vessel stops and classify anchorage zones while excluding port terminals.
- **Key Deliverables**:
  - `W4-01`: Trajectory stay-point extraction algorithm ($\Delta D_{\text{max}}$, $\Delta T_{\text{min}}$).
  - `W4-02`: GeoJSON berth polygon loader and spatial point-in-polygon exclusion.
  - `W4-03`: Anchorage basin aggregation reporting unique vessel counts (`MMSI`) and dwell duration.
- **Dependencies**: Week 3 clustering engine.
- **Acceptance Gate**: Docked vessels inside berth polygons are strictly excluded from anchorage statistics; unique vessel counts are decoupled from ping counts.

### Week 5: Platform Analytical Storage & Contract Integration
- **Capacity**: 25 Hours
- **Primary Goal**: Integrate in-process DuckDB analytical storage, generate precomputed GeoJSON layers for clusters and anchorages, and establish contract ingestion validation for the provisional `vessel_anomaly_v1` schema.
- **Key Deliverables**:
  - `W5-01`: DuckDB integration querying Parquet partitions and generating GeoJSON outputs.
  - `W5-02`: Contract validation and ingestion pipeline for `vessel_anomaly_v1` GeoJSON FeatureCollections.
- **Dependencies**: Weeks 3 and 4 spatial clustering and anchorage outputs.
- **Acceptance Gate**: Sub-50ms analytical aggregations over Parquet via DuckDB; clean schema validation of anomaly contract payloads.

### Week 6: Read-Only FastAPI Service Implementation
- **Capacity**: 25 Hours
- **Primary Goal**: Implement stateless, read-only HTTP API serving precomputed spatial layers and anomaly incidents from DuckDB.
- **Key Deliverables**:
  - `W6-01`: Lightweight, read-only FastAPI service providing endpoints for clusters, anchorages, and anomalies.
  - `W6-02`: Integration test suite validating API response schemas and performance.
- **Dependencies**: Week 5 DuckDB analytical storage layer.
- **Acceptance Gate**: Sub-50ms API response times on localhost for precomputed GeoJSON layers; zero mutable endpoints.

### Week 7: Geospatial Dashboard & End-to-End Validation
- **Capacity**: 25 Hours
- **Primary Goal**: Build a lightweight web map interface for incident inspection and run end-to-end integration tests.
- **Key Deliverables**:
  - `W7-01`: Browser-based map interface (Leaflet or MapLibre) rendering cluster polygons, anchorage zones, and trajectory tracks.
  - `W7-02`: Incident inspection panel displaying anomaly explanations and kinematic metrics.
  - `W7-03`: End-to-end integration test validating the complete pipeline from raw sample to map visualization.
- **Dependencies**: Week 6 FastAPI service.
- **Acceptance Gate**: Smooth rendering of sample coastal sector; analyst can click an anomaly and see its exact physical justification.

### Week 8: Scientific Benchmarking, Reproducibility & Research Defense
- **Capacity**: 25 Hours
- **Primary Goal**: Execute formal benchmarks, document reproducibility package, and finalize research findings.
- **Status (2026-12-30)**: **Completed.** W8-01 evidence-grade run made 2026-12-09 from clean `main` `e324f74` (PR #31). W8-02 completed 2026-12-30: empirical evaluation report [`docs/04-development/w8-02-evaluation-report.md`] with H1/W3-02/W7-02/ML-05 synthesis, provenance notes and deferred items; seven figures [`docs/assets/w8-02/fig1–fig7.png`]; one-command reproduction script [`scripts/reproduce.py`]. This report serves as the thesis evaluation portion of W8-03; final codebase freeze and tag `v0.1.0` remain gated (see below).
- **Key Deliverables** (IDs aligned with the [milestone board](../04-development/milestones.md)):
  - `W8-01` *(Completed)*: multi-trial automated benchmark harness; H3 r8 vs BallTree total-time speedup 0.886× at 10k, parity 0.992× at 50k (not significant), 1.141× at 100k, 1.266× at full scale (143,116 rows); ARI = 1.0, 0 fallbacks. See [W8-01 Benchmark Results](docs/04-development/w8-01-benchmark-results.md).
  - `W8-02` *(Completed)*: report, figures and reproduction script as above. **Deferred:** the 500k-ping scale (roadmap Week 8 `W8-01` row) is not reachable with the 143,116-row v1.1 day and was not run; any future 500k run needs a new dataset day and explicit task-prompt approval (benchmark re-runs require approval).
  - `W8-03` *(aligned with W8-02)*: thesis evaluation report delivered via `w8-02-evaluation-report.md`; final codebase freeze and `v0.1.0` tag are **not** created here — the tag is gated on a post-PR-#34 merge into `main` and a passing `scripts/reproduce.py --release-check` on a clean tree.
- **Dependencies**: Weeks 1–7 complete.
- **Acceptance Gate**: One-command benchmark execution; zero discrepancies between reported figures and measured data (all figures in `w8-02-evaluation-report.md` are copied from git-ignored result records; none re-measured).

---

## 3. Parallel ML Research Track (Lead: Kishakya)

The machine learning anomaly detection research track proceeds in parallel with its own flexible milestone backlog. No hard deadlines are imposed; milestone timing and priorities will be established collaboratively upon Kishakya's onboarding review.

### Proposed Initial ML Milestones
- **ML-01: Domain Literature & AIS Schema Review**:
  - Review maritime anomaly detection literature and existing `docs/03-research/vessel-behavior-ml.md`.
  - Profile canonical AIS telemetry fields (`cleaned_ais.parquet`) and understand sensor sentinels/limits.
  - *Deliverable*: Literature summary notes and confirmed feature selection strategy.
  - *Status (2026-12-05)*: **Completed** — data profiling (PR #2) and [literature review](../03-research/ml-01-literature-review.md) (25 references, 2026-12-04).
- **ML-02: Vessel Trajectory Feature Specification**:
  - Formulate mathematical definitions for kinematic acceleration, angular course rates, drift angles, and transponder reporting intervals.
  - Define windowing parameters (sliding time window vs. fixed-ping strides).
  - *Deliverable*: Trajectory feature extraction specification document.
  - *Status (2026-11-24)*: **Completed** — [ML-02 v1.0](../03-research/ml-02-feature-spec.md).
- **ML-03: Baseline Models & Evaluation Protocol Freezing**:
  - Formalize rule-based heuristic scoring thresholds and Isolation Forest architecture.
  - Specify a vessel-disjoint (70/30 MMSI) split of the development day and separate held-out test days (replacing the earlier chronological holdout idea).
  - Parameterize synthetic perturbation types (speed jumps, crabbing, coverage dropouts) with maritime physical bounds.
  - *Deliverable*: Evaluation protocol document and perturbation configuration schema.
  - *Status (2026-11-24)*: **Completed** — [ML-03 v1.0](../03-research/ml-03-evaluation-protocol.md) (frozen); test days 2025-01-14 and 2025-01-22 ingested.
  - *Amended (2026-11-25 / 2026-11-27, before any test-day inspection)*: v1.1 adds the second development day 2025-01-08 with a joint vessel split; v1.2 makes eligible-context windows the primary evaluation population (PR #13).
- **ML-04: First Reproducible Feature-Engineering Experiment**:
  - Implement `src/aegismar/anomaly/features.py` with comprehensive unit tests (`tests/unit/test_anomaly.py`).
  - Extract feature representations for the development day (2025-01-01) and log reproducible experiment artifacts under `experiments/outputs/anomaly/`. Held-out test days stay behind the ML-03 firewall.
  - *Deliverable*: Feature extractor module and baseline experiment summary JSON.
  - *Status (2026-11-25)*: **Completed** — merged in PR #6 (`95b7e50`).
- **ML-05: Anomaly Model Evaluation & `vessel_anomaly_v1` Export**:
  - Implement rule-based scoring engine and Isolation Forest model.
  - Evaluate PR-AUC, precision, recall, and false alarm rates on held-out splits.
  - Export explainable incident GeoJSON conforming to the `vessel_anomaly_v1` contract for DuckDB ingestion.
  - *Deliverable*: Anomaly scoring modules, evaluation benchmark logs, and verified incident GeoJSON.
  - *Status (2026-12-05)*: **Completed** — detectors, perturbation harness and the single final test-day evaluation (PR #12; [results](../03-research/ml-05-evaluation-results.md): H-ML1 supported, H-ML2 not established); `vessel_anomaly_v1` export of explainable R1 incidents (PR #24; [contract](../03-research/vessel-anomaly-v1-contract.md) agreed by both track leads, consumed by W5-01/W6-01).

