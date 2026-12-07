# W7-02 End-to-End Pipeline Verification (Track A)

**Milestone:** W7-02 End-to-End Pipeline Integration & Verification ([milestones.md](milestones.md))  
**Run date:** 2026-12-06 (UTC 13:16–13:19, local workstation, Windows 11, Python 3.11.9 via `uv`)  
**Branch / base:** `feat/clu-w7-02-e2e-pipeline` from `main` `13e70c0` (PR #28). The full-scale run used the working tree with one uncommitted change: the `cluster` input-provenance fields in `src/aegismar/cli.py` (§2). No other code differed from `13e70c0`. That change was committed as `df83d01` and merged into `main` in PR #29 (`cf445b9`, 2026-12-07).  
**Outputs:** `experiments/outputs/w7_02_e2e/` (git-ignored, never committed; hashes in §3).

## 1. Scope

This milestone checks that data flows from the raw NOAA CSV through every Track A stage to the dashboard:

`ingest` (raw CSV → canonical Parquet + manifest) → `fingerprint` / `verify-parity` → `cluster` (BallTree ST-DBSCAN) → `anchorages` (W4-02 stay-points and dwell) → `serve` (W5-01 DuckDB store, W6-01 API, W7-01 dashboard).

The run does two things:

- It regenerates the W2-01 clusters from canonical v1.1 (`bdde2581…af48`) with the input hash recorded. This closes the gap carried from W7-01.
- It records full-scale (143,124-row) stage and API timings.

The real Track B `vessel_anomaly_v1` export for 2025-01-01 has still not arrived, and W7-02 does not wait for it. The anomaly layer is verified two ways: empty (`--anomalies` omitted) at full scale, and a contract-valid synthetic fixture in the integration tests.

## 2. Code change: cluster input provenance

`aegismar cluster` now writes the input's identity into `clustering_summary.json` → `metadata`:

- `input_file_sha256`
- `input_content_fingerprint_sha256`, `input_content_fingerprint_version` and `input_row_count` (`aegismar-logical-v1`, ADR-011)
- `max_rows`
- `input_parquet_path` (already recorded before this change)

If the input schema is outside the fingerprint's supported set, the run still completes. It records `input_content_fingerprint_sha256: null` and the reason in `input_content_fingerprint_error`.

## 3. Full-scale results (2025-01-01 LA/LB, 143,124 rows)

Commands (repository root; outputs to the git-ignored `experiments/outputs/w7_02_e2e/`):

```bash
uv run aegismar fingerprint -i data/processed/lalb_20250101_v1_1/cleaned_ais.parquet --json
uv run aegismar ingest -i data/raw/sample_lalb_20250101.csv -o experiments/outputs/w7_02_e2e/ingest
uv run aegismar fingerprint -i experiments/outputs/w7_02_e2e/ingest/cleaned_ais.parquet --json
uv run aegismar cluster -i data/processed/lalb_20250101_v1_1/cleaned_ais.parquet -o experiments/outputs/w7_02_e2e/clusters_balltree
uv run aegismar verify-parity -i data/processed/lalb_20250101_v1_1/cleaned_ais.parquet
uv run aegismar anchorages -i data/processed/lalb_20250101_v1_1/cleaned_ais.parquet -o experiments/outputs/w7_02_e2e/anchorages
```

### 3.1 Stages

Wall time is the full process (including `uv run` start-up and imports). Internal timings are the ones the CLI reports itself.

| Stage | Result | Wall time | Internal timing |
|---|---|---|---|
| `fingerprint` v1.1 | file `bdde2581…af48`, logical `d8a619f7…c2cf`, 143,124 rows × 19 columns, canonical order verified | 4.88 s | – |
| `ingest` raw CSV | 143,156 scanned → 143,124 accepted; 0 hard-invalid, 32 duplicates coerced, 8 timestamp conflicts, 362 MMSIs; schema `noaa_2025` | 7.73 s | 5.34 s processing |
| `fingerprint` re-ingested Parquet | **file SHA-256 `bdde2581…af48` and fingerprint `d8a619f7…c2cf`: byte-identical to canonical v1.1** | 3.54 s | – |
| `cluster` (BallTree, eps 300 m / 900 s, min_samples 5) | 143,124 input, 8 excluded (timestamp-position conflicts), 143,116 analysed; **241 clusters**; 136,276 core / 934 border / 5,906 noise; accounting check passed | 48.16 s | build 0.090 s, query 35.375 s, clustering 8.287 s, total 43.752 s; peak `tracemalloc` 225.83 MB |
| `verify-parity` (H3 r8 vs BallTree, all rows) | 13,188,256 CSR edges each; indptr, indices, cluster count, roles and labels **all PASS**; 0 fallbacks; `empirical_regional_calibrated` | 68.12 s | BallTree query 15.745 s, H3 query 14.329 s (1.10×) |
| `anchorages` (W4-02 defaults) | 1,070 stay-points; designated 59 stays / 28 unique MMSIs (B 20, D 9, E 7, F 18, G 5); 388 berthed stays / 123 vessels excluded; 9 candidate informal zones (595 of 623 undesignated stays; 5 rejected by the unique-vessel threshold) | 4.77 s | – |

The SHA-256 values of `data/raw/sample_lalb_20250101.csv` (`42e4f766…eac8`), v1.0 (`4a7ca719…e88b`) and v1.1 (`bdde2581…af48`) are identical before and after the run. Nothing under `data/` was written.

The `cluster` timings come from a single run, not a benchmark. The query time (35.4 s) is higher than the W3-02 protocol measurement (`w3-02-benchmark-results.md`), which used controlled trials. Use W3-02 and W8-01 for runtime claims, not this table.

### 3.2 Provenance and agreement with earlier artifacts

- The regenerated `clustering_summary.json` metadata records `input_file_sha256 = bdde2581…af48`, `input_content_fingerprint_sha256 = d8a619f7…c2cf`, `input_row_count = 143124` and `max_rows = null`.
- The regenerated `cluster_assignments.parquet` is **table-equal** (all seven columns) to the 2026-11-18 W2-01 artifact `experiments/outputs/w2_01_lalb_balltree/cluster_assignments.parquet`, which was built from v1.0. This is direct evidence for `CLM-ING-08` (clustering inputs are bit-identical between v1.0 and v1.1). The W2-01 artifact was not modified.
- The four regenerated anchorage outputs are **byte-identical** to `experiments/outputs/w4_02_anchorages/`.

Output SHA-256 (`experiments/outputs/w7_02_e2e/`, local only):

| File | SHA-256 |
|---|---|
| `ingest/cleaned_ais.parquet` | `bdde2581302270a9e2c99a1a7aa1819a0bd1a24fbf6384458cfd8a81229eaf48` |
| `ingest/manifest.json` | `e9d46741fba1ab0a5b682ef8d6d6dfbe2c4f2d6dd4e41061e9e882a58b581f5e` |
| `clusters_balltree/cluster_assignments.parquet` | `ae79cb41b5b5e84fb804e4883d169eab871265d93c3d7c06e9ec1de24e052f46` |
| `clusters_balltree/clustering_summary.json` | `044dae6e86ff479aef5cc65ac5081c0713f235aa750ea8a6ea1faea36fdf09fa` |
| `clusters_balltree/clusters_preview.geojson` | `ae6bcd8d7b63e0b07f951a59f60b7069233a872c6c3cd95f38bdf0b063ab0a76` |
| `clusters_balltree/clusters_map.html` | `34e3afb176c72740f3c524002e4fc0909e7f25a5950b4410dcb3016d104991f8` |
| `anchorages/anchorage_metrics.json` | `f01430b7f1ddfc73a92adf56e2a2feaec1aa88a1520c8fc377b7f13b4c3bbfa5` |
| `anchorages/designated_anchorages.geojson` | `8ec583b25052e9b84a5e713aa21c71eab2c13efca6117ff0ead2cb4e75c428b9` |
| `anchorages/candidate_informal_zones.geojson` | `4f3611f5021ef30f790d1ee205fd4dba3bbacafc23d4f3f9dc88dae779e43675` |
| `anchorages/stay_points.geojson` | `ede8f8fed7ecf3d02ba2d5149b18ecf3988393e7e80c168cb3878342e05c3499` |

`clustering_summary.json` contains run timings, so its hash changes on every run. The other cluster and anchorage outputs are deterministic.

### 3.3 API and dashboard over the full-scale artifacts (`--anomalies` omitted)

Store load: `build_store` (W4-02 GeoJSON + 143,116-row assignment Parquet + empty anomaly layer) **0.258 s**, no load errors. App start-up, including the store, took 0.362 s.

**In-process timing** (`fastapi.testclient.TestClient`, 10 requests per endpoint):

| Endpoint | Median | Min | Max | Bytes | Features |
|---|---|---|---|---|---|
| `GET /health` | 19.1 ms | 18.1 ms | 25.1 ms | 362 | `status: ok`, 6 layers |
| `GET /api/v1/clusters` (hull) | 267.6 ms | 206.3 ms | 338.6 ms | 140,989 | 241 |
| `GET /api/v1/clusters?geometry=centroid` | 31.1 ms | 29.5 ms | 36.1 ms | 103,447 | 241 |
| `GET /api/v1/anchorages` | 30.3 ms | 29.0 ms | 93.4 ms | 192,202 | 31 (22 designated + 9 informal) |
| `GET /api/v1/anomalies` | 12.1 ms | 10.0 ms | 12.8 ms | 235 | 0 (`anomaly_layer_available: false`) |
| `GET /` (dashboard) | 4.3 ms | 3.9 ms | 9.4 ms | 6,321 | – |

**Live HTTP check:** `aegismar serve --port 8765 --anchorages-dir … --cluster-assignments …` (uvicorn), measured with `curl`, 3 requests per endpoint:

| Endpoint | Status | Time per request |
|---|---|---|
| `/health` | 200 | 21–28 ms |
| `/api/v1/clusters` (hull) | 200 | 275–313 ms |
| `/api/v1/clusters?geometry=centroid` | 200 | 36–46 ms |
| `/api/v1/anchorages` | 200 | 35–38 ms |
| `/api/v1/anomalies` | 200 | 14–16 ms |
| `/` | 200 | 10–13 ms |
| `/ui/app.js` | 200 | 12–68 ms |
| `POST /api/v1/clusters` | 405 | – |

**Headless browser render:** Chrome `--headless=new`, 1500×950, with every host except `127.0.0.1` resolving to "not found", so the run is offline. The dashboard rendered and showed:

- The API status "ok · read-only" with all six layers.
- "241 clusters · noise points excluded: 5,906".
- "22 zones (16 primary_zone_totals, 6 flag-only)" and "9 unconfirmed candidates".
- Anchorage totals of 59 additive stays and 595 candidate informal stays, matching the CLI and the API.
- The anomaly notice "no vessel_anomaly_v1 export loaded (empty layer)".
- The basemap fallback "OpenStreetMap tiles failed to load (4 errors …). Switched to no basemap; data layers are unaffected".

The screenshot shows the cluster hulls and anchorage polygons drawn over San Pedro Bay. The screenshot is local only and not committed.

Timing scope: all figures come from one workstation on one day, with no warm-up control or statistics. They are a smoke-level record, not a performance claim.

## 4. Automated integration tests (`tests/integration/test_pipeline.py`)

The tests generate one deterministic synthetic day (217 rows, 6 MMSIs, no RNG) under `tmp_path` and run it through the real CLI entry point and the API. They need no data from `data/raw` or `data/processed`. They read the committed ADR-012 reference GeoJSONs.

| Test | Checks |
|---|---|
| `test_reference_sites_fall_where_the_fixture_expects` | The fixture's anchor site lies only in anchorage F; the informal site lies in no anchorage |
| `test_ingest_produces_canonical_parquet_and_manifest` | Row count, canonical order, manifest counts |
| `test_pipeline_is_deterministic_across_runs` | A second full run gives identical Parquet bytes, equal assignment tables, equal cluster counts and equal anchorage features |
| `test_cluster_summary_records_input_provenance` | The summary's SHA-256, fingerprint, row count and `max_rows` match the ingested Parquet |
| `test_clusters_cover_stationary_vessels_and_leave_transit_as_noise` | Stationary vessels are clustered; the co-located anchored pair shares a cluster; the transit vessel is noise |
| `test_static_cluster_map_is_self_contained_offline` | `clusters_map.html` is inline SVG with no `http(s)://`, `<script>`, `<link>`, `<iframe>`, `@import` or `url(` |
| `test_h3_provider_matches_balltree_end_to_end` | `--provider h3` gives assignments identical to BallTree |
| `test_anchorage_outputs_classify_designated_and_informal_stays` | Two stays in primary zone F; three `CANDIDATE_INFORMAL_WAITING_ZONE` stays |
| `test_api_serves_pipeline_outputs_without_anomalies` | `/health` ok; cluster count matches the summary; centroids lie in the study box; zone F has 2 stays / 2 MMSIs; additive and informal totals; anomalies empty (`anomaly_layer_available: false`) |
| `test_api_serves_contract_valid_anomaly_fixture` | A `vessel_anomaly_v1` fixture citing real `source_row` values of the ingested day loads; the served collection passes `validate_vessel_anomaly_v1`; `min_score` and `mmsi` filters work |
| `test_api_and_dashboard_are_read_only_over_pipeline_artifacts` | `/` serves HTML; GET returns 200 and POST returns 405 on every data route; all pipeline artifacts and the anomaly file have the same SHA-256 before and after serving |

`tests/unit/test_cli.py::test_cli_cluster_records_input_hashes_and_tolerates_unfingerprintable_schema` covers the new provenance fields and the fingerprint-error fallback.

The anomaly fixture is synthetic and labelled as such in its metadata. It is not the Track B export and says nothing about detection quality.

## 5. Verification checklist

- [x] Raw CSV → Parquet ingest reproduces canonical v1.1 byte for byte (`bdde2581…af48`)
- [x] Fingerprint of v1.1 matches the documented logical fingerprint (`d8a619f7…c2cf`)
- [x] W2-01 clusters regenerated from v1.1, with the input SHA-256 and fingerprint recorded in `clustering_summary.json`
- [x] Regenerated clusters equal the earlier W2-01 artifact (241 clusters; 136,276 / 934 / 5,906)
- [x] H3 r8 vs BallTree full-scale parity PASS (0 fallbacks)
- [x] W4-02 anchorage outputs regenerated from v1.1 and byte-identical to the existing artifacts
- [x] The API serves all layers from the full-scale artifacts with no load errors; it is read-only (POST 405)
- [x] Without `--anomalies`: a valid empty `vessel_anomaly_v1` layer and the dashboard "no export loaded" notice
- [x] With a contract-valid `vessel_anomaly_v1` fixture: loads, validates and filters (integration test)
- [x] Dashboard renders the full-scale layers from the local API with the basemap blocked (headless Chrome, offline)
- [x] Static map artifact (`clusters_map.html`) is self-contained and works offline (integration test)
- [x] Immutable datasets unchanged (SHA-256 before and after)
- [x] Pipeline is deterministic end to end (integration test; full-scale Parquet and anchorage bytes reproduce)
- [ ] Anomaly layer on the real 2025-01-01 Track B export (702 incidents, `56c8c63f…6743`): **still awaited from Track B**; not on this workstation
- [ ] Interactive smoothness on a real browser and GPU: not measured. The dashboard draws 241 hulls or centroids, not 143k raw points; the headless render only shows the page draws correctly

## 6. Limitations

- The full-scale run started with the `cli.py` provenance change uncommitted (`git_dirty`). The clustering algorithm and its inputs did not change; the result equals the W2-01 artifact.
- Timings come from single runs, not protocol benchmarks. Multi-trial measurements are W8-01.
- Output artifacts are local and git-ignored. Their hashes are listed in §3.2 so they can be checked again.
