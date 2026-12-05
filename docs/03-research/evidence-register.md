# Research Evidence Register & Verification Matrix

> **Project AegisMar: Explainable Maritime Traffic Intelligence & Vessel Behavior Anomaly Detection Platform**  
> **Document Version:** 1.5  
> **Lifecycle Status:** Active Evidence Baseline  
> **Maintained By:** NipunaBhanuka18 (Project Lead) & Kishakya (Track B Lead)  
> **Last Reconciled:** 2026-12-05 (`CLM-ANO-09` added: `vessel_anomaly_v1` export validated by producer and consumer). 2026-12-04 (Track B ML-05 test-day evaluation: `CLM-ANO-01` resolved, `CLM-ANO-06` to `CLM-ANO-08` added, §2.2 Track B evaluation datasets; W4-01, W3-02 and v1.1 reconciliation unchanged)  

---

## 1. Purpose and Evidentiary Standard

This document establishes the official **Research Evidence Register** for Project AegisMar. To maintain absolute academic and scientific integrity, every technical claim, benchmark measurement, algorithmic property, and empirical observation in the project must be traceable to concrete, auditable evidence.

### Evidence Classification Hierarchy
Every claim in this register is categorized under one of six strict evidentiary categories:
1. **Implemented and Code-Inspected**: Verified by manual code review and static analysis of production source files in `src/`.
2. **Tested by Automated Checks**: Formally verified by deterministic unit tests or oracle tests in `tests/` (executed and verified locally via `uv run pytest`).
3. **Experimentally Observed**: Directly measured in an executed experiment with logged JSON artifacts and execution parameters.
4. **Independently Reproduced**: Re-executed and verified independently across separate environments or repeated runs.
5. **Reported by Development Assistant**: Recorded in historical completion reports but not yet independently re-measured in multi-trial runs.
6. **Planned or Hypothesized**: Theoretical expectations, research hypotheses (H1, H2), or planned capabilities not yet implemented.

### Claim Accounting & Evidentiary Category Totals

The register currently tracks **28 formal claims** classified across the evidentiary hierarchy:

| Evidentiary Category | Claim Count | Active Claim Identifiers |
|---|---|---|
| **1. Implemented and Code-Inspected** | 0 | *(Baseline modules covered under Category 2 checks)* |
| **2. Tested by Automated Checks** | 14 | `CLM-ING-01`, `CLM-ING-02`, `CLM-ING-03`, `CLM-ING-04`, `CLM-ING-05`, `CLM-SPA-01`, `CLM-SPA-02`, `CLM-CLU-01`, `CLM-CLU-02`, `CLM-CLU-03`, `CLM-CLU-06`, `CLM-STY-01`, `CLM-ANO-05`, `CLM-ANO-08` |
| **3. Experimentally Observed** | 12 | `CLM-ING-06`, `CLM-ING-08`, `CLM-CLU-04`, `CLM-CLU-07`, `CLM-STY-02`, `CLM-ANO-01`, `CLM-ANO-02`, `CLM-ANO-03`, `CLM-ANO-04`, `CLM-ANO-06`, `CLM-ANO-07`, `CLM-ANO-09` |
| **4. Independently Reproduced** | 1 | `CLM-ING-07` |
| **5. Reported by Development Assistant** | 1 | `CLM-CLU-05` |
| **6. Planned or Hypothesized** | 0 | *(none; `CLM-ANO-01` was resolved by the ML-05 test-day evaluation on 2026-12-04)* |
| **Total Tracked Claims** | **28** | |

> [!CAUTION]
> **Scientific Integrity Guardrails**:
> - Passing automated unit tests verify software correctness against defined mathematical assertions; they do **not** prove operational maritime domain validity.
> - Code coverage percentages (e.g. 95%) measure line execution in tests; they do **not** measure model accuracy or detection precision.
> - A single performance run is an initial exploratory observation; it is **not** a statistically generalized multi-trial benchmark.
> - Density clusters discovered by ST-DBSCAN are raw spatiotemporal groupings; they are **not** validated commercial anchorages.
> - Local experiment output files (`experiments/outputs/*`) are intentionally excluded from Git tracking by `.gitignore` to keep the repository lightweight. This document specifies exact commands to reproduce any local artifact.

---

## 2. Dataset Accounting & Provenance Reconciliation

Before evaluating algorithmic claims, the data pipeline accounting from raw bytes to cluster assignments is reconciled below:

```text
  Raw Source Extract (sample_lalb_20250101.csv)
  └─ 143,156 raw CSV rows (362 unique MMSIs)
       │
       ▼ [Ingestion Pipeline: aegismar ingest]
       ├─ Exact Duplicates Dropped:           32 rows
       ├─ Hard-Invalid Coordinates Dropped:    0 rows
       ├─ Timestamp Conflicts Flagged:         8 rows (TIMESTAMP_POSITION_CONFLICT, preserved)
       └─ Teleportation Speeds Flagged:       18 rows (IMPLIED_SPEED_VIOLATION, preserved)
       │
  Cleaned Canonical Dataset (cleaned_ais.parquet, zstd-compressed)
  └─ 143,124 output rows (362 unique MMSIs, 19 canonical columns)
       │
       ▼ [Clustering Quality Filter Policy: QualityFilterPolicy(exclude_timestamp_conflicts=True)]
       ├─ Excluded Rows:                       8 rows (TIMESTAMP_POSITION_CONFLICT excluded)
       │
  Filtered Clustering Input (ClusteringInputDataset)
  └─ 143,116 analyzed observations
       │
       ▼ [BallTree ST-DBSCAN: eps_spatial=300m, eps_temporal=900s, MinPts=5]
       ├─ Core Points:                   136,276 observations (95.22%)
       ├─ Border Points:                     934 observations ( 0.65%)
       ├─ Noise Points:                    5,906 observations ( 4.13%)
       ├─ Accounting Verification:       136,276 + 934 + 5,906 = 143,116 (Exact 100% Match)
       └─ Discovered Density Clusters:       241 exploratory clusters (spanning berths, anchorages, and channels)
            │
            ▼ [Static Map Preview Export: clusters_preview.geojson]
            └─ Visualized Preview Subset:  5,000 observations (subsampled strictly for map rendering responsiveness)
```

