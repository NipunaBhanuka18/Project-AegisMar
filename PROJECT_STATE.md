# Project AegisMar — Live State Pointer

> **Dated Snapshot — Verify Before Acting**
> Last verified: `2026-12-30` | Verified `main` / `origin/main` SHA: `0489328` (PR #33 merged; adds the Remotion `video/` project, unrelated to Track A/B core code — W8-01 evidence-grade results unchanged from `e324f74`)
> Re-check `git status`, `origin/main`, open PRs, reviews, and checks at the start of every session. Update this file only on milestone completion or PR merges.

## Authoritative Documentation
- Overview & onboarding: `README.md`, `docs/START-HERE.md`
- Ownership & workflow: `CONTRIBUTING.md`, `docs/01-project/collaboration-plan.md`
- Roadmap & milestones: `docs/01-project/roadmap.md`, `docs/04-development/milestones.md`
- Architecture & ADRs: `docs/02-architecture/system-architecture.md`, `docs/02-architecture/decisions/README.md`
- W4 stay-point & reference geometry: `docs/02-architecture/decisions/ADR-012-staypoint-extraction-and-berth-anchorage-geometry.md` (Accepted 2026-12-02; implemented and verified in W4-01 and W4-02)
- Research & evidence: `docs/03-research/evaluation-protocol.md`, `docs/03-research/evidence-register.md`, `docs/03-research/datasets.md`
- W3-02 benchmark: `docs/03-research/w3-02-benchmark-protocol.md` (locked protocol), `docs/03-research/w3-02-benchmark-results.md` (executed results)
- Track B specs: `docs/03-research/vessel-behavior-ml.md`, `docs/03-research/ml-02-feature-spec.md`, `docs/03-research/ml-03-evaluation-protocol.md` (frozen v1.2)
- Track B results: `docs/03-research/ml-05-evaluation-results.md` (ML-05 single final test-day evaluation, 2026-12-04), `docs/03-research/ml-01-literature-review.md` (ML-01)
- Track B → Track A output contract: `docs/03-research/vessel-anomaly-v1-contract.md` (`vessel_anomaly_v1`, agreed 2026-12-05; ADR-010 §9)
- W8-01 benchmark: `docs/04-development/w8-01-benchmark-results.md` (primary run 2026-12-09 at `e324f74`; Dec 7 battery run kept as a host-dependence comparison)
- Quality gates: `docs/04-development/testing-strategy.md`

## Current Baseline
- **Merged Track A:**
  - AIS ingestion (`W2-01` cleaner), BallTree reference ST-DBSCAN and brute-force oracle.
  - H3 Option B acceleration and parity contract (`W3-01` / `W3-01A` / `W3-01B`, PR #1 `fafa282`).
  - Dataset provenance and logical fingerprinting (`W3-02A`, PR #8 `7d2d114`).
  - GitHub Actions CI quality gates (PR #9 `2394855`).
  - W3-02 benchmark harness and locked protocol (PR #10 `c468fd1`).
  - W3-02 results and Week 3 doc reconciliation (PR #14 `4b6d65e`).
  - `aegismar` CLI entrypoint, per-trial benchmark progress and streamed parity hashing (PR #15 `bcfb0a4`).
  - ADR-012 stay-point and reference-geometry design (PR #16 `268575a`).
  - `W4-01` stay-point extraction, reference geometry and berth exclusion (PR #17 `5047fbe`; README sync PR #18 `384a6f8`).
  - `W4-02` anchorage dwell analytics and candidate informal waiting zones (PR #20 `cdd5159`).
  - `W5-01` DuckDB analytical storage and `vessel_anomaly_v1` consumer validation (PR #21 `9a4d191`).
  - `W6-01` read-only FastAPI service and `aegismar serve` (PR #22 `c32d5e9`).
  - `W7-01` interactive geospatial map dashboard at `/` (PR #26 `14c56c1`) and its basemap, rendering, contract-copy and theme polish (PR #27 `91db33d`), both merged 2026-12-06.
  - `W7-02` end-to-end pipeline integration tests and cluster input provenance (PR #29 `cf445b9`, merged 2026-12-07).
  - `W8-01` benchmark harness, first full run and anomaly export verification (PR #31 `e324f74`, merged 2026-12-08). The evidence-grade run from `e324f74` (2026-12-09) completes W8-01.
- **Merged Track B:** `ML-01` profiling (PR #2 `87b9845`), `ML-02` feature spec (PR #3 `c4b9344`), `ML-03` evaluation protocol (PR #4 `b26b319`; amended to v1.2 in PR #13 `379ec16`), Track B doc sync (PR #5 `c088ee4`), `ML-04` trajectory features (PR #6 `95b7e50`), `ML-01` literature review (`9082679`, pushed directly to `main`), `ML-05` detectors, perturbation harness and test-day evaluation (PR #12 `7dd6053`), `ML-05` evaluation results docs (PR #19 `7adeaa2`), `ML-05` `vessel_anomaly_v1` incident export (PR #24 `aded963`), Track B completion docs and ADR-010 contract sign-off (PR #25 `6ee95b4`). **All Track B milestones ML-01 to ML-05 are completed.**
- **Merged shared/docs:** agent continuity (PR #7 `dea008a`), canonical dataset v1.1 reconciliation and safe ingest commands (PR #11 `f7c475b`), post-W6-01 status sync (PR #23 `5eb4edc`), W7-01 close-out sync (PR #28 `13e70c0`), W7-02 close-out sync (PR #30 `b64ef4f`).
- **Merged PRs:** #1–#33 (#33 adds the Remotion `video/` project; Track A/B results unchanged).
- **Open PRs:** none open as of `2026-12-30`. Tag `v0.1.0` is gated: do not create until after a release PR (e.g. PR #34) merges into `main` and `scripts/reproduce.py --release-check` passes on a clean tree.
- **CI Status:** `.github/workflows/ci.yml` (PR #9) runs on pushes and PRs to `main`: ruff, ruff format, mypy, and pytest with coverage ≥ 85% (`--cov-fail-under=85`). GitGuardian also runs on PRs. Latest recorded `main` push run (run 48075495981, `e324f74`, 2026-12-08): **success**; PR #33 (`0489328`) was not re-run through CI in this session. Local gate re-run results are recorded in the W8-02 close-out completion report (this session).

## Dataset Provenance (LA/LB San Pedro Bay, NOAA 2025-01-01)
- **Raw extract (`data/raw/sample_lalb_20250101.csv`):** Verified SHA-256 `42e4f766feb98b20e98124685137bcc2be16a20c06dda46e33f415f0b281eac8` (143,156 rows).
- **Historical v1.0 Parquet (`data/processed/lalb_20250101/cleaned_ais.parquet`):** **IMMUTABLE — DO NOT OVERWRITE.**
  - File SHA-256 `4a7ca719dc2a3d9959cc4166edff773ca09156d8d914e54d0ab5f851ece5e88b`, logical fingerprint `570b0fb09182720fc476b4b712c0d599bed3ed34491aad4946719fab965a1473`.
  - 143,124 rows, sorted `(mmsi, timestamp_utc, source_row)`.
  - Generated Nov 14 22:34, before the W2-01 hardening `3ece859`.
  - The file SHA-256 was re-verified on disk on 2026-11-28.
- **Canonical v1.1 Parquet (`data/processed/lalb_20250101_v1_1/cleaned_ais.parquet`):** **CANONICAL for Track A (from W3-02) and Track B — DO NOT OVERWRITE.**
  - File SHA-256 `bdde2581302270a9e2c99a1a7aa1819a0bd1a24fbf6384458cfd8a81229eaf48`, logical fingerprint `d8a619f7d27314ae8418eff5da8e1c5c96004d038c2fce8f5ee868ed90fec2cf`.
  - Reproduced byte-for-byte on both workstations.
  - Re-verified on 2026-11-28 by the W3-02 harness (file hash, fingerprint, canonical order and sibling-manifest agreement).
  - The versions differ only in 12 rows of derived kinematic columns, and clustering inputs are bit-identical (`evidence-register.md` §2.1, `CLM-ING-07`/`CLM-ING-08`).

## Week 3 Completion Summary (Track A)
- **W3-02A (PR #8):** `manifest.json` provenance, canonical row-order verification, `aegismar-logical-v1` fingerprint, and the read-only `aegismar fingerprint` CLI (ADR-011).
- **W3-02 run:** 2026-11-28 at `379ec16`, `git_dirty=false`, on canonical v1.1, with `status = "completed"`.
- **W3-02 correctness:** H3 r7, r8 and r9 match BallTree exactly at 10k / 50k / 100k / full, and all four engines match the 2,000-row brute-force oracle. Recall = precision = ARI = 1.0, with 0 fallbacks.
- **W3-02 runtime:** H3 r8 (total time) is 0.773× at 10k, 0.908× at 50k, 1.004× at 100k (parity) and **1.150×** at full scale (12.4074 s vs 10.7867 s). r7 and r9 are slower than BallTree at all scales.
- **W3-02 memory:** full-scale `tracemalloc` peaks are 225.8 MiB (BallTree) and 233.8 MiB (H3 r8).
- **Write-up:** `w3-02-benchmark-results.md`, recorded as evidence claim `CLM-CLU-07`.
- The 2026-11-25 next-gate items (W3-02A, the v1.1 regeneration, and the reconciliation of `evaluation-protocol.md` §2.3 through the locked W3-02 protocol) are all done.

## Week 4 Completion Summary (Track A)
- **W4-01 (PR #17):** per-vessel stay-point extraction, layered 2025-01-01 anchorage classification and berth exclusion with the allowlisted `data/reference/` GeoJSONs (ADR-012; no AIS-derived geometry).
- **W4-02 (PR #20):** `aegismar.staypoint.analytics` and `aegismar anchorages`: designated-anchorage dwell metrics by unique `MMSI` (no sub-zone/overlay double counting) and `CANDIDATE_INFORMAL_WAITING_ZONE` DBSCAN clustering of undesignated stays (at least 2 distinct MMSIs). Candidate zones are unconfirmed and can be marinas or berth-coverage gaps.
- **Not yet registered:** empirical v1.1 stay-point and anchorage results and the W4-01 claim (b) berth-completeness audit. Register them in `evidence-register.md` from a clean committed SHA.

## Week 5 Progress (Track A)
- **W5-01 (PR #21 `9a4d191`, merged):** `aegismar.storage.duckdb_engine` (`AegisMarDuckDB`, new `duckdb` dependency): `ais_observations` view over canonical Parquet, validated W4-02 stay-point and anchorage layers (only `primary_zone_totals` rows are additive), cluster assignments with a precomputed noise-free `clusters` table, an optional consumer-side `vessel_anomaly_v1` validator and loader (no Track B import), and read-only GeoJSON builders. Local latency over 120k synthetic rows: median ~10–12 ms (< 50 ms gate).

## Week 6 Progress (Track A)
- **W6-01 (PR #22 `c32d5e9`, merged):** `aegismar.api` (`src/aegismar/api/main.py`, new `fastapi` and `uvicorn` dependencies; `httpx` in `dev` for `TestClient`): stateless GET-only service over `AegisMarDuckDB` with `/health`, `/api/v1/clusters`, `/api/v1/anchorages` (only `primary_zone_totals` zones are additive) and `/api/v1/anomalies` (empty collection when no export is loaded, `503` when a configured export fails validation), plus `aegismar serve` (default `127.0.0.1:8000`). Tests: `tests/unit/test_api.py`.

## Week 7 Progress (Track A)
- **W7-01 (PR #26 `14c56c1`, merged 2026-12-06):** zero-build-step map dashboard in `src/aegismar/ui/` (vanilla HTML/CSS/JS; Leaflet 1.9.4 vendored with its BSD-2-Clause licence, no CDN; `.gitattributes` keeps the vendored files byte-for-byte so the pinned hashes hold on every OS) served at `/` by `aegismar serve` (`--no-ui` turns it off; static assets under `/ui`, GET only). Layer toggles, filters, feature inspection with anomaly factor breakdowns, and caveats for `flag_only_not_additive` zones, unconfirmed informal candidates and the `vessel_anomaly_v1` layer (including a "no export loaded" notice). `/health` and `/api/v1/*` are unchanged. Tests: `tests/unit/test_ui.py`.
- **W7-01 polish (PR #27 `91db33d`, merged 2026-12-06; `main` CI run 47619277466 passed):**
  - Basemap: OpenStreetMap tiles were blocked (`403 Access blocked`) because the page sends `Referrer-Policy: no-referrer` and the OSM tile usage policy requires a Referer. Tiles now send the origin only (`strict-origin-when-cross-origin`); the page and API requests still send none. A basemap selector adds "None (offline)", and the map switches to it by itself after repeated tile errors, with the reason shown.
  - Data layers draw on their own canvas in a dedicated pane above the tiles, with fixed zoom limits, resize sync and a "Zoom to data" button. The reported "no data without the basemap" could not be reproduced (headless Chrome rendered all layers with the basemap on, off and blocked), so these changes make rendering independent of the basemap rather than fix a confirmed bug.
  - Anomaly copy reflects the agreed contract (ECDF scores, not probabilities; stationary-heavy incidents; development-day and synthetic-only caveats). Anomalies are coloured and filterable by `motion_state` (client-side).
  - Dark/light theme toggle (saved in `localStorage`, follows `prefers-color-scheme` until chosen; applied before first paint by the same-origin `ui/theme.js`, since the CSP forbids inline scripts) and a subtle animated maritime background (contours and current lines) on the outer chrome only, never over the map; animations stop under `prefers-reduced-motion`. Narrow viewports now scroll the page instead of squeezing the sidebar.
  - `/favicon.ico` is served instead of a 404. A local-only test checks the real W2-01 / W4-02 artifacts serve finite `[lon, lat]` coordinates inside San Pedro Bay.
- **W7-01 close-out (2026-12-06):**
  - Done: the dashboard serves the real W2-01 clusters and W4-02 anchorages; `aegismar serve` without `--anomalies` serves a valid empty anomaly layer and the dashboard shows the "no export loaded" notice (verified). The user's browser retest of basemap off, the dark/light toggle and the outer maritime background is complete (user-reported).
  - Awaited from Track B: the real `vessel_anomaly_v1` export for 2025-01-01 (702 incidents, GeoJSON SHA-256 `56c8c63f…6743`) is awaited from Track B. It is not on the Track A workstation and cannot be generated there: the exporter needs the DEV day `data/processed/lalb_20250108/cleaned_ais.parquet` and the frozen R1 artefacts in `experiments/outputs/anomaly/ml05_validation/`, neither of which is present. Once received, serve it with `aegismar serve --anomalies <path>/vessel_anomaly_v1.geojson`; the consumer validator checks it at load (`503` with the reason if it fails).
  - Known artifact gap: the local W2-01 cluster artifact (`experiments/outputs/w2_01_lalb_balltree/cluster_assignments.parquet`, 2026-11-18, 143,124 input rows) was produced from the 2025-01-01 v1.0 Parquet, before v1.1, and records no input hash. Clustering inputs are bit-identical between v1.0 and v1.1, but W7-02 regenerates clusters from v1.1 so every layer traces to `bdde2581…af48`. The W4-02 anchorage outputs already record the v1.1 hash.
- **W7-02 (PR #29 `cf445b9`, merged 2026-12-07; `main` CI run 47855650558 passed):** `tests/integration/test_pipeline.py` (11 deterministic tests over a synthetic day: `ingest` → `cluster` (BallTree and H3) → `anchorages` → read-only API and dashboard, with `--anomalies` omitted and with a synthetic contract-valid `vessel_anomaly_v1` fixture). `aegismar cluster` now records the input SHA-256, logical fingerprint, row count and `max_rows` in `clustering_summary.json`. Full-scale evidence in `docs/04-development/w7-02-e2e-verification.md`: raw CSV re-ingest is byte-identical to v1.1; the W2-01 clusters were regenerated from v1.1 with the input hash recorded (241 clusters, table-equal to the earlier artifact), which closes the W7-01 artifact gap; H3 r8 full-scale parity PASS; W4-02 outputs reproduce byte for byte; API and headless-dashboard timings are single-run smoke records, not performance claims.
- **Still open after W7-02:** dashboard smoothness on a real browser and GPU (not measured). Not implemented: vessel-track layer (no API endpoint). The real 2025-01-01 Track B export was received on 2026-12-07 and is served by the API (W8-01 results §5); the dashboard was not re-checked in a browser.

## Week 8 Progress (Track A)
- **W8-01 (completed 2026-12-09):** harness `aegismar.benchmarking.w8_01` and runner `experiments/benchmarks/w8_01_benchmark.py` (PR #31 `e324f74`).
- **Primary run (Kishakya):**
  - Provenance: `main` `e324f74`, `git_dirty: false`. Host: Windows-10-10.0.26300, Intel64 Family 6 Model 154, 16 logical CPUs, CPython 3.11.9. AC power is operator-reported and not recorded in the JSON or log.
  - Run: 2,167.57 s, exit 0, all 8 integrity checks passed. Served anomaly export `56c8c63f…6743`.
  - H3 r8 vs BallTree (total time, Holm-adjusted): 0.886× at 10k, 0.992× at 50k (not significant), **1.141×** at 100k, **1.266×** at full scale. ARI = 1.0 and 0 fallbacks.
- **Secondary run (2026-12-07):** AMD host on battery, `b64ef4f` + uncommitted harness, 7,807 s. H3 r8 wins only at full scale (1.067×), so the crossover scale depends on the host. Use its ratios for comparison only, never its absolute seconds.
- **Records:** both result records are git-ignored and stay untracked. Kisha's files are at `experiments/outputs/w8_01_benchmark_results.json` and `w8_01_run.log.txt`; the Dec 7 files are in `experiments/outputs/w8_01/`.
- **W8-02 (completed 2026-12-30):** reproducibility package [`scripts/reproduce.py`], final empirical evaluation report [`docs/04-development/w8-02-evaluation-report.md`], seven figures [`docs/assets/w8-02/fig1–fig7.png`]. Stale docs reconciled: `milestones.md` (W8-02 Completed), `roadmap.md` (v2.6, 500k deferral, W8-02/W8-03 alignment), `PROJECT_STATE.md`, `README.md`, `CHANGELOG.md`, `docs/04-development/development-log.md`.

## Track B Completion Summary (2026-12-05)
- **ML-05 evaluation (PR #12):** single final test-day evaluation run 2026-12-04 at `f614fc3`: H-ML1 supported, H-ML2 not established. Never re-run (ML-03 §3.4). Datasets and hashes: `evidence-register.md` §2.2.
- **ML-05 export (PR #24 `aded963`):** `aegismar.anomaly.export` and `experiments/anomaly/ml05_export_incidents.py` export R1 incidents as `vessel_anomaly_v1` GeoJSON using only the frozen R1 model and threshold (tag `ml05-freeze-v1`). The 2025-01-01 export (run at `2a96f01`, clean tree; 702 incidents, 208 vessels; GeoJSON SHA-256 `56c8c63f…6743`, git-ignored) passes the producer validator and the W5-01 consumer validator with 0 errors and loads 702 rows.
- **ADR-010 sign-off:** both track leads agreed `vessel_anomaly_v1` on 2026-12-05 (ADR-010 §9). Reference: `docs/03-research/vessel-anomaly-v1-contract.md`. Changes need both leads and a joint PR.
- **ML-01 (`9082679`):** literature review, 25 references.

## Active Next Gate
1. **Track A — Week 8:** `W8-01` completed (PR #31, evidence-grade run 2026-12-09). `W8-02` completed 2026-12-30 (report + figures + reproduction script; H1 stated as host-dependent — the crossover scale moved between the two hosts). No further Track A gates planned. Benchmark re-runs need explicit approval in the task prompt.
2. **Carried item:** a real-browser check of the dashboard's anomaly layer on the 2025-01-01 export (deferred past W8-02). The API already serves the export (`aegismar serve --anomalies <export>`); its scores are relative indices, not probabilities.
3. **Track B:** all planned milestones are complete. Any further work (new export days, contract changes) needs agreement under ADR-010.
4. **Release:** tag `v0.1.0` only after a release PR (e.g. PR #34) merges into `main` and `scripts/reproduce.py --release-check` passes on a clean tree; never force-push; never tag from a dirty tree.
