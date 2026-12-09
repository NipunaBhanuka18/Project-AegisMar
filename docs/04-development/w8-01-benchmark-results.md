# W8-01 Automated Benchmark Results (Track A)

**Milestone:** W8-01 Automated Benchmark Execution ([milestones.md](milestones.md)). **Status: Completed** (2026-12-09).

**Primary (reference) run.** Run on 2026-12-09, UTC 08:11:11 → 08:47:18 (2,167.57 s), by Kishakya on her workstation.
- **Code:** `main` at `e324f7476781ea4d8e72b2a5d97d932a222351b8` (PR #31 merge commit), `git_dirty: false`.
- **Host:** `Windows-10-10.0.26300`, `Intel64 Family 6 Model 154 Stepping 3, GenuineIntel`, 16 logical CPUs, CPython 3.11.9, `aegismar` 0.1.0.dev1, numpy 2.4.6, scikit-learn 1.9.1, h3 4.5.1, pyarrow 26.0.1.
- **Power:** AC power, as reported by the operator. Neither the result record nor the run log records the power state.
- **Records:** result record `w8_01_benchmark_results.json` (SHA-256 `28310eaa…dd3ab8`) and run log `w8_01_run.log.txt` (`c8c2dcc2…7a59`). Both are git-ignored and sit at `experiments/outputs/` on the Track A workstation. Exit code 0, `status = "completed"`, all 8 integrity checks `true`.

**Secondary (comparison) run.** Run on 2026-12-07 (7,807.4 s) on the Track A workstation.
- **Code:** `b64ef4f`, with the W8-01 harness uncommitted (`git_dirty: true`).
- **Host:** `AMD64 Family 25 Model 80`, 16 logical CPUs.
- **Power:** battery. The host reported `BatteryStatus = 1` after the run.
- **Records:** `experiments/outputs/w8_01/w8_01_benchmark_results.json` (`6bafac70…bffc`). All 8 checks passed.

This run is kept only to show that the results depend on the host and its power state (§4.5). **Use the primary run for every figure in this document unless a section says otherwise.**

Every figure below is copied from the result records. Nothing was re-measured for this document.

---

## 1. What W8-01 measures

The milestone asks for 10 deterministic trials per scale, p-values and confidence intervals, and no fabricated numbers. The harness `aegismar.benchmarking.w8_01` (runner `experiments/benchmarks/w8_01_benchmark.py`) has three phases:

| Phase | What runs | Repetitions | Statistics |
|---|---|---|---|
| Pipeline stages | `aegismar ingest`, `fingerprint --json`, `cluster --provider balltree`, `anchorages` (CLI in-process, no interpreter start-up) and `build_store` (DuckDB store over anchorages, v1.1 clusters and the 702-incident anomaly export) | 1 warm-up + 10 trials per stage, each in a fresh work directory; plus one separate `tracemalloc` pass | median, mean, p95, min, max, 95% t-CI |
| Read-only API | `create_app` over the W7-02 v1.1 artifacts and the real anomaly export, in-process `TestClient` (no sockets, no uvicorn); 7 GET routes interleaved round-robin | 5 warm-up + 50 requests per route | median, p95, min, max, mean |
| H1 clustering | the locked W3-02 harness, unchanged (BallTree vs H3 r8 primary, r7/r9 sensitivity; counterbalanced; correctness, timed, memory and diagnostic phases) at 10k / 50k / 100k / full | 1 warm-up + 10 paired trials per block and scale | W3-02 CIs **plus** an exact paired sign-flip permutation p-value |

**Integrity checks.** These are part of the record. In the primary run all 8 are `true` and `status = "completed"`:

| Check | What it verifies |
|---|---|
| `stage_outputs_identical_across_runs` | Every stage's deterministic outputs are hashed after every run (outside the timed region) and are identical across all 11 runs. |
| `stage_outputs_match_reference` | `ingest`, `cluster` and `anchorages` outputs equal the W7-02 reference artifacts byte for byte (§1.1). |
| `store_build_without_load_errors` | The store builds with `load_errors = {}`. |
| `api_all_status_200` | Every API response is `200`. |
| `api_bodies_identical` | Each route's body is identical across all 55 requests. |
| `api_read_only` | `POST` returns `405` on every data route. |
| `inputs_unchanged` | Input hashes (raw CSV, v1.1 Parquet, served artifacts and anomaly export) are identical before and after the run. |
| `h1_completed` | The W3-02 phase completed with every parity and trial-integrity check passing. |

**Inputs.**
- Raw CSV: `42e4f766…eac8`.
- Canonical v1.1 Parquet: `bdde2581…af48` (fingerprint `d8a619f7…c2cf`, 143,124 rows). The quality filter left 143,116 rows; 8 `TIMESTAMP_POSITION_CONFLICT` rows were excluded.
- Served cluster assignments: `ae79cb41…2f46`.
- Served anomaly export: `experiments/outputs/ml05_export/vessel_anomaly_v1_20250101.geojson`, SHA-256 `56c8c63f630859f3ad7ded4f320fb269004baef38a4ecbd7ad0d63a9ef696743` (§5).

### 1.1 Reference provenance

The W7-02 references (`experiments/outputs/w7_02_e2e/`) are git-ignored, so the primary host regenerated them before the run.
- **Byte-identical to the Track A copy.** Every reference digest in the primary record equals the corresponding file on the Track A workstation:
  - `cleaned_ais.parquet` `bdde2581…af48`;
  - `cluster_assignments.parquet` `ae79cb41…2f46`, `clusters_preview.geojson` `ae6bcd8d…0a76` and `clusters_map.html` `34e3afb1…91f8`;
  - all four anchorage files.
- **`ingest/manifest.json` is not compared.** The harness hashes only `cleaned_ais.parquet` for the `ingest` stage. The manifest records host-specific fields (absolute paths, git SHA, dirty flag, timestamp, processing time), so it differs between hosts by design.
- **Dataset provenance.** The provenance the H1 phase reads comes from the v1.1 sibling `manifest.json`: commit `c468fd14`, `git_dirty: false`, Parquet hash and fingerprint matching the file.

---

## 2. Pipeline stages (143,124-row v1.1 day)

Seconds; 10 measured trials after 1 warm-up. Peak memory comes from the separate `tracemalloc` pass (Python-tracked allocations only; Arrow and DuckDB native buffers are not included).

| Stage | Median | Mean [95% CI] | p95 | Min | Max | `tracemalloc` peak |
|---|---:|---:|---:|---:|---:|---:|
| `ingest` (raw CSV → Parquet + manifest) | 3.1322 | 3.1992 [3.0782, 3.3201] | 3.4982 | 3.0446 | 3.5494 | 379.4 MiB |
| `fingerprint --json` | 0.7313 | 0.7651 [0.6851, 0.8452] | 0.9201 | 0.6414 | 0.9279 | 172.0 MiB |
| `cluster --provider balltree` (load, ST-DBSCAN, export) | 25.8334 | 26.0436 [25.5948, 26.4923] | 27.1617 | 25.5154 | 27.2256 | 239.4 MiB |
| `anchorages` (W4-02) | 1.8649 | 1.8791 [1.8455, 1.9127] | 1.9577 | 1.8394 | 1.9995 | 174.8 MiB |
| `build_store` (anchorages + clusters + 702 anomalies) | 0.2466 | 0.2503 [0.2397, 0.2609] | 0.2761 | 0.2347 | 0.2797 | 7.5 MiB |

- **p95 with 10 trials.** p95 interpolates between the two largest values. Read it as "near the maximum", not as a tail estimate.
- **Memory is host-independent.** The `tracemalloc` peaks equal the secondary run to 0.1 MiB, because allocation does not depend on host speed.

## 3. Read-only API (in-process)

- **Start-up:** 0.278 s for app start-up including the store build.
- **Store:** six layers loaded (`stay_points`, `designated_anchorages`, `candidate_informal_zones`, `cluster_assignments`, `clusters`, `vessel_anomalies`), no load errors, `anomalies_available: true`.
- **Read-only:** `POST` returned `405` on all six data routes (`read_only_post_405: true`).

Milliseconds; 50 measured requests per route.

| Route | Median | p95 | Min | Max | Mean | Bytes | Features |
|---|---:|---:|---:|---:|---:|---:|---:|
| `/health` | 11.61 | 13.82 | 10.50 | 14.58 | 11.88 | 361 | – |
| `/api/v1/clusters` (hull) | 131.08 | 170.34 | 122.84 | 185.70 | 137.62 | 140,989 | 241 |
| `/api/v1/clusters?geometry=centroid` | 20.81 | 22.89 | 18.92 | 24.71 | 20.92 | 103,447 | 241 |
| `/api/v1/anchorages` | 18.74 | 21.49 | 16.91 | 23.00 | 18.94 | 192,202 | 31 |
| `/api/v1/anomalies` (real export) | 45.54 | 87.29 | 41.09 | 93.91 | 57.14 | 1,535,244 | 702 |
| `/api/v1/anomalies?min_score=0.999` | 12.64 | 14.59 | 11.30 | 15.68 | 12.81 | 180,640 | 69 |
| `/` (dashboard) | 2.46 | 2.76 | 2.20 | 4.25 | 2.49 | 6,321 | – |

- **Bimodal latency on `/api/v1/anomalies`.** The interquartile range is 43.26–80.77 ms, so the mean sits above the median.
- **Scope.** These figures exclude network and uvicorn overhead. The W7-02 live-HTTP check (`curl` against `aegismar serve`) is the reference for end-to-end request time.

## 4. H1: BallTree vs H3 (locked W3-02 harness)

**Correctness.**
- All parity checks passed (`all_parity_checks_passed: true`, `all_trial_integrity_checks_passed: true`).
- H3 r7, r8 and r9 equal BallTree exactly at every scale: identical neighbour graphs, recall = precision = ARI = 1.0, with 0 fallbacks.
- All four engines match the 2,000-row brute-force oracle (66 clusters).
- Cluster counts equal W3-02: 66 / 140 / 208 / 241 clusters at 10k / 50k / 100k / full. At full scale there are 136,276 core, 934 border and 5,906 noise points.
- At full scale the neighbour graph has 13,188,256 directed edges in every provider.

**Test.**
- An exact two-sided paired sign-flip permutation test on the 10 per-trial differences (BallTree − H3), enumerating all 2¹⁰ sign patterns. The smallest attainable p is 2/1024 = 0.00195.
- The confirmatory family was fixed in the harness before the run: the primary block (H3 r8), `total_time_s`, all four scales, with Holm adjustment at α = 0.05.
- Every other comparison is exploratory and unadjusted.

**Speedup** is BallTree time ÷ H3 time. Above 1 means H3 is faster.

### 4.1 Confirmatory (H3 r8, total time)

| Scale | Rows | BallTree mean (s) | H3 r8 mean (s) | Diff BT − H3 [95% CI] (s) | Per-trial speedup [95% CI] | p (exact) | p (Holm) | Result |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| 10k | 10,000 | 0.3435 | 0.3880 | −0.0445 [−0.0577, −0.0313] | 0.8863 [0.8557, 0.9170] | 0.0020 | 0.0078 | BallTree faster (significant) |
| 50k | 50,000 | 2.1369 | 2.1539 | −0.0171 [−0.0389, +0.0048] | 0.9922 [0.9823, 1.0022] | 0.0938 | 0.0938 | **Not significant** (parity) |
| 100k | 100,000 | 5.6523 | 4.9525 | **+0.6997 [+0.6555, +0.7440]** | **1.1413 [1.1321, 1.1505]** | 0.0020 | 0.0078 | **H3 r8 faster** (significant) |
| full | 143,116 | 11.0156 | 8.7028 | **+2.3127 [+1.7002, +2.9252]** | **1.2663 [1.1985, 1.3341]** | 0.0020 | 0.0078 | **H3 r8 faster** (significant) |

Three of the four confirmatory comparisons are significant after Holm adjustment; 50k is not.

At full scale BallTree has a wider trial spread (10.127–13.642 s) than H3 r8 (7.946–9.568 s); per-trial speedups range from 1.162 to 1.474.

### 4.2 H3 r8 cost breakdown (exploratory)

Per-trial speedup (BallTree ÷ H3) per timed component, with exact unadjusted p-values:

| Scale | Index build | Query + prune | Clustering | Index + graph |
|---|---:|---:|---:|---:|
| 10k | 0.3786 (p 0.0020) | 0.8964 (p 0.0020) | 1.0280 (p 0.2539) | 0.8820 (p 0.0020) |
| 50k | 0.5483 (p 0.0020) | 1.0002 (p 0.9980) | 1.0332 (p 0.1055) | 0.9911 (p 0.0684) |
| 100k | 0.6143 (p 0.0020) | 1.1526 (p 0.0020) | 1.0566 (p 0.0078) | 1.1435 (p 0.0020) |
| full | 0.5848 (p 0.0020) | 1.2820 (p 0.0020) | 1.0442 (p 0.6602) | 1.2716 (p 0.0020) |

- **H3 r8 builds its index more slowly at every scale.** At full scale it takes 0.1259 s against BallTree's 0.0729 s.
- **Clustering time is effectively the same** for both providers.
- **Query + prune drives the overall result.** It is about 94–98% of total time for both providers, and H3's query + prune advantage grows with scale.

### 4.3 Sensitivity (exploratory, total time)

| Scale | H3 r7 per-trial speedup [95% CI] (p) | H3 r9 per-trial speedup [95% CI] (p) |
|---|---:|---:|
| 10k | 0.6865 [0.6746, 0.6984] (0.0020) | 0.6910 [0.6832, 0.6988] (0.0020) |
| 50k | 0.7292 [0.6526, 0.8058] (0.0039) | 0.7702 [0.7642, 0.7761] (0.0020) |
| 100k | 0.7555 [0.7451, 0.7659] (0.0020) | 0.9143 [0.9052, 0.9233] (0.0020) |
| full | 0.8359 [0.8078, 0.8640] (0.0020) | 1.0515 [1.0051, 1.0979] (0.0020) |

- **r7 is slower than BallTree at every scale.**
- **r9 is slower below full scale and slightly faster at full scale.**
- **An outlier trial in the r7 50k block.** In trial 5, BallTree took 4.016 s against a block median of 2.166 s, which widens that block's CI.

### 4.4 Memory and full-scale diagnostics

`tracemalloc` peak over index build, graph and clustering, one pass per provider (MiB):

| Scale | BallTree | H3 r7 | H3 r8 | H3 r9 |
|---|---:|---:|---:|---:|
| 10k | 13.6 | 14.0 | 14.2 | 14.7 |
| 50k | 74.5 | 77.1 | 77.4 | 78.8 |
| 100k | 159.3 | 164.4 | 164.7 | 166.5 |
| full | 225.8 | 233.3 | 233.8 | 236.9 |

Full-scale stage diagnostics come from separate instrumented runs. Per-stage timers add overhead, so these times are not comparable with §4.1:

| Provider | k-ring | Occupied cells | Candidates evaluated | Query + prune (s) | Temporal filter (s) | Distance filter (s) | Build (s) |
|---|---:|---:|---:|---:|---:|---:|---:|
| BallTree | – | – | 602,195,852 | 9.6701 | 2.9119 | 2.4438 | 0.0674 |
| H3 r7 | 1 | 172 | 92,374,636 | 12.5763 | 7.4795 | 4.5771 | 0.1064 |
| H3 r8 | 1 | 798 | 41,015,702 | 7.8256 | 4.3260 | 3.0590 | 0.1117 |
| H3 r9 | 2 | 2,937 | 30,448,440 | 9.1955 | 5.8564 | 2.8208 | 0.1424 |

BallTree spends 3.9761 s on candidate retrieval itself, while H3 retrieval is about 0.02 s. The H3 r8 advantage comes from evaluating about 15× fewer candidates. r7 cells are too coarse, so it evaluates too many candidates. At r9, the k-ring of 2 adds temporal-filter work.

### 4.5 Host and power dependence (secondary run, comparison only)

Ratio-of-means speedup, H3 r8 total time:

| Scale | W3-02 (2026-11-28, Track A host, clean) | W8-01 secondary (AMD, battery, `git_dirty`) | **W8-01 primary (Intel, AC, clean)** |
|---|---:|---:|---:|
| 10k | 0.773 | 0.754 (Holm p 0.0078) | **0.885** (Holm p 0.0078) |
| 50k | 0.908 | 0.900 (Holm p 0.0195) | **0.992** (Holm p 0.0938, n.s.) |
| 100k | 1.004 (CI includes 1.0) | 0.957 (Holm p 0.0195, BallTree faster) | **1.141** (Holm p 0.0078, H3 faster) |
| full | 1.150 | 1.067 (Holm p 0.0078) | **1.266** (Holm p 0.0078) |

What is stable across hosts:
- Exactness: ARI = 1.0, identical labels and 0 fallbacks.
- H3 r8 is slower at 10k.
- H3 r8 is faster at full scale (143,116 rows): 1.266× (primary) against 1.067× (secondary), per-trial means.

What moves is the crossover scale:
- On the primary host H3 r8 is at parity at 50k and ahead from 100k.
- On the secondary host BallTree is still significantly faster at 100k, and H3 wins only at full scale, so its crossover lies above 100k.

The component breakdown shows where the shift comes from:
- **Index build.** H3 r8 builds more slowly on both hosts: 0.38–0.61× on the primary, 0.26–0.48× on the secondary. Build is under 3% of total time, so it does not set the crossover.
- **Query + prune.** H3's ratio on the primary host is 0.896 / 1.000 / 1.153 / 1.282 at 10k / 50k / 100k / full. On the secondary host it is 0.762 / 0.904 / 0.964 / 1.077. The crossover therefore follows the query-and-prune ratio. H3 evaluates far fewer candidates but spends more time per candidate on temporal and distance filtering. How that trade-off nets out depends on the CPU and its power state.

The two runs differ in CPU, power state and git cleanliness at the same time, so this comparison cannot attribute the shift to any one of them. Absolute seconds from the secondary run (about 3× slower; for example, the `cluster` stage median was 97.6605 s against 25.8334 s) must not be used as performance figures.

### 4.6 H1 conclusion

On canonical v1.1 (one day, 143,116 filtered rows), with exactness preserved, the calibrated H3 r8 provider:
- is significantly faster than the BallTree reference at the full one-day scale (1.266×, Holm p = 0.0078) and at 100k (1.141×, Holm p = 0.0078) on the primary host;
- is at parity at 50k;
- is slower at 10k.

H1 is supported at larger scales and not at small ones. The scale where H3 overtakes BallTree depends on the host.

---

## 5. `vessel_anomaly_v1` export (Track B, 2025-01-01)

File: `experiments/outputs/ml05_export/vessel_anomaly_v1_20250101.geojson` (2,385,771 bytes). This is the name on disk; the request named it `vessel_anomaly_v1.geojson`. The primary run served the same file: its record lists `serve_anomalies_sha256 = 56c8c63f…6743`, and the API returned 702 features. The checks below were made on the Track A workstation on 2026-12-07.

| Check | Result |
|---|---|
| SHA-256 | `56c8c63f630859f3ad7ded4f320fb269004baef38a4ecbd7ad0d63a9ef696743`: **equals** the contract (§4) |
| Features / vessels | **702 / 208** |
| Metadata | 12 keys; `EXP-ML05-EXPORT`, day `2025-01-01`, `aegismar_r1_rules` `ml05-freeze-v1`, freeze `9ee56b4…`, `r1_threshold` 0.97447…, `ml-02-v1.0`, git `2a96f01…` clean; input = v1.1 `bdde2581…af48` / `d8a619f7…c2cf` |
| Distributions | motion_state 614 / 49 / 39 (stationary / mixed / moving); primary factor counts, class A/B 484/218, 698 LineString + 4 Point, score min / median / max 0.9746 / 0.9937 / 1.0, null name/type 12/15: all equal the contract §4 table |
| Validators | consumer (`aegismar.storage`) **0 violations**; producer (`aegismar.anomaly.export`) **0 violations** |
| Row references | all 16,292 `observation_source_rows` exist in v1.1 with the same MMSI |
| Loader | `load_vessel_anomalies` 702 rows; `anomalies_geojson()` 702 features; every incident has a non-null primary-factor score |
| Live serve | `aegismar serve --port 8766 --anchorages-dir …/w7_02_e2e/anchorages --cluster-assignments …/w7_02_e2e/clusters_balltree/cluster_assignments.parquet --anomalies <export>`: `/health` `anomalies_available: true`, no load errors; `/api/v1/anomalies` 200, 1,535,244 bytes, 702 features / 208 vessels, 0 consumer violations on the served body; `min_score=0.999` → 69, `mmsi=538003274` → 6; POST 405. The server was stopped; no listener was left on the port |

No warnings or mismatches.

---

## 6. Limitations

- **Single host per run.** p-values test a zero mean paired difference under exchangeable signs on that host only. Trials are sequential runs, not independent hosts, and the results do not generalise across hardware, operating systems, datasets or parameter settings. §4.5 shows that the crossover scale moves between hosts.
- **Power state.** AC power on the primary host is reported by the operator. Battery state on the secondary host was read from the OS after the run.
- **Scale.** One dataset day. The roadmap's 500k scale is not possible with a 143,116-row day and was not run.
- **API.** Timings are in-process (ASGI). Socket, uvicorn and browser costs are not included.
- **Memory.** `tracemalloc` tracks Python-visible allocations only. `psutil` RSS is not installed and was not measured.
- **Log warning.** Both runs log a `StarletteDeprecationWarning` (`httpx` with `starlette.testclient`) from `fastapi.testclient`. It does not affect results.
- **Charts.** This document has tables only. Figures are part of W8-02.

**Reproduce** (about 36 min on the primary host; 2 h 10 min on the secondary host on battery):

```bash
uv run python experiments/benchmarks/w8_01_benchmark.py \
    --anomalies experiments/outputs/ml05_export/vessel_anomaly_v1_20250101.geojson --overwrite
```