### 2.1 Canonical Dataset Versions (reconciled 2026-11-25)

Two cleaned versions of the 2025-01-01 LA/LB dataset exist. They are identified by file SHA-256 **and** by the
writer-independent logical content fingerprint (`aegismar-logical-v1`, ADR-011), never by path alone.

| Version | Status | Path convention | File SHA-256 | Logical fingerprint | Produced by | Used by |
|---|---|---|---|---|---|---|
| **v1.0** | Historical, immutable | `data/processed/lalb_20250101/` | `4a7ca719dc2a3d9959cc4166edff773ca09156d8d914e54d0ab5f851ece5e88b` | `570b0fb09182720fc476b4b712c0d599bed3ed34491aad4946719fab965a1473` | `aegismar ingest` at `1b573ad` (W1-02B, before the W2-01 cleaner hardening) | W2-01 clustering baseline and W3-01/W3-01B H3 parity (`CLM-CLU-04`, `CLM-CLU-06`) |
| **v1.1** | **Canonical** for Track A (from W3-02) and Track B | `data/processed/lalb_20250101_v1_1/` | `bdde2581302270a9e2c99a1a7aa1819a0bd1a24fbf6384458cfd8a81229eaf48` | `d8a619f7d27314ae8418eff5da8e1c5c96004d038c2fce8f5ee868ed90fec2cf` | `aegismar ingest` at current `main` (W2-01 hardened cleaner) | W3-02 benchmark; Track B ML-01 to ML-05 |

- **Difference:** exactly 12 rows, only in the derived columns `prev_source_row`, `elapsed_seconds`, `distance_nm`
  and `implied_speed_knots` (`CLM-ING-08`). All positions, timestamps, kinematic fields and quality flags are identical.
- **Clustering equivalence:** after the default `QualityFilterPolicy`, both versions give bit-identical clustering inputs
  (143,116 rows), so the W2-01 and W3-01/W3-01B clustering and parity results apply unchanged to v1.1.
- **Track B must use v1.1:** ML-02 §4.2 relies on conflict rows having null predecessor pointers, which only v1.1 provides.
- **Workstation note:** on the Track B workstation, `data/processed/lalb_20250101/` was regenerated on 2026-11-23 (before
  the `_v1_1` path convention) and therefore holds v1.1 bytes. Always confirm a local file with `aegismar fingerprint`.
- **Reproduce:** `uv run python scripts/slice_noaa_bbox.py data/raw/ais-2025-01-01.csv.zst data/raw/sample_lalb_20250101.csv --lat 33.5 33.9 --lon -118.4 -118.0`,
  then `uv run aegismar ingest -i data/raw/sample_lalb_20250101.csv -o data/processed/lalb_20250101_v1_1`,
  then `uv run aegismar fingerprint -i data/processed/lalb_20250101_v1_1/cleaned_ais.parquet`.

### 2.2 Track B Evaluation Datasets (reconciled 2026-12-04)

Track B (ML-03 v1.2) uses two development days and two held-out test days. All were sliced with
`scripts/slice_noaa_bbox.py` (same bounding box) and ingested with `aegismar ingest` from a clean tree
(`git_dirty=false` in each `manifest.json`), each into its own folder.

| Day | Role (ML-03) | Path | Rows (sample → cleaned) | File SHA-256 | Logical fingerprint | Ingested at |
|---|---|---|---|---|---|---|
| 2025-01-01 | D0, development | `data/processed/lalb_20250101_v1_1/` | 143,156 → 143,124 | `bdde2581302270a9e2c99a1a7aa1819a0bd1a24fbf6384458cfd8a81229eaf48` | `d8a619f7d27314ae8418eff5da8e1c5c96004d038c2fce8f5ee868ed90fec2cf` | §2.1 (canonical v1.1) |
| 2025-01-08 | D0B, development (v1.1 D15) | `data/processed/lalb_20250108/` | 124,510 → 124,485 | `cef1c933b0ba46bc45635be7da9e955bc0dcbc0f44ab60723769982afad40d6b` | `ef80646a00abb168feede1de19a5d3f20e1e341a7aaaf74438040394a7ca9d48` | `c468fd1` |
| 2025-01-14 | T1, held-out test | `data/processed/lalb_20250114_v1_1/` | 121,778 → 121,742 | `5b13767f2a48b4fdff76179049375611cf42a17ce24e8294579a01a7718b42f2` | `a676967f553c8be2c3baee84a2db4cf4344f5f48494cacf7c830e6c064742cc5` | `384a6f8` |
| 2025-01-22 | T2, held-out test | `data/processed/lalb_20250122_v1_1/` | 119,803 → 119,750 | `44d5eda18a64af873c13053df383fb806349e34aecc77abfc0dc4afafae816c5` | `0ac51047957cd279f2f2d31b3d855299c6e7615a4baf78a656feaa2db44776f3` | `384a6f8` |

