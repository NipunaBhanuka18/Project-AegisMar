# Project AegisMar — Live State Pointer

> **Dated Snapshot — Verify Before Acting**
> Last verified: `2026-12-05` | Verified `main` / `origin/main` SHA: `5eb4edcf8b3689a73fc9642ae498eb9054f10c19` (PR #23 merged)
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
- Track B results: `docs/03-research/ml-05-evaluation-results.md` (ML-05 single final test-day evaluation, 2026-12-04)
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
- **Merged Track B:** `ML-01` profiling (PR #2 `87b9845`), `ML-02` feature spec (PR #3 `c4b9344`), `ML-03` evaluation protocol (PR #4 `b26b319`; amended to v1.2 in PR #13 `379ec16`), Track B doc sync (PR #5 `c088ee4`), `ML-04` trajectory features (PR #6 `95b7e50`), `ML-01` literature review (`9082679`, pushed directly to `main`), `ML-05` detectors, perturbation harness and test-day evaluation (PR #12 `7dd6053`), `ML-05` evaluation results docs (PR #19 `7adeaa2`).
- **Merged shared/docs:** agent continuity (PR #7 `dea008a`), canonical dataset v1.1 reconciliation and safe ingest commands (PR #11 `f7c475b`), post-W6-01 status sync (PR #23 `5eb4edc`).
- **Merged PRs:** #1–#23.
- **Open PRs:** Check GitHub live. As of `2026-12-05`: none open. Branch `feat/clu-w7-01-map-dashboard` (`W7-01` map dashboard) is pending PR review. Track B branch `feat/ml-05-anomaly-export` (`vessel_anomaly_v1` export) exists without a PR. PR #12 was merged with a merge commit, so the freeze commit `9ee56b4` (tag `ml05-freeze-v1`) stays in history.
- **CI Status:** `.github/workflows/ci.yml` (PR #9) runs on pushes and PRs to `main`: ruff, ruff format, mypy, and pytest with coverage ≥ 85% (`--cov-fail-under=85`). GitGuardian also runs on PRs. Latest `main` push run (run 47513851610, `5eb4edc`, 2026-12-05): **success**, 560 passed and 1 skipped (561 tests), 97.64% coverage. Local run on the W7-01 branch (based on `5eb4edc`): 594 passed, 97.65% coverage.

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
- **W7-01 (branch `feat/clu-w7-01-map-dashboard`, pending PR review):** zero-build-step map dashboard in `src/aegismar/ui/` (vanilla HTML/CSS/JS; Leaflet 1.9.4 vendored with its BSD-2-Clause licence, no CDN) served at `/` by `aegismar serve` (`--no-ui` turns it off; static assets under `/ui`, GET only). Layer toggles, filters, feature inspection with anomaly factor breakdowns, and caveats for `flag_only_not_additive` zones, unconfirmed informal candidates and the provisional/empty `vessel_anomaly_v1` layer. `/health` and `/api/v1/*` are unchanged. Tests: `tests/unit/test_ui.py`. Not yet measured: 100k+ point rendering on real v1.1 outputs (W7-02). Not implemented: vessel-track layer (no API endpoint).

## Active Next Gate
1. **Track A — Week 7:** review and merge `W7-01`, then `W7-02` end-to-end pipeline integration and verification (raw AIS CSV → Parquet → clustering → stay-points → DuckDB → API → dashboard), including the dashboard rendering check on real v1.1 outputs.
2. **ADR-010 contract review:** agree and sign off the `vessel_anomaly_v1` fields with Track B (branch `origin/feat/ml-05-anomaly-export`, no PR yet). The W5-01 consumer validator pins the provisional contract and adds stricter type and metadata checks that both leads need to confirm.
3. **Track B:** `ML-05` evaluation completed (single final test-day evaluation run 2026-12-04 at `f614fc3`: H-ML1 supported, H-ML2 not established; never re-run, ML-03 §3.4). Remaining ML-05 work: the `vessel_anomaly_v1` incident export, with contract fields to be agreed between the track leads first (ADR-010; consumed by the Track A W5-01 storage layer). Track B evaluation datasets and hashes: `evidence-register.md` §2.2.
