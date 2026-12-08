# W8-01 Automated Benchmark Results (Track A)

**Milestone:** W8-01 Automated Benchmark Execution ([milestones.md](milestones.md))  
**Run date:** 2026-12-07, UTC 16:12:30 → 18:22:38 (7,807.4 s), local workstation, Windows 11, Python 3.11.9 via `uv`  
**Code:** branch `feat/bench-w8-01-benchmarks` from `main` `b64ef4f` (PR #30), with the W8-01 harness uncommitted (`git_dirty: true`). The run used no other code changes.  
**Result record:** `experiments/outputs/w8_01/w8_01_benchmark_results.json` (git-ignored, SHA-256 `6bafac70…bffc`), run log `experiments/outputs/w8_01/w8_01_run.log` (`db805495…c482`).

> [!WARNING]
> **Run on battery power.** After the run the host reported `BatteryStatus = 1` (discharging, 19% charge left). Absolute times are about 2–2.7× slower than earlier runs on the same machine: BallTree at full scale took 32.98 s here against 12.41 s in W3-02, and the CLI `cluster` stage took 98 s against 48 s in W7-02. Spread within this run is narrow, so the slowdown was steady for the whole run, but it is a property of the host state, not of the code. **Use the paired ratios and p-values from this run, not its absolute seconds.** Before these numbers are used as thesis evidence (W8-02), re-run on AC power from a clean committed SHA (§6).

---

## 1. What W8-01 measures

The milestone asks for 10 deterministic trials per scale, p-values and confidence intervals, and no fabricated numbers. The harness `aegismar.benchmarking.w8_01` (runner `experiments/benchmarks/w8_01_benchmark.py`) has three phases:

| Phase | What runs | Repetitions | Statistics |
|---|---|---|---|
| Pipeline stages | `aegismar ingest`, `fingerprint --json`, `cluster --provider balltree`, `anchorages` (CLI in-process, no interpreter start-up) and `build_store` (DuckDB store over anchorages, v1.1 clusters and the 702-incident anomaly export) | 1 warm-up + 10 trials per stage, each in a fresh work directory; plus one separate `tracemalloc` pass | median, mean, p95, min, max, 95% t-CI |
| Read-only API | `create_app` over the W7-02 v1.1 artifacts and the real anomaly export, in-process `TestClient` (no sockets, no uvicorn); 7 GET routes interleaved round-robin | 5 warm-up + 50 requests per route | median, p95, min, max, mean |
| H1 clustering | the locked W3-02 harness, unchanged (BallTree vs H3 r8 primary, r7/r9 sensitivity; counterbalanced; correctness, timed, memory and diagnostic phases) at 10k / 50k / 100k / full | 1 warm-up + 10 paired trials per block and scale | W3-02 CIs **plus** an exact paired sign-flip permutation p-value |

**Integrity checks.** These are part of the record; all 8 passed and `status = "completed"`:

- every stage's deterministic outputs are hashed after every run (outside the timed region) and are identical across all 11 runs;
- `ingest`, `cluster` and `anchorages` outputs equal the W7-02 artifacts byte for byte (`cleaned_ais.parquet` = `bdde2581…af48`; `cluster_assignments.parquet` = `ae79cb41…2f46`; all four anchorage files);
- the store builds without load errors;
- every API response is `200`, and each route's body is identical across all 55 requests;
- `POST` returns `405` on every data route;
- input hashes (raw CSV, v1.1 Parquet, served artifacts and anomaly export) are identical before and after the run;
- the W3-02 phase completed with every parity and trial-integrity check passing.

**Inputs.** Raw CSV `42e4f766…eac8`; canonical v1.1 Parquet `bdde2581…af48` (fingerprint `d8a619f7…c2cf`, 143,124 rows; 143,116 after the quality filter); served anomaly export `56c8c63f…6743` (§5).

---

## 2. Pipeline stages (143,124-row v1.1 day)

Seconds; 10 measured trials after 1 warm-up. Peak memory comes from the separate `tracemalloc` pass (Python-tracked allocations only; Arrow and DuckDB native buffers are not included).

| Stage | Median | Mean [95% CI] | p95 | Min | Max | `tracemalloc` peak |
|---|---:|---:|---:|---:|---:|---:|
| `ingest` (raw CSV → Parquet + manifest) | 9.2214 | 9.3022 [8.8524, 9.7519] | 10.3443 | 8.5100 | 10.5020 | 379.4 MiB |
| `fingerprint --json` | 1.8650 | 1.8806 [1.8397, 1.9216] | 1.9737 | 1.8165 | 2.0118 | 172.0 MiB |
| `cluster --provider balltree` (load, ST-DBSCAN, export) | 97.6605 | 98.5513 [96.3773, 100.7253] | 102.9889 | 95.1204 | 103.7724 | 239.4 MiB |
| `anchorages` (W4-02) | 5.5144 | 5.5246 [5.4886, 5.5606] | 5.6040 | 5.4655 | 5.6390 | 174.8 MiB |
| `build_store` (anchorages + clusters + 702 anomalies) | 0.7334 | 0.7441 [0.7141, 0.7742] | 0.8184 | 0.6960 | 0.8216 | 7.5 MiB |

With 10 trials, p95 interpolates between the two largest values; read it as "near the maximum", not as a tail estimate.

## 3. Read-only API (in-process)

App start-up including the store build: 0.752 s. Six layers were loaded, including `vessel_anomalies`, with no load errors. Milliseconds; 50 measured requests per route.

| Route | Median | p95 | Min | Max | Mean | Bytes | Features |
|---|---:|---:|---:|---:|---:|---:|---:|
| `/health` | 30.51 | 34.69 | 29.18 | 37.19 | 30.92 | 361 | – |
| `/api/v1/clusters` (hull) | 355.85 | 444.76 | 342.37 | 472.34 | 370.97 | 140,989 | 241 |
| `/api/v1/clusters?geometry=centroid` | 53.58 | 57.69 | 51.55 | 61.13 | 54.18 | 103,447 | 241 |
| `/api/v1/anchorages` | 49.32 | 55.45 | 46.30 | 59.01 | 49.92 | 192,202 | 31 |
| `/api/v1/anomalies` (real export) | 122.11 | 203.00 | 113.62 | 211.99 | 145.58 | 1,535,244 | 702 |
| `/api/v1/anomalies?min_score=0.999` | 32.89 | 35.69 | 31.15 | 44.67 | 33.48 | 180,640 | 69 |
| `/` (dashboard) | 8.53 | 22.63 | 7.49 | 31.86 | 10.17 | 6,321 | – |

These figures exclude network and uvicorn overhead. The W7-02 live-HTTP check (`curl` against `aegismar serve`) is the reference for end-to-end request time.

## 4. H1: BallTree vs H3 (locked W3-02 harness)

**Correctness.** All parity checks passed: H3 r7/r8/r9 equal BallTree exactly at every scale, with 0 fallbacks, and all four engines match the 2,000-row oracle. Cluster counts equal W3-02: 66 / 140 / 208 / 241 clusters at 10k / 50k / 100k / full; at full scale 136,276 core, 934 border and 5,906 noise.

**Test.** An exact two-sided paired sign-flip permutation test on the 10 per-trial differences (BallTree − H3), enumerating all 2¹⁰ sign patterns; the smallest attainable p is 2/1024 = 0.00195. The confirmatory family was fixed in the harness before the run: the primary block (H3 r8), `total_time_s`, all four scales, with Holm adjustment at α = 0.05. Every other comparison is exploratory and unadjusted.

### 4.1 Confirmatory (H3 r8, total time)

| Scale | Rows | BallTree mean (s) | H3 r8 mean (s) | Diff BT − H3 [95% CI] (s) | Per-trial speedup [95% CI] | p (exact) | p (Holm) | Faster |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| 10k | 10,000 | 1.0583 | 1.4041 | −0.3458 [−0.4212, −0.2705] | 0.7566 [0.7146, 0.7986] | 0.0020 | 0.0078 | BallTree |
| 50k | 50,000 | 6.8591 | 7.6230 | −0.7638 [−1.1919, −0.3357] | 0.8988 [0.8434, 0.9542] | 0.0098 | 0.0195 | BallTree |
| 100k | 100,000 | 19.4686 | 20.3453 | −0.8767 [−1.5254, −0.2280] | 0.9576 [0.9261, 0.9891] | 0.0176 | 0.0195 | BallTree |
| full | 143,116 | 32.9771 | 30.8981 | **+2.0789 [1.1538, 3.0041]** | **1.0675 [1.0372, 1.0977]** | 0.0020 | 0.0078 | **H3 r8** |

All four confirmatory comparisons are significant after Holm adjustment. On index + graph time (exploratory), the full-scale speedup is 1.0694 [1.0390, 1.0999] (p = 0.0020).

### 4.2 Sensitivity (exploratory)

By total time, H3 r7 is slower than BallTree at every scale: 0.593 / 0.650 / 0.695 / 0.732× (all p = 0.0020). H3 r9 is also slower at every scale: 0.570 / 0.653 / 0.763 / 0.870× (all p = 0.0020).

### 4.3 Memory (`tracemalloc` peak, MiB)

| Scale | BallTree | H3 r7 | H3 r8 | H3 r9 |
|---|---:|---:|---:|---:|
| 10k | 13.6 | 14.0 | 14.2 | 14.7 |
| 50k | 74.5 | 77.1 | 77.4 | 78.8 |
| 100k | 159.3 | 164.4 | 164.7 | 166.5 |
| full | 225.8 | 233.3 | 233.8 | 236.9 |

The full-scale values equal W3-02 to 0.1 MiB, because allocation does not depend on host speed.

### 4.4 Comparison with W3-02 (2026-11-28)

| Scale | W3-02 r8 speedup (total, ratio of means) | W8-01 r8 speedup (total, ratio of means) |
|---|---:|---:|
| 10k | 0.773 | 0.754 |
| 50k | 0.908 | 0.900 |
| 100k | 1.004 (CI includes 1.0) | 0.957 (BallTree faster, Holm p = 0.0195) |
| full | 1.150 | 1.067 |

The direction is the same: H3 r8 is slower on small prefixes and faster on the full day. Its advantage is smaller under this run's throttled host. At 100k the result moves from parity to a small BallTree advantage. **H1 on this host and dataset stays mixed:** with exactness preserved, the calibrated r8 provider is significantly faster only at the full one-day scale (143,116 rows).

---

## 5. `vessel_anomaly_v1` export (Track B, 2025-01-01)

File: `experiments/outputs/ml05_export/vessel_anomaly_v1_20250101.geojson` (2,385,771 bytes). This is the name on disk; the request named it `vessel_anomaly_v1.geojson`.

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

## 6. Limitations and next steps

- **Host state:** the run was on battery power (see the warning at the top). Absolute times are host-state-dependent; the paired H1 ratios are the usable result.
- **`git_dirty: true`:** the harness was uncommitted during the run; no other code differed from `b64ef4f`.
- **Re-run for thesis evidence:** after this branch is merged, re-run from the clean merge commit on AC power. The full run takes about 1 h 15 min on AC power, judging from the W3-02 wall time of 38 min plus the stage phases; it took 2 h 10 min on battery. Command:

  ```bash
  uv run python experiments/benchmarks/w8_01_benchmark.py \
      --anomalies experiments/outputs/ml05_export/vessel_anomaly_v1_20250101.geojson --overwrite
  ```

- **Scope:** one host, one dataset day, sequential trials. p-values test a zero mean paired difference under exchangeable signs on this host only; they do not generalise across hardware or datasets. The milestone's 500k scale (roadmap) is not possible with a 143,116-row day and was not run.
- **API:** timings are in-process (ASGI). Socket, uvicorn and browser costs are not included.
- **Memory:** `tracemalloc` tracks Python-visible allocations only; `psutil` RSS is not installed and was not measured.
