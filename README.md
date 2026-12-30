# Project AegisMar

> **Explainable Maritime Traffic Intelligence & Vessel Behavior Anomaly Detection Platform**

[![Python 3.11](https://img.shields.io/badge/python-3.11-blue.svg)](https://www.python.org/downloads/release/python-3119/)
[![Project Status: Pre-Alpha MVP](https://img.shields.io/badge/status-pre--alpha%20MVP-blue.svg)](#2-current-status--research-tracks)
[![License: Pending](https://img.shields.io/badge/license-pending-lightgrey.svg)](#14-license--attribution)

> [!TIP]
> **New to Project AegisMar or reviewing for the first time?**  
> Read the **[START HERE Onboarding Guide](docs/START-HERE.md)** for a complete walkthrough of the real maritime problem, platform architecture, verified mathematical baselines, and quickstart reproduction instructions.

---

## 1. Project Overview

**Project AegisMar** is an undergraduate AI research and software engineering initiative designed to build a scientifically rigorous, reproducible maritime Automatic Identification System (AIS) analytics platform.

The platform operates as a collaborative, multi-engine modular monolith structured around two complementary research tracks:
1. **Clustering & Spatial Indexing Track (Track Lead: NipunaBhanuka18)**: Scalable spatiotemporal density clustering (ST-DBSCAN) comparing discrete hexagonal indexing (Uber H3) against a geodesic Haversine BallTree baseline, combined with vessel-aware stay-point and anchorage intelligence.
2. **Vessel Behavior Anomaly Detection Track (Track Lead: Kishakya)**: Trajectory-aware kinematic feature engineering and unsupervised anomaly detection (multi-factor kinematic scoring and Isolation Forest / LOF baselines) producing explainable physical justifications for alerts.

---

<a id="current-status"></a>
## 2. Current Status & Research Tracks

- **Phase**: **Week 8 complete — Track A `W8-01` benchmark execution completed (2026-12-09; harness PR #31) and `W8-02` reproducibility package, final audit and thesis report completed 2026-12-30 ([report](docs/04-development/w8-02-evaluation-report.md), [figures](docs/assets/w8-02/), [`scripts/reproduce.py`](scripts/reproduce.py)). `W7-02` end-to-end verification completed 2026-12-07 (PR #29); `W7-01` map dashboard completed 2026-12-05 (PR #26, polish PR #27 on 2026-12-06); `W6-01` completed 2026-12-05; `W5-01` completed 2026-12-05; Week 4 (`W4-01`, `W4-02`) completed 2026-12-04. Track B ML-01 to ML-05 completed 2026-12-05.** All Track A milestones W1-01 through W8-02 are completed.
  - Track A: Week 3 (H3, W3-02A provenance, W3-02 benchmark) is done. **W4-01** adds a pure Python/NumPy stay-point extractor, layered 2025-01-01 anchorage classification and berth-exclusion reference geometry under [`data/reference/`](data/reference/README.md) ([ADR-012](docs/02-architecture/decisions/ADR-012-staypoint-extraction-and-berth-anchorage-geometry.md)). **W4-02** adds `aegismar anchorages`: designated-anchorage dwell metrics by unique MMSI and `CANDIDATE_INFORMAL_WAITING_ZONE` clustering of undesignated stays (unconfirmed candidates; they can be marinas or berth-coverage gaps). **W5-01** adds [`src/aegismar/storage/duckdb_engine.py`](src/aegismar/storage/duckdb_engine.py): in-process DuckDB analytics over the canonical Parquet and the W4-02 / cluster layers, read-only GeoJSON builders, and consumer-side validation of the `vessel_anomaly_v1` contract (agreed with Track B on 2026-12-05). **W6-01** adds the read-only FastAPI service [`src/aegismar/api/main.py`](src/aegismar/api/main.py) (`/health`, `/api/v1/clusters`, `/api/v1/anchorages`, `/api/v1/anomalies`; GET only) and `aegismar serve` (default `127.0.0.1:8000`). **W7-01** adds a zero-build-step map dashboard ([`src/aegismar/ui/`](src/aegismar/ui/), vanilla JS with vendored Leaflet 1.9.4) served at `/` by `aegismar serve`.
  - Track B: **ML-01 to ML-05 completed (2026-12-05).** **ML-05 evaluation** on the held-out test days (PR #12): H-ML1 supported (R1 beats the density-noise baseline B0 by 0.415 F1), H-ML2 not established (Isolation Forest does not beat R1); see [ML-05 results](docs/03-research/ml-05-evaluation-results.md). **ML-05 export** (PR #24): explainable R1 incidents in the [`vessel_anomaly_v1` contract](docs/03-research/vessel-anomaly-v1-contract.md), signed off by both track leads; the 2025-01-01 export (702 incidents, 208 vessels) loads into the W5-01 store and is served by `GET /api/v1/anomalies`. **ML-01** adds the [literature review](docs/03-research/ml-01-literature-review.md) (25 references).
  - **W7-02** verifies the pipeline end to end, from raw CSV to the dashboard ([verification](docs/04-development/w7-02-e2e-verification.md)). **W8-01** times every pipeline stage, the read-only API and H1 over 10 trials. The full set of numbers is in the [W8-01 results](docs/04-development/w8-01-benchmark-results.md). The API serves the real 2025-01-01 `vessel_anomaly_v1` export (702 incidents; scores are not probabilities).
  - Next: W8-02 reproducibility package, final audit and thesis report (Track A). All planned Track B milestones are complete.
- **State**:
  - Validated AIS ingestion pipeline (`zstd` Parquet + manifest, logical content fingerprints).
  - Reference Haversine `BallTree` ST-DBSCAN (`stdbscan-core-first-v1.0`) and an independent $O(N^2)$ brute-force oracle.
  - Uber H3 candidate neighborhood provider (Option B correctness contract).
  - Stay-point extraction with berth exclusion and layered anchorage classification (W4-01), and anchorage dwell analytics by unique MMSI with candidate informal waiting zones (W4-02).
  - In-process DuckDB analytical storage with validated layers and `vessel_anomaly_v1` consumer validation (W5-01).
  - Read-only FastAPI service serving GeoJSON FeatureCollections from the DuckDB store, launched with `aegismar serve` (W6-01), and the interactive geospatial web map dashboard at `/` (W7-01).
  - Track B trajectory feature extractor (ML-04), the ML-05 detectors (R1 rule scorer, Isolation Forest / LOF, ST-DBSCAN noise baseline) with the perturbation harness and evaluation runners (PR #12), and the `vessel_anomaly_v1` incident exporter (PR #24).
  - **671 automated tests, 97.71% coverage** (local run on top of `main` `e324f74`, 2026-12-09; in CI two of them are skipped because they need local data), enforced by GitHub Actions CI (ruff, ruff format, mypy, pytest with coverage ≥ 85%).
- **W8-01 result (H1, evidence-grade run, Holm-adjusted)**:
  - **Run:** 2026-12-09 from clean `main` `e324f74` on an Intel host on AC power (operator-reported).
  - H3 matches BallTree exactly at every scale: ARI = 1.0 and 0 fallbacks.
  - H3 r8 vs BallTree total time:
    - 0.886× at 10k (BallTree faster);
    - parity at 50k (0.992×, not significant);
    - **1.141× faster at 100k**;
    - **1.266× faster at full scale** (143,116 rows).
  - **Host dependence:** an earlier battery-powered run on another host also found H3 faster at full scale (1.067×) but not at 100k.
  - See [W8-01 Benchmark Results](docs/04-development/w8-01-benchmark-results.md). The earlier W3-02 result (1.15× at full scale) is in [W3-02 Benchmark Results](docs/03-research/w3-02-benchmark-results.md).
- **ML-05 result (single final test-day evaluation, synthetic perturbations)**:
  - On vessels never used for training, on two held-out days, the kinematic rule scorer **R1 beats the ST-DBSCAN density-noise baseline B0 by 0.415 F1** (one-sided 95% lower bound 0.385): **H-ML1 supported**, including the pre-registered 15-point margin.
  - **Isolation Forest does not beat R1** (PR-AUC 0.075 lower): **H-ML2 not established**.
  - R1 ranks first on all four headline faults, but on clean data it raises more false alarms than Isolation Forest, LOF and B0 (148 per 1,000 vessel-hours, 92% of flagged windows on stationary vessels).
  - See [ML-05 Evaluation Results](docs/03-research/ml-05-evaluation-results.md) (§9 below for the summary table).
- **Codebase Implementation**: Pre-alpha (`0.1.0.dev1`).
- **Research Tracks**:
  - **Track A (Clustering & Platform Lead: NipunaBhanuka18)**: W8-01 benchmark execution is completed (2026-12-09). W8-02 reproducibility package, final audit and thesis report completed 2026-12-30 ([report](docs/04-development/w8-02-evaluation-report.md)). All Track A milestones W1-01 through W8-02 are completed; `v0.1.0` tag gated on post-PR-#34 release check on a clean tree.
  - **Track B (ML Anomaly Detection Lead: Kishakya)**: ML-01 to ML-05 completed, including the explainable incident export in the agreed [`vessel_anomaly_v1` contract](docs/03-research/vessel-anomaly-v1-contract.md) consumed by the W5-01 storage layer and the W6-01 API. Independent track; see [ML-01 Literature Review](docs/03-research/ml-01-literature-review.md), [ML Research Proposal](docs/03-research/vessel-behavior-ml.md), [ML-02 Feature Specification](docs/03-research/ml-02-feature-spec.md), [ML-03 Evaluation Protocol](docs/03-research/ml-03-evaluation-protocol.md), [ML-05 Evaluation Results](docs/03-research/ml-05-evaluation-results.md) and [Collaborator Onboarding Guide](docs/05-guides/ml-research-onboarding.md).
  - Shared analytical storage (DuckDB) implemented in W5-01 and the read-only FastAPI service in W6-01; the interactive geospatial web map dashboard in W7-01.

---

## 3. Maritime Problem Statement

Maritime domain awareness (MDA) relies heavily on global AIS transponder broadcasts. However, real-world AIS data poses severe analytical bottlenecks:
1. **High Volume & Velocity**: Billions of spatial pings overwhelm naive quadratic spatial algorithms.
2. **Data Quality Flaws**: Pervasive missing records, dead-reckoning nulls, GPS drift, and sentinel values (e.g., SOG 102.3 kt, heading 511°, status 15).
3. **Density Noise vs. Malicious Anomalies**: Vessels lingering in holding areas or drifting with tidal currents generate dense clusters that naive detectors misclassify as anomalous, while actual kinematic deviations (e.g., sudden dark transponder gaps, abnormal loitering outside designated anchorages) are obscured.
4. **Lack of Explainability**: Maritime decision-support literature highlights that opaque "black box" anomaly scores risk operator alert fatigue; effective intervention requires transparent, physical justifications for alerts.

---

## 4. Research Objectives

### Primary Research Objective (RQ1)
Investigate the measured runtime, query latency, and memory performance of an **H3-accelerated Spatiotemporal DBSCAN (ST-DBSCAN)** candidate-generation engine compared against a reference **Haversine BallTree** baseline. The objective requires verifying whether discrete hexagonal partitioning achieves measurable indexing and query efficiency while guaranteeing 100% eligible-neighbor recall on defined correctness tests.

The W3-02 and W8-01 benchmarks found exact parity at all tested scales, and the speedup for H3 r8 depends on scale. In the W8-01 evidence-grade run (one host, one dataset day, Holm-adjusted), H3 r8 was slower at 10k, at parity at 50k, and faster at 100k (1.141×) and full scale (1.266×). On a second host H3 r8 was faster only at full scale (1.067×), so the crossover scale depends on the host. Generalization beyond these hosts, this dataset and this parameter set remains untested.

### Secondary Research Objective (RQ2)
Evaluate whether a **lightweight, trajectory-aware rule-based scoring engine** (augmented conditionally with Isolation Forest) can reliably surface kinematic anomalies (drift, loitering, speed discontinuities) with significantly lower false-positive rates than point-density outlier baselines.

The ML-05 evaluation tested this under the frozen ML-03 v1.2 protocol on synthetic perturbations (speed spikes, position jumps, heading drift, reporting gaps) injected into real AIS tracks of held-out vessels and days. The rule scorer beat the density-noise baseline by 0.415 F1 (H-ML1 supported), and Isolation Forest did not beat the rule scorer (H-ML2 not established). On clean data, the rule scorer raised more false alarms than Isolation Forest, mostly on stationary vessels. These are detection results for injected faults; detection of real maritime incidents remains untested.

---

## 5. Planned MVP Features

- **Validated AIS Ingestion**: Deterministic Parquet-based ingestion with explicit sentinel masking, coordinate bounds validation, and chronological trajectory sorting.
- **Dual Spatiotemporal Clustering Engines**:
  - *Baseline*: `scikit-learn` BallTree utilizing exact haversine metric.
  - *Candidate-Accelerated*: Uber H3 discrete global grid index with correctness-preserving neighbor expansion.
- **Vessel-Aware Anchorage Analytics**: Stay-point extraction, port berth exclusion, and true unique-vessel dwell tracking (distinguishing vessel count from raw ping density).
- **Explainable Anomaly Scoring**: Multi-factor kinematic scoring (speed jump, turn-rate anomalies, dark transponder gaps, anchorage boundary violations). *Status:* the window-level rule scorer with a named primary factor per alert, Isolation Forest / LOF baselines and their held-out evaluation are implemented (ML-04, ML-05), and R1 incidents are exported in the agreed `vessel_anomaly_v1` contract with per-factor scores and physical values (PR #24).
- **Read-Only API & Map Inspector**: Lightweight FastAPI service delivering precomputed GeoJSON layers to an interactive Leaflet/MapLibre browser dashboard.

---

## 6. High-Level Architecture

AegisMar is designed as a **Python-first modular monolith** prioritizing scientific correctness, local execution, and reproducibility without distributed systems overhead. The platform decouples data engineering, spatial clustering, and trajectory anomaly detection across modular boundaries:

```mermaid
flowchart TD
    subgraph Data ["Data & Contract Layer (Local Parquet)"]
        Raw["Raw AIS Telemetry (CSV)"] --> Ingest["Ingestion & Quality Engine"]
        Ingest --> CleanParquet[("Cleaned Parquet (19 Canonical Columns)")]
    end

    subgraph TrackA ["Track A: Geospatial Indexing & Clustering (Lead: NipunaBhanuka18)"]
        CleanParquet --> BallTree["BallTree ST-DBSCAN (Baseline)"]
        CleanParquet --> H3["H3 ST-DBSCAN (Candidate Accelerated)"]
        H3 --> StayPoint["Stay-Point & Anchorage Intelligence"]
    end

    subgraph TrackB ["Track B: Vessel Behavior ML (Lead: Kishakya)"]
        CleanParquet --> TrajFeat["Kinematic Feature Extractor (ML-04)"]
        TrajFeat --> RuleEngine["Rule-Based Kinematic Scorer R1 (ML-05)"]
        TrajFeat --> IsoForest["Isolation Forest & LOF Baselines (ML-05)"]
        RuleEngine --> Eval["Perturbation Harness & Frozen Held-Out Evaluation (ML-03 / ML-05)"]
        IsoForest --> Eval
        RuleEngine --> AnomalyContract["vessel_anomaly_v1 GeoJSON Export (R1 incidents, agreed contract)"]
    end
    BallTree -.->|"ST-DBSCAN noise baseline B0"| Eval

    subgraph Serving ["Serving & Presentation Layer"]
        StayPoint --> DuckDBStore[("DuckDB Analytical Query Layer")]
        AnomalyContract --> DuckDBStore
        DuckDBStore --> FastAPISvc["Read-Only FastAPI Service"]
        FastAPISvc --> MapDashboard["Geospatial Map Dashboard"]
    end
```

---

## 7. Technology Stack

| Component | Current Status | Planned Technology | Selection Justification |
|---|---|---|---|
| **Runtime** | Python 3.11.9 | Python 3.11.9 | Binary wheel compatibility on Windows for C-extensions (`h3`, `scikit-learn`). |
| **Package Manager**| `uv` (0.11.x) | `uv` | High performance, reproducible dependency locking (`uv.lock`), PEP 621 compliant. |
| **Build Backend** | `hatchling` | `hatchling` | Standard, modern PEP 517 build backend. |
| **Quality Gates** | `ruff`, `mypy`, `pytest` | `ruff`, `mypy`, `pytest` | Sub-second linting/formatting, strict static typing, rigorous unit testing. |
| **Data Engine** | Implemented (`pyarrow`, `duckdb` W5-01) | `duckdb`, `pyarrow` | Columnar Parquet I/O (`zstd`) via PyArrow; in-process DuckDB analytics over Parquet (W5-01). |
| **Anomaly Detection** | Implemented: features (ML-04), R1 / Isolation Forest / LOF / B0 and evaluation (ML-05) | `numpy`, `pyarrow`, `scikit-learn` (`IsolationForest`, `LocalOutlierFactor`) | ECDF-calibrated rule scoring with a named primary factor per window; scikit-learn unsupervised baselines; no new dependency added. |
| **Spatial Indexing**| Implemented: BallTree (W2-01) & H3 (W3-01B) | `numpy`, `scikit-learn`, `h3` (4.x) | Haversine `BallTree` reference engine and empirical H3 hexagonal candidate provider (calibrated Res 7–9) with fail-closed fallback; bit-for-bit graph parity verified on authentic NOAA AIS. |
| **Web Service** | Implemented (W6-01) | `fastapi`, `uvicorn` | Lightweight, asynchronous, typed, read-only HTTP endpoints serving GeoJSON. |
| **Geospatial UI** | Implemented (W7-01) | Vanilla JS + Leaflet 1.9.4 (vendored) | Zero-build-step interactive geospatial visualization. |

---

## 8. Development Roadmap & Dual-Track Architecture

The project is structured across two complementary, decoupled research tracks:

### Track A: Maritime Traffic & Platform Foundation (Lead: NipunaBhanuka18)
Estimated 200 hours (25 h/week) across an 8-week engineering baseline:
- **Week 1**: Repository initialization, doc tree, AIS data ingestion, and sentinel masking.
- **Week 2**: Ingestion hardening, Haversine `BallTree` reference ST-DBSCAN, and independent brute-force oracle verification.
- **Week 3**: Uber H3 candidate optimization, boundary/pentagon completeness testing, and comparative H1 benchmarks.
- **Week 4**: Vessel-aware stay-point extraction and anchorage dwell analysis (with berth exclusion).
- **Week 5**: Analytical storage integration (DuckDB/Parquet) and ML anomaly contract ingestion.
- **Week 6**: Read-only FastAPI service implementation serving precomputed clusters, anchorages, and anomalies.
- **Week 7**: Geospatial dashboard implementation and end-to-end analytical validation.
- **Week 8**: Performance benchmarking, reproducibility report, and research paper completion.

### Track B: Vessel Behavior ML & Anomaly Detection (Lead: Kishakya)
Independent parallel research track with its own flexible milestone backlog (`ML-01` to `ML-05`):
- Trajectory kinematic feature engineering, rule-based explainability scoring, unsupervised Isolation Forest/LOF baselines, and `vessel_anomaly_v1` GeoJSON contract export. Operates on an independent schedule decoupled from Track A's critical path.
- **Done so far:**
  - **ML-01:** dataset profiling. Reporting cadence is about 70 s for moving vessels and 180 s for stationary ones; there are feed-wide reception silences; heading is missing for most Class B rows.
  - **ML-02:** feature specification (13 pair features, 13 window features, guards G1–G8).
  - **ML-03:** evaluation protocol, frozen before any test-day inspection:
    - two development days (2025-01-01, 2025-01-08) with a joint vessel-disjoint 70/30 split;
    - two held-out test days (2025-01-14, 2025-01-22) behind a test-day firewall;
    - five perturbation types with severity sweeps;
    - vessel-bootstrap decision rules.
    - It was amended twice (v1.1, v1.2) before any test-day inspection.
  - **ML-04:** feature extractor.
  - **ML-05:** detectors, validation, freeze (tag `ml05-freeze-v1`), the single final test-day evaluation, and the `vessel_anomaly_v1` incident export ([contract](docs/03-research/vessel-anomaly-v1-contract.md), PR #24).
  - **ML-01 literature review:** [25 references](docs/03-research/ml-01-literature-review.md) mapped to the Track B design choices.
- **Remaining:** none of the planned milestones. Track B results feed the W7-01 dashboard through the W6-01 API.

---

## 9. Current Milestones & Progress

### Track A Milestones (Platform & Clustering — NipunaBhanuka18)

| Milestone | Title | Target Week | Status |
|---|---|---|---|
| **W1-01** | Repository Initialization & Documentation Foundation | Week 1 | **Completed** |
| **W1-02A**| NOAA AIS Dataset Selection & Schema Investigation | Week 1 | **Completed** |
| **W1-02B**| AIS Ingestion, Data Quality & Parquet Storage | Week 1 | **Completed** |
| **W2-01** | Ingestion Corrections, BallTree ST-DBSCAN & Brute-Force Oracle | Week 2 | **Completed** |
| **DOC-01** | Evidence-Backed Research & Engineering Documentation | Week 2+ | **Completed** |
| **DOC-01A**| Research Documentation Accuracy & Collaborator Readiness | Week 2+ | **Completed** |
| **W3-01** | H3 Candidate Optimization & Completeness Verification | Week 3 | **Completed** |
| **W3-01A**| H3 Completeness Audit, Correctness Hardening & PR Prep | Week 3 | **Completed** |
| **W3-01B**| H3 Correctness Contract Finalization | Week 3 | **Completed** |
| **W3-02A**| Dataset Provenance & Deterministic Fingerprinting | Week 3 | **Completed** |
| **W3-02** | Comparative H1 Benchmarking (BallTree vs. H3) | Week 3 | **Completed** ([results](docs/03-research/w3-02-benchmark-results.md)) |
| **W4-01** | Stay-Point Extraction & Anchorage Dwell Identification | Week 4 | **Completed** ([ADR-012](docs/02-architecture/decisions/ADR-012-staypoint-extraction-and-berth-anchorage-geometry.md)) |
| **W4-02** | Anchorage Basin Dwell & Utilization Analytics | Week 4 | **Completed** (`aegismar anchorages`) |
| **W5-01** | DuckDB In-Process Analytics & Contract Integration | Week 5 | **Completed** (`aegismar.storage`) |
| **W6-01** | Read-Only FastAPI Service Implementation | Week 6 | **Completed** (`aegismar.api`) |
| **W7-01** | Interactive Geospatial Web Map Dashboard | Week 7 | **Completed** (`aegismar.ui`, PR #26, PR #27) |
| **W7-02** | End-to-End Pipeline Integration & Verification | Week 7 | **Completed** (PR #29; [verification](docs/04-development/w7-02-e2e-verification.md)) |
| **W8-01** | Automated Benchmark Execution (10k, 50k, 100k, full) | Week 8 | **Completed** (PR #31; [results](docs/04-development/w8-01-benchmark-results.md)) |
| **W8-02** | Reproducibility Package, Final Audit & Thesis Report | Week 8 | **Completed** ([report](docs/04-development/w8-02-evaluation-report.md)) |

### Track B Milestones (Behavioral ML & Anomaly Detection — Kishakya)

| Milestone | Title | Target Phase | Status |
|---|---|---|---|
| **ML-01** | Domain Literature, AIS Schema & Telemetry Review | Phase 1 | **Completed** (data profiling; [literature review](docs/03-research/ml-01-literature-review.md)) |
| **ML-02** | Vessel Trajectory Kinematic Feature Specification | Phase 2 | **Completed** ([v1.0](docs/03-research/ml-02-feature-spec.md)) |
| **ML-03** | Baseline Models & Evaluation Protocol Freezing | Phase 3 | **Completed** ([v1.2](docs/03-research/ml-03-evaluation-protocol.md), frozen) |
| **ML-04** | Feature Engineering Module & Baseline Experiments | Phase 4 | **Completed** (PR #6) |
| **ML-05** | Anomaly Model Evaluation & `vessel_anomaly_v1` Export | Phase 5 | **Completed** (evaluation, PR #12 — [results](docs/03-research/ml-05-evaluation-results.md); export, PR #24 — [contract](docs/03-research/vessel-anomaly-v1-contract.md)) |

### Track B ML-05 Test-Day Evaluation (Single Final Run, 2026-12-04)

Models, thresholds and the B0 grid point were fitted and tuned on the development days only, frozen at commit `9ee56b4` (tag `ml05-freeze-v1`), and then run **once** on the held-out test days 2025-01-14 and 2025-01-22 (commit `f614fc3`). Before reading any test data, the runner reproduced the stage 3 validation scores exactly.

**Primary population:** vessels **not** in the training split; both days pooled; windows where a fault could have been injected (eligible-context windows). That is 23,142 windows, 7,443 positive, from 70 vessels.

| Fault (synthetic, injected) | R1 rules | M1 Isolation Forest | M2 LOF | B0 density noise | Chance (prevalence) |
|---|---|---|---|---|---|
| A1 — reported-speed spike (+20 kt) | **0.920** | 0.894 | 0.694 | 0.444 | 0.392 |
| A2 — position jump (+20 kt implied) | **0.937** | 0.860 | 0.699 | 0.445 | 0.392 |
| B — heading drift (85°) | **0.822** | 0.621 | 0.219 | 0.420 | 0.330 |
| C2 — 60 min gap + 1 NM displacement | **0.763** | 0.558 | 0.722 | 0.150 | 0.087 |

*PR-AUC, mean of 10 seeds; a random scorer gets the prevalence.*

| Hypothesis (ML-03 §8, vessel bootstrap B = 2000, Holm at α = 0.05) | Measured | One-sided 95% lower bound | Verdict |
|---|---|---|---|
| **H-ML1:** F1(R1) − F1(B0) | +0.415 | 0.385 (margin needed: 0.15) | **Supported**, margin met |
| **H-ML2:** PR-AUC(M1) − PR-AUC(R1) | −0.075 | −0.105 | **Not established** (M1 attribution 0.977 meets its own condition) |

**Caveats reported with the result:**
- All faults are synthetic.
- Only two test days from one port.
- Every eligible window came from a Class A transceiver.
- The mandatory negative control still shows a small residual confounding: B0 PR-AUC ÷ prevalence is A1 1.13 [1.06, 1.23] and B 1.27 [1.17, 1.44]. It favours B0, not R1.
- On clean data R1 raises 148 false-alarm incidents per 1,000 vessel-hours (M1: 29), mostly on stationary vessels.
- At the frozen threshold R1 misses most faults smaller than the headline size.

Full tables, sweeps, diagnostics and reproduction steps: [ML-05 Evaluation Results](docs/03-research/ml-05-evaluation-results.md).

### Week 2 Reference Clustering Baseline & Exploratory Visualization

![Week 2 BallTree ST-DBSCAN Exploratory Clustering — Los Angeles / Long Beach](docs/assets/w2-balltree-clustering.png)

> **Figure 1 — Exploratory BallTree ST-DBSCAN Spatial Preview (Pre-Week 3 Research Baseline)**  
> - **Region:** Los Angeles / Long Beach (San Pedro Bay, Lat `[33.5042, 33.8508]`, Lon `[-118.3996, -118.0029]`)  
> - **Data:** Historical NOAA AIS observations from January 1, 2025 (`143,124` canonical pings; `8` `TIMESTAMP_POSITION_CONFLICT` rows excluded by policy -> `143,116` analyzed; `5,000` points rendered in preview)  
> - **Method:** Reference Haversine `BallTree` ST-DBSCAN (`stdbscan-core-first-v1.0`, verified 100% against an independent brute-force oracle on synthetic fixtures and a 1,000-row real LA/LB subset)  
> - **Parameters:** `300 m` spatial radius, `900 s` temporal window, `MinPts 5` (illustrative exploratory configuration)  
> - **Status:** Exploratory clustering, not validated anchorage identification. The `241` discovered spatiotemporal density clusters (`136,276` core, `934` border, `5,906` noise) span berthed/moored vessels, inner harbor basins, offshore holding areas, and dense coastal traffic; formal stay-point extraction and berth polygon exclusion are scheduled for Week 4.

**Recorded Pre-Week 3 Reference Baseline (`balltree_haversine`, commit `3ece859`):**
- **Uninstrumented wall time (`143,116` analyzed rows):** `13.680 s` total (`0.077 s` BallTree build, `13.341 s` batched radius query + exact Haversine/temporal pruning, `0.262 s` deterministic core-first clustering).
- **Instrumented memory check (`tracemalloc`):** `38.014 s` total wall time, `225.83 MB` peak Python heap.
- **Follow-up:** The Uber H3 candidate provider (`H3NeighborhoodProvider`) has since been implemented and verified (W3-01 / W3-01B). It has also been formally benchmarked against BallTree in W3-02: 10 counterbalanced trials per scale give an official BallTree full-scale total of 12.4074 s, against 10.7867 s for H3 r8. See [W3-02 Benchmark Results](docs/03-research/w3-02-benchmark-results.md).

---

## 10. Environment Setup & CLI Usage

### Prerequisites
- Windows 10/11 (or Linux/macOS)
- Git (>= 2.40)
- Python 3.11.9
- `uv` (>= 0.11.0)

### Quickstart Setup
```powershell
# Clone repository
git clone https://github.com/NipunaBhanuka18/Project-AegisMar.git
cd "Project-AegisMar"

# Synchronize virtual environment with locked dependencies
uv sync --locked

# Run test suite and static quality gates (same gates as GitHub Actions CI)
uv run pytest --cov=aegismar --cov-report=term-missing --cov-fail-under=85 -v
uv run ruff check .
uv run ruff format --check .
uv run mypy src tests
```

### AIS Data Ingestion & Reference Clustering CLI
The canonical dataset is v1.1 (`data/processed/lalb_20250101_v1_1/`). Both v1.0 (`lalb_20250101/`) and v1.1 are **immutable**: never pass `--overwrite` to `ingest` for them. Without `--overwrite`, ingestion refuses to replace an existing Parquet or manifest.

```powershell
# Reproduce the canonical v1.1 Parquet from the regional sample (in-memory batch pipeline; 50 kt implied-speed threshold is the default)
uv run aegismar ingest --input data/raw/sample_lalb_20250101.csv --output data/processed/lalb_20250101_v1_1

# Verify file SHA-256 and logical fingerprint (read-only; expect bdde2581... / d8a619f7...)
uv run aegismar fingerprint --input data/processed/lalb_20250101_v1_1/cleaned_ais.parquet

# Run reference Haversine BallTree ST-DBSCAN (--overwrite here only replaces git-ignored experiment outputs)
uv run aegismar cluster --input data/processed/lalb_20250101_v1_1/cleaned_ais.parquet --output experiments/outputs/w2_01_lalb_balltree --eps-spatial-m 300 --eps-temporal-s 900 --min-samples 5 --overwrite

# Run verified H3-accelerated ST-DBSCAN
uv run aegismar cluster --input data/processed/lalb_20250101_v1_1/cleaned_ais.parquet --output experiments/outputs/w3_01_lalb_h3 --provider h3 --h3-resolution 8 --eps-spatial-m 300 --eps-temporal-s 900 --min-samples 5 --overwrite

# Verify bit-for-bit graph and clustering parity between BallTree and H3
uv run aegismar verify-parity --input data/processed/lalb_20250101_v1_1/cleaned_ais.parquet --eps-spatial-m 300 --eps-temporal-s 900 --min-samples 5 --h3-resolution 8

# Run the full W3-02 benchmark (about 38 min on the reference host; see docs/03-research/w3-02-benchmark-results.md)
uv run python experiments/clustering/w3_02_benchmark.py -i data/processed/lalb_20250101_v1_1/cleaned_ais.parquet -o experiments/outputs/w3_02_benchmark_results.json

# Run the full W8-01 benchmark: stages, API and H1 (about 36 min on the primary host; needs the W7-02 artifacts and the anomaly export; see docs/04-development/w8-01-benchmark-results.md)
uv run python experiments/benchmarks/w8_01_benchmark.py --anomalies experiments/outputs/ml05_export/vessel_anomaly_v1_20250101.geojson --overwrite

# W4-01 pure-geometry berth/anchorage clearance check (committed data/reference/ only; no AIS)
uv run python experiments/staypoint/w4_01_geometry_clearance.py

# W4-02 anchorage dwell analytics (read-only on the input; refuses to overwrite without --overwrite)
uv run aegismar anchorages --input data/processed/lalb_20250101_v1_1/cleaned_ais.parquet --output experiments/outputs/w4_02_anchorages
```

### Track B (Anomaly Detection) Experiments
Track B uses two development days, 2025-01-01 (`lalb_20250101_v1_1/`) and 2025-01-08 (`lalb_20250108/`). It also uses two held-out test days, `lalb_20250114_v1_1/` and `lalb_20250122_v1_1/`. Each day is sliced from its NOAA daily extract with `scripts/slice_noaa_bbox.py` and ingested into its own folder; the hashes are in [evidence register §2.2](docs/03-research/evidence-register.md). Every script checks the **test-day firewall** first and refuses the test days.

```powershell
# ML-01 / ML-02: dataset profile and COG-heading drift breakdown (development day)
uv run python experiments/anomaly/ml01_profile_dataset.py --input data/processed/lalb_20250101_v1_1/cleaned_ais.parquet --output experiments/outputs/anomaly/ml01_profile
uv run python experiments/anomaly/ml02_drift_breakdown.py --input data/processed/lalb_20250101_v1_1/cleaned_ais.parquet --output experiments/outputs/anomaly/ml02_drift_breakdown

# ML-04: features and the joint vessel split for both development days (partition SHA-256 7794e245...)
uv run python experiments/anomaly/ml04_extract_features.py --input data/processed/lalb_20250101_v1_1/cleaned_ais.parquet data/processed/lalb_20250108/cleaned_ais.parquet --output experiments/outputs/anomaly/ml04_dev_features

# ML-05: injection eligibility, then stage 3 validation (about 48 min).
# Write stage 3 to a NEW folder: experiments/outputs/anomaly/ml05_validation/ holds the frozen thresholds and models.
uv run python experiments/anomaly/ml05_eligibility_diagnostics.py --input data/processed/lalb_20250101_v1_1/cleaned_ais.parquet data/processed/lalb_20250108/cleaned_ais.parquet --partition experiments/outputs/anomaly/ml04_dev_features/partition.json --output experiments/outputs/anomaly/ml05_eligibility
uv run python -W ignore experiments/anomaly/ml05_validation_run.py --input data/processed/lalb_20250101_v1_1/cleaned_ais.parquet data/processed/lalb_20250108/cleaned_ais.parquet --expected-partition-sha256 7794e245eabc94d7b788e82bfce4fa12b650da57bf05b1c26df95e32d9f4e15a --output experiments/outputs/anomaly/ml05_validation_repro --workers 3

# ML-05 stage 4 rehearsal on a development day (firewall stays closed; uses the frozen artefacts)
uv run python experiments/anomaly/ml05_test_evaluation.py --mode rehearsal --dev-input data/processed/lalb_20250101_v1_1/cleaned_ais.parquet data/processed/lalb_20250108/cleaned_ais.parquet --test-input data/processed/lalb_20250108/cleaned_ais.parquet --output experiments/outputs/anomaly/ml05_rehearsal --smoke

# ML-05 vessel_anomaly_v1 export for 2025-01-01 (needs a clean git tree and a new output folder)
uv run python experiments/anomaly/ml05_export_incidents.py --input data/processed/lalb_20250101_v1_1/cleaned_ais.parquet --dev-input data/processed/lalb_20250101_v1_1/cleaned_ais.parquet data/processed/lalb_20250108/cleaned_ais.parquet --output experiments/outputs/anomaly/ml05_export/<new-folder>

# Serve the export through the W6-01 API (GET /api/v1/anomalies)
uv run aegismar serve --anomalies experiments/outputs/anomaly/ml05_export/<new-folder>/vessel_anomaly_v1.geojson
```

> [!WARNING]
> The single final test-day evaluation (`ml05_test_evaluation.py --mode final --confirm-final-evaluation`) was run once, on 2026-12-04. It must **not** be re-run to produce new results (ML-03 §3.4). The runner refuses to start if any of these hold:
> - the output folder is not empty;
> - the git tree is dirty;
> - frozen files or code have changed;
> - a test-day file differs from its integrity-checked hash.

---

## 11. Research Methodology Overview

1. **Independent Verification Oracle**: A brute-force $O(N^2)$ geodesic distance comparator serves as the ground-truth test oracle in automated unit testing.
2. **Correctness Contract (Option B)**: H3 candidate neighbor sets operate under an empirical correctness contract backed by conservative clearance tables on calibrated resolutions (7, 8, 9) and fail-closed BallTree fallback, verified bit-for-bit against the BallTree reference on the San Pedro Bay research sector ($\text{Recall} = 1.0$). Uncalibrated resolutions require explicit experimental opt-in.
3. **Vessel-Aware Metrics**: Anchorage utilization and dwell times are computed per unique vessel (`MMSI`), avoiding raw ping density bias.
4. **Leakage-Free Anomaly Evaluation**: Trajectory anomaly detectors are fitted and tuned on a vessel-disjoint split of two development days (2025-01-01, 2025-01-08) and evaluated once on two separate held-out days (2025-01-14, 2025-01-22) with documented synthetic perturbations, per the frozen [ML-03 protocol](docs/03-research/ml-03-evaluation-protocol.md).
5. **Freeze Before Testing**:
   - Thresholds and models were chosen on development data only and frozen in a tagged commit (`ml05-freeze-v1`).
   - The test-day runner checks those artefacts and the scoring code by SHA-256, and runs only once.
   - Every result is reported with its chance level (prevalence) and a vessel-level bootstrap interval.
   - A mandatory negative control checks for confounding.
   - Negative results (H-ML2) are reported with the same prominence as positive ones.

---

## 12. Documentation Index

The repository maintains comprehensive, verified technical documentation:

- **Executive & Onboarding Guides**:
  - **[START HERE Onboarding Guide](docs/START-HERE.md)** *(Start here for architecture, evidence, and reproduction)*
  - [ML Research Collaborator Onboarding Guide](docs/05-guides/ml-research-onboarding.md)
  - [Installation & Environment Setup Guide](docs/05-guides/installation.md)
  - [Contributing Guidelines & Quality Standards](CONTRIBUTING.md)
- **Project Definition & Governance**:
  - [Project Vision](docs/01-project/vision.md)
  - [Business Requirements Specification (BRS Draft v2.1)](docs/01-project/brs.md)
  - [Software Requirements Specification (SRS Draft v2.1)](docs/01-project/srs.md)
  - [Scope & Boundary Definition](docs/01-project/scope.md)
  - [Eight-Week Roadmap](docs/01-project/roadmap.md)
  - [Collaborative Research & Engineering Plan](docs/01-project/collaboration-plan.md)
- **Architecture & Technical Decisions**:
  - [System Architecture](docs/02-architecture/system-architecture.md)
  - [Architecture Decision Register (ADRs 001–012)](docs/02-architecture/decisions/README.md)
  - [ADR-012: Stay-Point Extraction & Berth/Anchorage Geometry](docs/02-architecture/decisions/ADR-012-staypoint-extraction-and-berth-anchorage-geometry.md) and [Reference Geometry Manifest](data/reference/README.md)
- **Research, Evidence & Evaluation**:
  - [Research Evidence Register](docs/03-research/evidence-register.md) *(Claims verification matrix)*
  - [Research Plan & Hypotheses](docs/03-research/research-plan.md)
  - [ML Research Proposal: Vessel Behavior Anomaly Detection](docs/03-research/vessel-behavior-ml.md)
  - [ML-02 Vessel Trajectory Feature Specification (v1.0)](docs/03-research/ml-02-feature-spec.md)
  - [ML-01 Literature Review](docs/03-research/ml-01-literature-review.md)
  - [ML-03 Track B Evaluation Protocol (v1.2)](docs/03-research/ml-03-evaluation-protocol.md) and [ML-05 Evaluation Results](docs/03-research/ml-05-evaluation-results.md)
  - [`vessel_anomaly_v1` Output Contract](docs/03-research/vessel-anomaly-v1-contract.md) *(agreed Track B → Track A incident GeoJSON)*
  - [Scientific Evaluation Protocol](docs/03-research/evaluation-protocol.md)
  - [W3-02 Benchmark Protocol](docs/03-research/w3-02-benchmark-protocol.md) and [W3-02 Benchmark Results](docs/03-research/w3-02-benchmark-results.md)
  - [Dataset Management & Quality Protocol](docs/03-research/datasets.md)
- **Development & Verification**:
  - [Milestone Schedule & Tracking](docs/04-development/milestones.md)
  - [Development Log](docs/04-development/development-log.md)
  - [Testing & Quality Assurance Strategy](docs/04-development/testing-strategy.md)
- **Release History**:
  - [Project Changelog](CHANGELOG.md)

---

## 13. Scope Exclusions & Known Limitations

To ensure successful delivery within the 8-week developer capacity, the following features are strictly out-of-scope for the MVP:
- **No Real-Time Streaming or Replay**: Real-time NMEA stream ingestion or playback servers are excluded.
- **No Complex Distributed Infrastructure**: No PostgreSQL/PostGIS, Apache Kafka, Kubernetes, or microservices.
- **No Authentication / Authorization**: The MVP is designed strictly as a localhost single-user tool.
- **No Unverifiable Dark-Vessel Guarantees**: AIS signal gaps are flagged as reception or transponder gaps; no unverified claims of intentional deactivation, hostile intent, or sanction evasion will be made.
- **Anomaly Results Cover Injected Faults Only**: The ML-05 evaluation measures detection of synthetic perturbations in real tracks (two test days, one port, Class A transceivers). The public AIS data has no labelled real incidents, so detection of real maritime anomalies is not claimed. The exported `vessel_anomaly_v1` incidents are R1 alerts on a development day: their scores are relative indices, not probabilities, and most are on stationary vessels.

---

<a id="license-and-attribution"></a>
## 14. License & Attribution

- **License**: Pending formal selection. All rights currently reserved.
- **Research Team & Track Leadership**:
  - **Project Lead & Geospatial Clustering Track**: NipunaBhanuka18
  - **ML Research Collaborator & Vessel Behavior ML Track Lead**: Kishakya
- **Academic Context**: Undergraduate AI Research & Software Engineering Capstone Collaboration.

