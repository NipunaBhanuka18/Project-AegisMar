# `vessel_anomaly_v1` Output Contract

**Status:** Agreed v1. Signed off by both track leads on 2026-12-05 under [ADR-010](../02-architecture/decisions/ADR-010-separate-integrated-behavioral-ml-workstream.md).  
**Producer:** Track B (Kishakya): [`src/aegismar/anomaly/export.py`](../../src/aegismar/anomaly/export.py), CLI [`experiments/anomaly/ml05_export_incidents.py`](../../experiments/anomaly/ml05_export_incidents.py) (PR #24).  
**Consumer:** Track A (NipunaBhanuka18): W5-01 `load_vessel_anomalies` in [`src/aegismar/storage/duckdb_engine.py`](../../src/aegismar/storage/duckdb_engine.py) and the W6-01 endpoint `GET /api/v1/anomalies` in [`src/aegismar/api/main.py`](../../src/aegismar/api/main.py).  
**Milestone:** ML-05 ([milestones](../04-development/milestones.md)).

This page is the reference for the GeoJSON that Track B hands to the platform. It replaces the provisional
draft in [`vessel-behavior-ml.md` §10.2](vessel-behavior-ml.md#10-canonical-integration-contracts), whose
synthetic example uses older field names.

> [!IMPORTANT]
> **Read before showing scores to users.**
> - `anomaly_score` and every `*_score` are **ECDF percentiles against clean DEV-train windows, not
>   probabilities** (`score_semantics = relative_anomaly_index_non_probabilistic`). A score of 0.99 means
>   "more extreme than 99% of clean training windows of the same motion state on this factor", not "99%
>   likely to be an anomaly".
> - **Most incidents are on stationary vessels.** About 92% of R1's flagged windows on clean test-day vessels
>   were stationary ([ML-05 results §8](ml-05-evaluation-results.md)), likely position/speed jitter at berth or
>   anchor (not verified). Filter or style by `motion_state`.
> - Detection quality was measured **only on synthetic perturbations**; no real incident labels exist.

---

## 1. What an incident is

1. R1 scores every 30-minute window (10-minute step) of every vessel ([ML-02 §8](ml-02-feature-spec.md)).
2. A window is **alerted** when its R1 composite score is at least the frozen threshold
   `r1_threshold` (0.97447…, tag `ml05-freeze-v1`).
3. Alerted windows of the same vessel whose time spans overlap are merged into one **incident**, with the
   [ML-03 §6.4](ml-03-evaluation-protocol.md) rule: a window starting at or after the current incident's end
   opens a new incident.
4. Each incident becomes one GeoJSON `Feature`; one dataset day becomes one `FeatureCollection`.

Only the frozen R1 model and threshold are used; nothing is fitted during export. M1/M2 are not exported
(they have no explanation of their own).

---

## 2. Collection (top level)

```json
{ "type": "FeatureCollection", "schema_version": "vessel_anomaly_v1", "metadata": { ... }, "features": [ ... ] }
```

### 2.1 `metadata`

| Key | Type | Meaning |
|---|---|---|
| `experiment_id` | str | `"EXP-ML05-EXPORT"` |
| `generated_utc` | str | Export time, `YYYY-MM-DDTHH:MM:SSZ` |
| `day` | str | Dataset day, `YYYY-MM-DD` |
| `input` | object | `path` (POSIX, repo-relative), `file_sha256`, `content_fingerprint_sha256` of the cleaned Parquet |
| `model_id` | str | `"aegismar_r1_rules"` |
| `model_version` | str | Freeze tag, `"ml05-freeze-v1"` |
| `freeze_commit` | str | Commit of the frozen models and thresholds (`9ee56b4…`) |
| `r1_threshold` | float | Frozen R1 alert threshold |
| `incident_rule` | str | Human-readable merge rule |
| `feature_spec` | str | `"ml-02-v1.0"` |
| `git` | object | `commit`, `branch`, `dirty` of the producing code. The CLI refuses a dirty tree unless `--allow-dirty` is passed (development only). |
| `note` | str | Plain-language caveats (not evaluation results; stationary share; development-day calibration) |

The W5-01 consumer requires the 11 keys other than `r1_threshold` and tolerates extra keys.

---

## 3. Feature

- `id` equals `properties.incident_id`.
- `geometry` is a `LineString` through the incident's observations in time order, with consecutive duplicate
  positions removed; it is a `Point` when the incident has a single distinct position. Coordinates are
  `[longitude, latitude]` (RFC 7946).

### 3.1 `properties`

| Key | Type | Null? | Meaning |
|---|---|---|---|
| `schema_version` | str | no | `"vessel_anomaly_v1"` |
| `incident_id` | str | no | `INC-YYYYMMDD-<mmsi>-<nnn>`, `nnn` = 1-based incident number of that vessel on that day (3+ digits); unique in the collection |
| `mmsi` | str | no | Exactly 9 digits, kept as a string (leading zeros preserved) |
| `vessel_name` | str | yes | First non-empty name of the vessel in the day's cleaned file |
| `vessel_type` | int | yes | First non-null AIS ship type of the vessel in the day's cleaned file |
| `transceiver_class` | str | yes | Most frequent class that day (`"A"` / `"B"`) |
| `start_timestamp_utc` | str | no | Start of the first merged window, `YYYY-MM-DDTHH:MM:SSZ` |
| `end_timestamp_utc` | str | no | End of the last merged window; `start <= end` |
| `observation_source_rows` | list[int] | no | `source_row` values of the incident's observations in the day's `cleaned_ais.parquet`, in time order; non-empty |
| `model_id` | str | no | `"aegismar_r1_rules"` |
| `model_version` | str | no | `"ml05-freeze-v1"` |
| `anomaly_score` | float | no | Highest R1 composite score in the incident, in [0, 1] (always ≥ `r1_threshold`) |
| `score_semantics` | str | no | `"relative_anomaly_index_non_probabilistic"` |
| `primary_factor` | str | no | R1 factor group of the highest-scoring window (earliest on ties); one of the 8 groups in §3.2 |
| `factor_contributions` | object | no | Exactly 19 keys, see §3.2 |
| `motion_state` | str | no | `moving`, `stationary` or `unknown` when all merged windows agree, else `mixed` |
| `data_quality_context` | object | no | Exactly 5 keys, see §3.3 |

### 3.2 `factor_contributions`

Each factor group has one `*_score` key: the highest group score over the incident's windows, in [0, 1], or
`null` when the factor never applied (for example kinematic factors on stationary windows). Each window feature
behind a group has one `observed_*` key: its maximum over the incident's windows, in the units of
[ML-02 §8.1](ml-02-feature-spec.md), or `null`. The `*_score` of `primary_factor` is never `null`.

| Factor group (`primary_factor`) | Score key | Observed keys |
|---|---|---|
| `SPEED_DISCONTINUITY` | `speed_discontinuity_score` | `observed_max_abs_delta_sog_kt`, `observed_max_abs_accel_ms2` |
| `SPEED_POSITION_INCONSISTENCY` | `speed_position_inconsistency_score` | `observed_max_speed_disparity_kt`, `observed_max_dr_error_ratio` |
| `COURSE_CHANGE` | `course_change_score` | `observed_max_abs_rot_deg_s` |
| `LATERAL_DRIFT` | `lateral_drift_score` | `observed_p90_lateral_drift_deg` |
| `HEADING_REVERSAL` | `heading_reversal_score` | `observed_reversal_share` |
| `REPORTING_GAP` | `reporting_gap_score` | `observed_max_gap_ratio`, `observed_max_unexplained_gap_s` |
| `TRAJECTORY_SHAPE` | `trajectory_shape_score` | `observed_tortuosity` |
| `STATIONARY_DISPLACEMENT` | `stationary_displacement_score` | `observed_stationary_net_displacement_m` |

That is 8 score keys and 11 observed keys.

### 3.3 `data_quality_context`

| Key | Type | Meaning |
|---|---|---|
| `quality_flags_present` | list[str] | Sorted union of ingestion quality flags on the incident's observations (may be empty) |
| `missing_heading_count` | int | Observations with a null heading |
| `average_reporting_interval_s` | float or null | Mean time between consecutive observations (null with a single observation) |
| `n_observations` | int | Equals `len(observation_source_rows)` |
| `n_windows` | int | Number of merged alerted windows |

### 3.4 General rules

- JSON never contains NaN or infinity; missing values are `null`.
- All timestamps are UTC with a `Z` suffix and whole seconds.
- Producer and consumer validators: `aegismar.anomaly.export.validate_vessel_anomaly_v1` (Track B) and
  `aegismar.storage.duckdb_engine.validate_vessel_anomaly_v1` (Track A, a pinned copy plus storage checks; a unit
  test compares its factor groups with `aegismar.anomaly.rules`). Both return a list of violations; empty means
  valid.

---

## 4. Example: 2025-01-01 export

Produced from commit `2a96f01` with a clean tree, on the canonical v1.1 day
(`data/processed/lalb_20250101_v1_1/cleaned_ais.parquet`, SHA-256 `bdde2581…af48`). Output:
`experiments/outputs/anomaly/ml05_export/20250101_final/` (git-ignored).

| | Value |
|---|---|
| Windows scored / alerted | 37,932 / 2,009 |
| Incidents / vessels | 702 / 208 |
| `motion_state` | stationary 614, mixed 49, moving 39 |
| `primary_factor` | REPORTING_GAP 358, STATIONARY_DISPLACEMENT 214, SPEED_POSITION_INCONSISTENCY 103, TRAJECTORY_SHAPE 19, SPEED_DISCONTINUITY 3, HEADING_REVERSAL 3, COURSE_CHANGE 1, LATERAL_DRIFT 1 |
| `transceiver_class` | A 484, B 218 |
| Geometry | 698 LineString, 4 Point |
| `anomaly_score` | min 0.9746, median 0.9937, max 1.0 |
| Incident length | 30 to 690 min (median 50); 1 to 66 windows (median 3) |
| Null `vessel_name` / `vessel_type` | 12 / 15 incidents |
| Producer validator | 0 violations |
| GeoJSON SHA-256 | `56c8c63f630859f3ad7ded4f320fb269004baef38a4ecbd7ad0d63a9ef696743` |

**Consumer check (2026-12-05):** this file was loaded with the W5-01 code on `main` (`5eb4edc`):
`validate_vessel_anomaly_v1` reported 0 errors, `load_vessel_anomalies` loaded 702 rows, and
`anomalies_geojson()` returned 702 features.

**Explanations:** every exported incident (702 of 702) has a non-null `primary_factor` with a non-null score,
so every exported alert carries a physical explanation.

**Development-day caveat:** 2025-01-01 is a development day. R1 was calibrated on DEV-train windows, and 515 of
the 702 incidents belong to DEV-train vessels, so this file is for the platform demo, not an evaluation result.
The test days (2025-01-14, 2025-01-22) are refused by the exporter.

### 4.1 Sample feature

A stationary incident whose primary factor is a reporting gap (coordinates shortened):

```json
{
  "type": "Feature",
  "id": "INC-20250101-538003274-004",
  "geometry": {"type": "LineString", "coordinates": [[-118.21583, 33.73624], "...", [-118.21622, 33.73607]]},
  "properties": {
    "schema_version": "vessel_anomaly_v1",
    "incident_id": "INC-20250101-538003274-004",
    "mmsi": "538003274",
    "vessel_name": "MATSON OAHU",
    "vessel_type": 79,
    "transceiver_class": "A",
    "start_timestamp_utc": "2025-01-01T11:55:00Z",
    "end_timestamp_utc": "2025-01-01T12:45:00Z",
    "observation_source_rows": [63302, 63947, 64194, 63995, 64360, 64608, 64991, 65298, 65820, 65877],
    "model_id": "aegismar_r1_rules",
    "model_version": "ml05-freeze-v1",
    "anomaly_score": 0.9957233795155791,
    "score_semantics": "relative_anomaly_index_non_probabilistic",
    "primary_factor": "REPORTING_GAP",
    "factor_contributions": {
      "speed_discontinuity_score": null,
      "speed_position_inconsistency_score": 0.9857750289911094,
      "course_change_score": null,
      "lateral_drift_score": null,
      "heading_reversal_score": null,
      "reporting_gap_score": 0.9957233795155791,
      "trajectory_shape_score": null,
      "stationary_displacement_score": 0.9525827240298772,
      "observed_max_abs_delta_sog_kt": null,
      "observed_max_abs_accel_ms2": null,
      "observed_max_speed_disparity_kt": null,
      "observed_max_dr_error_ratio": 1.0276196246647638,
      "observed_max_abs_rot_deg_s": null,
      "observed_p90_lateral_drift_deg": null,
      "observed_reversal_share": null,
      "observed_max_gap_ratio": 15.974683544303797,
      "observed_max_unexplained_gap_s": 531.0,
      "observed_tortuosity": null,
      "observed_stationary_net_displacement_m": 42.815437038998176
    },
    "motion_state": "stationary",
    "data_quality_context": {
      "quality_flags_present": [],
      "missing_heading_count": 0,
      "average_reporting_interval_s": 320.22222222222223,
      "n_observations": 10,
      "n_windows": 3
    }
  }
}
```

**How to read it:** the vessel was stationary for the whole incident. R1 alerted mainly on a reporting gap
(the largest gap was about 16 times the median interval for its transceiver class and motion state, and the
largest gap not covered by a feed-wide receiver outage was 531 s; ML-02 F10/F11), with high scores also for
speed/position inconsistency and stationary displacement (about 43 m net drift).

---

## 5. How to regenerate

```bash
uv run python experiments/anomaly/ml05_export_incidents.py \
    --input data/processed/lalb_20250101_v1_1/cleaned_ais.parquet \
    --dev-input data/processed/lalb_20250101_v1_1/cleaned_ais.parquet \
                data/processed/lalb_20250108/cleaned_ais.parquet \
    --output experiments/outputs/anomaly/ml05_export/<new-folder>
```

The CLI refuses to run when:
- a frozen artefact (`thresholds.json`, `models/r1.pkl` in `experiments/outputs/anomaly/ml05_validation/`)
  does not match its recorded SHA-256;
- the input is a test day (the ML-03 test-day firewall);
- the DEV partition rebuilt from `--dev-input` differs from the frozen partition;
- the output file already exists;
- the working tree has uncommitted changes (unless `--allow-dirty`).

Serve it with the W6-01 API: `uv run aegismar serve --anomalies <path to vessel_anomaly_v1.geojson>` (or set
`AEGISMAR_API_ANOMALIES` to that path). `GET /api/v1/anomalies` accepts `min_score` and `mmsi` filters. Without a file,
`/api/v1/anomalies` returns a valid empty collection (`anomaly_layer_available: false`); a file that fails
validation makes the endpoint answer `503`.

---

## 6. Changing the contract

Any change to field names, types, nullability or meaning needs agreement from both track leads and a joint PR
(ADR-010), a new `schema_version` for breaking changes, and matching updates to both validators and this page.