- **Test-day firewall:** T1/T2 were first ingested on 2026-11-23 (folders without `_v1_1`, older manifest
  without provenance fields) and only integrity-checked. On 2026-12-04 they were re-ingested into the `_v1_1`
  folders to record full provenance; the Parquet bytes are identical to the 2026-11-23 files. No test-day
  feature or score was computed before the single final evaluation (`CLM-ANO-01`).
- **DEV split:** joint MMSI-grouped stratified 70/30 split of D0 ∪ D0B (seed 42): 334 DEV-train / 145 DEV-val
  vessels, partition SHA-256 `7794e245eabc94d7b788e82bfce4fa12b650da57bf05b1c26df95e32d9f4e15a`.

---

## 3. Evidence Register Matrix

| Claim ID | Category | Claim Statement | Dataset & Target | Version / Config | Evidence Artifact / Code | Verification Status | Known Limitations |
|---|---|---|---|---|---|---|---|
| **CLM-ING-01** | Tested by Automated Checks | Dual schema adapter parses both NOAA 2025 (`snake_case`) and legacy (`PascalCase`) CSV formats, standardizing to 19 canonical columns. | Synthetic fixtures | `v0.1.0.dev1` | `src/aegismar/ingestion/schema.py`<br>`tests/unit/test_ingestion.py` (`test_01`, `test_02`) | **Verified** (Tests pass) | Schema must contain required fields (`mmsi`, `timestamp_utc`, `latitude`, `longitude`). |
| **CLM-ING-02** | Tested by Automated Checks | Ambiguous headers and duplicate raw columns mapping to the same canonical target are strictly rejected via `SchemaAdapterError`. | Synthetic fixtures | `v0.1.0.dev1` | `src/aegismar/ingestion/schema.py`<br>`tests/unit/test_ingestion.py` (`test_20`) | **Verified** (Tests pass) | Custom unmapped headers are ignored. |
| **CLM-ING-03** | Tested by Automated Checks | MMSI sanitation accepts only valid integer-format identifiers, zero-padding to 9 characters, and strictly rejects malformed decimals/floats. | Synthetic fixtures | `v0.1.0.dev1` | `src/aegismar/ingestion/cleaner.py`<br>`tests/unit/test_ingestion.py` (`test_04`, `test_05`, `test_17`) | **Verified** (Tests pass) | Rejects non-conforming test IDs. |
| **CLM-ING-04** | Tested by Automated Checks | International sentinels (`SOG 102.3`, `COG 360.0`, `HDG 511`, `Status 15`) and 2025 nulls are coerced to explicit typed nulls without dropping coordinates. | Synthetic fixtures | `v0.1.0.dev1` | `src/aegismar/ingestion/cleaner.py`<br>`tests/unit/test_ingestion.py` (`test_06`) | **Verified** (Tests pass) | Null values must be handled by downstream consumers. |
| **CLM-ING-05** | Tested by Automated Checks | Exact duplicate rows are consolidated (`EXACT_DUPLICATE`), while same-timestamp differing positions are preserved with `TIMESTAMP_POSITION_CONFLICT` and zero fictitious movement. | Synthetic fixtures | `v0.1.0.dev1` | `src/aegismar/ingestion/cleaner.py`<br>`tests/unit/test_ingestion.py` (`test_09`, `test_10`, `test_18`, `test_19`) | **Verified** (Tests pass) | Preserves conflicts for analytical inspection. |
| **CLM-ING-06** | Experimentally Observed | Ingestion of real San Pedro Bay sample converts 143,156 input records into 143,124 output rows in 7.19 s (~19,900 rec/s), identifying 362 vessels, 32 duplicates, and 18 speed violations ($>50\text{ kt}$). | `sample_lalb_20250101.csv`<br>(SHA-256: `42e4f766...`) | Commit `1b573ad`<br>(hardened `3ece859`) | `data/processed/lalb_20250101/manifest.json`<br>`data/processed/lalb_20250101/cleaned_ais.parquet` | **Verified on Local Disk** (Manifest confirmed) | In-memory batch ingestion; requires host RAM proportional to CSV size. |
| **CLM-ING-07** | Independently Reproduced | Both cleaned-dataset versions are byte-for-byte reproducible on a second workstation: ingestion at `1b573ad` reproduces v1.0 (`4a7ca719...`), ingestion at current `main` reproduces v1.1 (`bdde2581...`), and `scripts/slice_noaa_bbox.py` reproduces the regional sample (`42e4f766...`) from the NOAA extract. | `ais-2025-01-01.csv.zst` (SHA-256 `36c07f4a...`) → `sample_lalb_20250101.csv` | Commits `1b573ad`, `95b7e50`, `c468fd1` | `scripts/slice_noaa_bbox.py`; `aegismar ingest`; `aegismar fingerprint`; development log 2026-11-25 | **Verified** (identical file SHA-256 on two workstations) | Byte identity depends on the PyArrow writer (26.0.1); the logical fingerprint is the writer-independent identity (ADR-011). |
| **CLM-ING-08** | Experimentally Observed | v1.0 and v1.1 differ in exactly 12 rows of the derived columns `prev_source_row`, `elapsed_seconds`, `distance_nm`, `implied_speed_knots`: the 8 `TIMESTAMP_POSITION_CONFLICT` rows (v1.0 fictitious links, v1.1 null) and the 4 following rows (re-linked to the last unambiguous observation). After the default quality filter both yield bit-identical clustering inputs (143,116 rows: source rows, MMSIs, timestamps, latitudes, longitudes). | v1.0 vs v1.1 `cleaned_ais.parquet` | `QualityFilterPolicy()` default | Row-level diff and `load_clustering_dataset_from_parquet` comparison (2026-11-25) | **Verified** (executed comparison) | Equivalence covers clustering inputs only; Track B features use the derived columns and require v1.1. |
| **CLM-SPA-01** | Tested by Automated Checks | Haversine distance implementation computes exact spherical great-circle distances across standard coordinates, high latitudes, and anti-meridian dateline crossings ($\pm 180^\circ$). | Synthetic & extreme coordinates | `v0.1.0.dev1` | `src/aegismar/spatial/haversine.py`<br>`tests/unit/test_st_dbscan.py` (`test_10`, `test_11`) | **Verified** (Tests pass) | Assumes spherical Earth ($R=6{,}371{,}008.8\text{ m}$); max ~0.5% deviation from WGS 84 ellipsoid. |
| **CLM-SPA-02** | Tested by Automated Checks | Independent $O(N^2)$ brute-force test oracle calculates exact scalar Haversine distances independently of scikit-learn, with an automated $N \le 5{,}000$ safety cap. | Synthetic fixtures | `v0.1.0.dev1` | `src/aegismar/spatial/oracle.py`<br>`tests/unit/test_oracle.py` (7 tests) | **Verified** (Tests pass) | Capped at $N \le 5{,}000$ to prevent quadratic execution lockup. |
| **CLM-CLU-01** | Tested by Automated Checks | `BallTreeNeighborhoodProvider` matches brute-force oracle neighbor sets 100% across randomized datasets, extreme boundaries, and a 1,000-row real LA/LB subset. | Randomized & real 1k subset | `v0.1.0.dev1` | `src/aegismar/clustering/balltree_neighbors.py`<br>`tests/unit/test_oracle.py` (`test_12`, `test_oracle_matches_balltree...`) | **Verified** (Tests pass) | Tests neighborhood candidate retrieval; does not measure traffic semantics. |
| **CLM-CLU-02** | Tested by Automated Checks | Core-first ST-DBSCAN (`stdbscan-core-first-v1.0`) produces identical cluster assignments regardless of input row permutation (input permutation invariance on tested runtime). | Synthetic permutation fixtures | Policy `v1.0` | `src/aegismar/clustering/st_dbscan.py`<br>`tests/unit/test_st_dbscan.py` (`test_13`) | **Verified** (Tests pass) | Requires canonical sorting pass prior to clustering; verified deterministic within tested Python runtime. |
| **CLM-CLU-03** | Tested by Automated Checks | Non-core points reachable from multiple core components are deterministically attached to the nearest core component via lexicographical tie-breaker tuple `(dist, |dt|, cluster_id, core_idx)`. | Multi-core boundary fixtures | Policy `v1.0` | `src/aegismar/clustering/st_dbscan.py`<br>`tests/unit/test_st_dbscan.py` (`test_09`) | **Verified** (Tests pass) | Tie-breaking is geometric and temporal; not hydrodynamic. |
| **CLM-CLU-04** | Experimentally Observed | Exploratory BallTree ST-DBSCAN run on 143,116 analyzed LA/LB rows partitions observations into 241 spatiotemporal density clusters (136,276 core, 934 border, 5,906 noise). | `cleaned_ais.parquet` historical v1.0<br>(SHA-256: `4a7ca719...`; clustering inputs identical to canonical v1.1, §2.1) | $\varepsilon_s=300\text{m}$, $\Delta T=900\text{s}$, $\text{MinPts}=5$ | `experiments/outputs/w2_01_lalb_balltree/clustering_summary.json` | **Verified on Local Disk** (Summary JSON verified) | Clusters represent raw density groups; they are **NOT** 241 confirmed anchorages. |
| **CLM-CLU-05** | Reported by Development Assistant | Exploratory BallTree ST-DBSCAN recorded 13.680 s uninstrumented wall time (0.077 s build, 13.341 s query, 0.262 s clustering) in development log; instrumented run recorded 38.014 s wall time with 225.83 MB peak heap in summary JSON. | `cleaned_ais.parquet` | Commit `3ece859` | `experiments/outputs/w2_01_lalb_balltree/clustering_summary.json`<br>`docs/04-development/development-log.md` | **Recorded in Log; Not Multi-Trial Benchmark** | Measured on a single workstation run; uninstrumented timing reported in dev log, instrumented timing in summary JSON; not a multi-trial benchmark. |
| **CLM-CLU-06** | Tested by Automated Checks | Uber H3 candidate generation with empirical clearance lower bounds on calibrated resolutions (7, 8, 9), exact Haversine/temporal pruning, and fail-closed BallTree fallback for unsupported or anomalous configurations (Option B) achieves 100% recall (0 missing neighbors) against the brute-force oracle across 32 unit test fixture categories and 100% bit-for-bit CSR graph parity (13,188,256 / 13,188,256 edges, identical `indptr` and `indices`) against the BallTree reference on 143,116 real LA/LB observations (`cleaned_ais.parquet` historical v1.0, SHA-256: `4a7ca719...`, verified via `aegismar verify-parity`; clustering inputs bit-identical to canonical v1.1, §2.1). | Synthetic fixtures & `cleaned_ais.parquet` | Calibrated Res 7–9, Option B | `src/aegismar/clustering/h3_neighbors.py`<br>`tests/unit/test_h3_neighbors.py` (32 fixtures)<br>`experiments/outputs/w3_01_lalb_h3/clustering_summary.json` | **Verified** (Automated checks & real LA/LB parity pass) | Proves neighborhood candidate completeness and clustering equivalence under Option B contract on calibrated domain; formal comparative speedup benchmarking belongs to W3-02 ($H_{1,A}$). |
| **CLM-CLU-07** | Experimentally Observed | W3-02 multi-trial benchmark (1 warm-up + 10 counterbalanced paired trials per block and scale, `detailed_timing=False`): H3 at resolutions 7, 8 and 9 reproduces BallTree exactly at 10k / 50k / 100k / full (143,116 rows). Every check gives an exact CSR graph match, recall = precision = ARI = 1.0, 13,188,256 directed edges at full scale and 0 fallbacks; the 2,000-row brute-force oracle check also passes. H3 r8 total-time speedup (BallTree / H3, ratio of means): 0.773× (10k), 0.908× (50k), 1.004× (100k; per-trial 95% CI [0.994, 1.014]) and **1.150×** at full scale (12.4074 s vs 10.7867 s; paired saving 1.6206 s [1.4917, 1.7496]; index + graph per-trial speedup 1.1543× [1.1411, 1.1676]). r7 (0.842×) and r9 (0.911×) remain slower than BallTree at full scale. Full-scale `tracemalloc` peak: BallTree 225.8 MiB, H3 r8 233.8 MiB. | Canonical v1.1 `cleaned_ais.parquet` (SHA-256 `bdde2581...`, fingerprint `d8a619f7...`) | Commit `379ec16` (`git_dirty=false`); 300 m / 900 s / MinPts 5; h3 4.5.1, scikit-learn 1.9.1, numpy 2.4.6 | [w3-02-benchmark-protocol.md](w3-02-benchmark-protocol.md); [w3-02-benchmark-results.md](w3-02-benchmark-results.md); `experiments/outputs/w3_02_benchmark_results.json` | **Verified on Local Disk** (result JSON `status = "completed"`, all parity and trial-integrity checks passed) | Single host (Windows, AMD, 16 logical CPUs), single dataset and parameter set; descriptive 95% t-intervals only; chronological prefixes; `tracemalloc` excludes native memory and RSS is not measured; 500k scale deferred. |
| **CLM-STY-01** | Tested by Automated Checks | The W4-01 pure Python/NumPy stay-point stack (even-odd point-in-polygon with holes and closed-set boundaries; spherical point-to-segment distance; layered 2025-01-01 anchorage classifier with ADR-012 ranks, explosives overlay/fallback and deep-draft flags; berth exclusion with `BERTHED` precedence; per-vessel anchor-containment extractor) and the narrow `data/reference/` allowlist / 500 KB size / Decision 1.5 metadata repository guard pass all 150 new unit tests (64 + 22 + 64). Full suite: 333 passed, 96.89% line coverage. **Claim (a) only:** every stay-point centroid within `berth_buffer_m` of the *supplied* berth geometry is deterministically classified `BERTHED` and excluded from anchorage candidates (100%). | Synthetic fixtures; committed `data/reference/` artifacts (pure geometry, zero AIS) | ADR-012 defaults (`berth_buffer_m = 75`, `max_gap_s = 900`, 500 m / 1800 s / 1.0 kt / 3 points) | `src/aegismar/staypoint/`<br>`tests/unit/test_staypoint_geometry.py`, `tests/unit/test_reference_geometry.py`, `tests/unit/test_staypoint_extractor.py` | **Verified** (Tests pass, 2026-12-03) | Software correctness against the supplied geometry only. It is **not** evidence of real-world berth completeness (ADR-012 Claim (b): 2014 POLA lines, current-vintage ENC, weaker Long Beach coverage), which is audited post-hoc and never tuned. Spherical model (<= ~0.5% vs WGS84). |
| **CLM-STY-02** | Experimentally Observed | A reproducible pure-geometry spherical clearance check on the committed reference artifacts (`lalb_anchorages_20250101.geojson`, 151,918 B, 22 features; `lalb_berth_infrastructure.geojson`, 407,312 B, 723 features including 164 spherical `SLCONS` pier/wharf lines) finds minimum berth-to-anchorage distances of **E 98.1 m**, **B 234.1 m** and **B-1 232.9 m**; every other commercial, deep-draft, explosives and naval zone is >= 646.2 m. No commercial anchorage overlaps a berth buffer at 25 / 50 / 75 m, and berth contact (0 m) occurs only in N (berth B 29) and A-2 Parts 1–2 (B 255, B 270). | Committed `data/reference/` artifacts (SHA-256 `7e455a15...`, `fdce702f...`); **zero AIS** | Anchorage edges densified to <= 10 m plus exact berth-vertex-to-edge distances; spherical engine, no `shapely`/`pyproj` | `experiments/staypoint/w4_01_geometry_clearance.py` (exit 0, assertions passed) | **Verified** (executed 2026-12-03) | Geometry only; says nothing about vessel behaviour. Differs from the pre-ADR UTM 11N figures by E -0.2 m, B-1 -0.4 m, B +0.6 m (sphere vs projection). P, Q and E-1 clearances are reported by the script but carry no ADR claim. |
| **CLM-ANO-01** | Experimentally Observed | **H-ML1 supported** ($H_{2,A}$): on synthetic perturbations injected into vessels **not** in DEV-train on the held-out test days, the kinematic rule scorer R1 achieves a higher $F_1$ than the ST-DBSCAN density-noise baseline B0 by **0.415** (one-sided 95% vessel-bootstrap lower bound **0.385**, $p = 0.0005$, Holm-adjusted rejection), so the pre-registered ≥ 15 pp margin is met. R1 also ranks first by PR-AUC on all four headline faults (A1 0.920, A2 0.937, B 0.822, C2 0.763 vs B0 0.444 / 0.445 / 0.420 / 0.150). | T1 2025-01-14 (`5b13767f...`) and T2 2025-01-22 (`44d5eda1...`), §2.2; primary population: 23,142 eligible-context windows, 7,443 positive, 70 vessels | ML-03 v1.2; models and thresholds frozen at `9ee56b4` (tag `ml05-freeze-v1`); runner `f614fc3` (`git_dirty=false`); B = 2000, seed 42 | [ml-05-evaluation-results.md](ml-05-evaluation-results.md); `experiments/anomaly/ml05_test_evaluation.py` → `experiments/outputs/anomaly/ml05_test_final/metrics.json` | **Verified on Local Disk** (single final evaluation, 2026-12-04; frozen-pipeline reproduction check passed) | Synthetic faults only; two test days, one port; Class A transceivers only (no Class B window was eligible); a residual confounding remains (B0 negative-control ratio A1 1.13 [1.06, 1.23], B 1.27 [1.17, 1.44]), which favours B0, not R1. |
| **CLM-ANO-02** | Experimentally Observed | On the canonical development day, reporting cadence is coarse: the most common intervals are 180 s (26,305 pairs) and 70 s (15,020 pairs), with a median of 70 s when the preceding ping is moving (SOG ≥ 1.5 kt). 90.0% of SOG values are < 0.5 kt; 135 of 362 vessels ever reach SOG ≥ 1.5 kt; heading is present in 63.0% of Class A and 8.8% of Class B rows. | v1.1 (`bdde2581...`) | ML-01 profile | `experiments/anomaly/ml01_profile_dataset.py` → `experiments/outputs/anomaly/ml01_profile/profile.json` | **Verified on Local Disk** | Single day (a public holiday); descriptive only. |
| **CLM-ANO-03** | Experimentally Observed | Two feed-wide reception silences (no observation from any vessel) occur on 2025-01-01, 03:07:37–03:20:25 and 12:06:09–12:18:20 UTC, spanned by 557 of the 1,579 vessel reporting gaps > 600 s. | v1.1 | Silence > 60 s, merge ≤ 180 s (ML-02 G6/G7) | `ml01_profile_dataset.py`; `aegismar.anomaly.features.detect_outage_windows`; `tests/unit/test_anomaly.py` (real-data check) | **Verified** | Property of the receiver network on this day; cause not established. |
| **CLM-ANO-04** | Experimentally Observed | Of 429 COG–heading disparities > 45° at SOG ≥ 1.5 kt, 342 are near-reversals (> 135°; 29 vessels, 281 rows from tug/towing vessels) and 87 are lateral drift (45–135°; 20 vessels). | v1.1 | SOG guard 1.5 kt | `experiments/anomaly/ml02_drift_breakdown.py` | **Verified on Local Disk** | The physical cause of the reversals is not established from AIS alone. |
| **CLM-ANO-05** | Tested by Automated Checks | The ML-04 feature extractor implements ML-02 v1.0 (angular wrapping, dead reckoning, rate guards, conflict-row skipping, outage-aware gaps, segment-bounded windows, permutation invariance, no cross-vessel leakage), and the test-day firewall refuses held-out days using Parquet metadata only. | Synthetic fixtures (plus a real-data outage/segment check when data is present) | ML-02 v1.0 / ML-03 v1.0 | `src/aegismar/anomaly/`; `tests/unit/test_anomaly.py` (34 tests at ML-04; 62 after ML-05, see `CLM-ANO-08`) | **Verified** (Tests pass) | Software correctness only; says nothing about detection performance. |
| **CLM-ANO-06** | Experimentally Observed | **H-ML2 not established:** Isolation Forest (M1) does **not** achieve a higher PR-AUC than R1 on the same test population: ΔPR-AUC (M1 − R1) = **−0.075** (one-sided 95% lower bound −0.105, $p \approx 1.0$, Holm: H₀ kept). M1's attribution accuracy (0.977, lower bound 0.958) meets the ≥ 0.90 condition, but the ranking condition fails. | Same as `CLM-ANO-01` | Same as `CLM-ANO-01` | [ml-05-evaluation-results.md](ml-05-evaluation-results.md) §0, §3; `ml05_test_final/metrics.json` | **Verified on Local Disk** (single final evaluation, 2026-12-04) | A non-rejection is "not established", not proof of no difference (ML-03 §8); the point estimate favours R1. Attribution uses R1's primary factor for every method. |
| **CLM-ANO-07** | Experimentally Observed | On the **unperturbed** test days, at the frozen thresholds, R1 raises **148.4** false-alarm incidents per 1,000 vessel-hours on primary vessels (823 incidents over 5,544 vessel-hours), versus M1 29.4, M2 49.2 and B0 46.4; **92%** of R1's flagged windows (2,037 of 2,218) are stationary vessels. At the frozen threshold R1 detects nearly all headline-size faults but few sub-headline ones (e.g. A1 5–15 kt: 28–35 of 317 injections; B 30–60°: 7 of 206). | Same test days, all windows (ML-03 §6.4) | Same as `CLM-ANO-01` | [ml-05-evaluation-results.md](ml-05-evaluation-results.md) §7, §8 | **Verified on Local Disk** | Incidents = overlapping flagged windows of a vessel merged; the cause of stationary alerts (likely position jitter at berth or anchor) is not established. |
| **CLM-ANO-08** | Tested by Automated Checks | The ML-05 code implements ML-03 v1.2: perturbation types A1/A2/B/C1/C2 re-derived through the production cleaner, eligibility and eligible-context windows, window labels with unknown masking, PR-AUC / F1-at-threshold / event recall / attribution, vessel-cluster bootstrap, the R1 scorer, M1/M2 models, B0 with one cached BallTree graph per radius (identical labels to direct runs), and the stage 4 freeze guards and §8 decision rules (paired bootstrap, one-sided bounds, Holm–Bonferroni). | Synthetic fixtures (plus real-data checks when data is present) | ML-03 v1.2; PR #12 | `src/aegismar/anomaly/`; `tests/unit/test_anomaly.py` (62 tests), `tests/unit/test_anomaly_final_evaluation.py` (8 tests); suite 369 passed, 97.29% coverage (local, 2026-12-04) | **Verified** (Tests pass) | Software correctness only; detection performance is `CLM-ANO-01`/`CLM-ANO-06`/`CLM-ANO-07`. |
| **CLM-ANO-09** | Experimentally Observed | The `vessel_anomaly_v1` export of R1 incidents for 2025-01-01 is valid under the agreed contract: 37,932 windows scored, 2,009 alerted, merged into **702 incidents** (208 vessels; stationary 614, mixed 49, moving 39). The producer validator and the Track A W5-01 consumer validator both report **0 violations**; `load_vessel_anomalies` loads 702 rows and `anomalies_geojson()` returns 702 features. Every incident (702/702) has a non-null `primary_factor` with its score. The re-run from a clean tree gives features identical to the first run. | Canonical v1.1 day 2025-01-01 (`bdde2581…af48`); DEV-train calibration (515 of 702 incidents on DEV-train vessels) | Frozen R1 (tag `ml05-freeze-v1`, threshold 0.97447); export code `2a96f01` (PR #24), clean tree | `experiments/anomaly/ml05_export_incidents.py`; `src/aegismar/anomaly/export.py`; `tests/unit/test_anomaly_export.py` (20 tests); `experiments/outputs/anomaly/ml05_export/20250101_final/` (git-ignored; GeoJSON SHA-256 `56c8c63f630859f3ad7ded4f320fb269004baef38a4ecbd7ad0d63a9ef696743`); [contract](vessel-anomaly-v1-contract.md) | **Verified** (local run 2026-12-05; consumer check on `main` `5eb4edc`) | Contract and explanation validity only, not detection quality. Development day, not an evaluation result; scores are relative indices, not probabilities; most incidents are on stationary vessels (`CLM-ANO-07`). |

---

## 4. Reconciled Technical Facts vs. Common Misinterpretations

To avoid confusion in academic papers, thesis defenses, or documentation reviews, the following factual boundaries are formally recorded:

### 1. "241 Clusters" vs. "241 Anchorages"
- **Factual Reality**: The exploratory ST-DBSCAN run discovered **241 spatiotemporal density clusters** ($\varepsilon_{\text{spatial}} = 300\text{ m}, \Delta T_{\text{temporal}} = 900\text{ s}, \text{MinPts} = 5$).
- **What they actually represent**: These clusters include container vessels moored alongside inner terminal wharves, tugboats working harbor channels, slow-moving vessels in entrance fairways, and vessels anchored in outer commercial anchorages.
- **Why they are not anchorages**: True anchorage identification requires **stay-point extraction** ($\Delta D_{\text{max}} \le 500\text{ m}$ for $\Delta T_{\text{min}} \ge 30\text{ min}$) and **berth polygon exclusion** to remove berthed vessels (scheduled for Milestone W4-01).

### 2. "100% Oracle Match" vs. "Maritime Detection Accuracy"
- **Factual Reality**: Automated test `test_oracle_matches_balltree_across_dateline_and_high_latitude` and randomized checks achieved 100% neighbor recall and label identity against the brute-force oracle.
- **What this proves**: This proves that the BallTree spatial index algorithm correctly retrieves all mathematically eligible neighbors within 300 meters and 900 seconds without software indexing omissions.
- **What this does NOT prove**: This does **not** prove that AegisMar detects maritime anomalies or vessel behaviors with 100% accuracy. Algorithm indexing verification is completely distinct from domain classification accuracy.

### 3. "Single Execution Timing" vs. "Benchmarking"
- **Factual Reality**: The W2-01 exploratory run executed in 13.680 s uninstrumented wall time (38.014 s under `tracemalloc`).
- **What this proves**: Demonstrates that running ST-DBSCAN over 143,116 records completes comfortably in tens of seconds on a standard laptop without crashing or exhausting 16 GB RAM.
- **What this does NOT prove**: A single execution run is subject to CPU thermal throttling, OS background processes, and cache warmups. Formal comparative benchmarking (evaluating $H1$) requires multi-trial repetitions (10+ runs) with recorded variance.
- **Status (2026-11-28)**: The multi-trial W3-02 benchmark has been executed (`CLM-CLU-07`, [w3-02-benchmark-results.md](w3-02-benchmark-results.md)). Its official uninstrumented BallTree full-scale total is 12.4074 s (mean of 10 trials). This replaces the single-run 13.680 s figure for comparative purposes; the W2-01 figure remains a historical record (`CLM-CLU-05`).

### 4. "Detects Injected Faults" vs. "Detects Real Maritime Anomalies"
- **Factual Reality**: The ML-05 evaluation (`CLM-ANO-01`, `CLM-ANO-06`) measures how well each detector finds **synthetic perturbations** (speed spikes, position jumps, heading drift, reporting gaps) injected into real AIS tracks, on vessels and days never used for training or tuning.
- **What this proves**: Under a frozen, leakage-controlled protocol, the kinematic rule scorer R1 separates these physically defined faults from normal traffic better than a density-noise baseline, and Isolation Forest does not beat it.
- **What this does NOT prove**: It does **not** prove that AegisMar detects real incidents (smuggling, spoofing, distress), which have no labels in this data and may look different. Results cover two days of one port and Class A transceivers only.

---

## 5. How to Reproduce Current Evidence Artifacts

Because raw and processed AIS datasets and experiment output directories are excluded from Git tracking via `.gitignore`, any researcher can reproduce the current baseline using the following deterministic sequence:

```powershell
# 1. Synchronize the exact locked Python environment
uv sync --locked

# 2. Verify all unit, oracle, and CLI regression tests (369 as of 2026-12-04 including ML-05; CI gate: coverage >= 85%)
uv run pytest --cov=aegismar --cov-fail-under=85 -v

# 3. Check code formatting, linting, and strict static types
uv run ruff check .
uv run ruff format --check .
uv run mypy src tests

# 4. Reproduce the canonical v1.1 Parquet dataset from the regional sample.
#    Never pass --overwrite: data/processed/lalb_20250101/ (v1.0) and
#    data/processed/lalb_20250101_v1_1/ (v1.1) are immutable (§2.1). Without
#    --overwrite, ingestion refuses to replace an existing Parquet or manifest.
uv run aegismar ingest `
  --input data/raw/sample_lalb_20250101.csv `
  --output data/processed/lalb_20250101_v1_1
uv run aegismar fingerprint -i data/processed/lalb_20250101_v1_1/cleaned_ais.parquet

# 5. Reproduce the exploratory BallTree ST-DBSCAN clustering run
#    (clustering inputs of v1.0 and v1.1 are bit-identical, §2.1)
uv run aegismar cluster `
  --input data/processed/lalb_20250101_v1_1/cleaned_ais.parquet `
  --output experiments/outputs/w2_01_lalb_balltree `
  --eps-spatial-m 300 `
  --eps-temporal-s 900 `
  --min-samples 5 `
  --overwrite

# 6. Verify summary JSON artifact metrics
Get-Content experiments/outputs/w2_01_lalb_balltree/clustering_summary.json

# 7. Reproduce the W3-02 benchmark (CLM-CLU-07; about 38 min on the reference host)
uv run python experiments/clustering/w3_02_benchmark.py `
  -i data/processed/lalb_20250101_v1_1/cleaned_ais.parquet `
  -o experiments/outputs/w3_02_benchmark_results.json

# 8. Reproduce the W4-01 reference geometry and clearance check (CLM-STY-02; pure geometry, no AIS)
uv run python scripts/build_w4_reference_geometry.py   # needs the git-ignored raw inventory (ADR-012 §1.3)
uv run python experiments/staypoint/w4_01_geometry_clearance.py

# 9. Track B ML-05 (CLM-ANO-01/06/07). Stage 3 DEV validation (about 48 min); write to a NEW folder,
#    never into ml05_validation/ (it holds the frozen thresholds and models).
uv run python -W ignore experiments/anomaly/ml05_validation_run.py `
  --input data/processed/lalb_20250101_v1_1/cleaned_ais.parquet data/processed/lalb_20250108/cleaned_ais.parquet `
  --expected-partition-sha256 7794e245eabc94d7b788e82bfce4fa12b650da57bf05b1c26df95e32d9f4e15a `
  --output experiments/outputs/anomaly/ml05_validation_repro --workers 3
#    The single final test-day evaluation (ml05_test_evaluation.py --mode final) was run once on
#    2026-12-04 and must not be re-run for new results (ML-03 §3.4); see ml-05-evaluation-results.md §14.

# 10. Track B vessel_anomaly_v1 export (CLM-ANO-09). Needs a clean git tree and a NEW output folder;
#     test days are refused. Compare the GeoJSON features (not the file hash: metadata records time and commit).
uv run python experiments/anomaly/ml05_export_incidents.py `
  --input data/processed/lalb_20250101_v1_1/cleaned_ais.parquet `
  --dev-input data/processed/lalb_20250101_v1_1/cleaned_ais.parquet data/processed/lalb_20250108/cleaned_ais.parquet `
  --output experiments/outputs/anomaly/ml05_export/<new-folder>
```
