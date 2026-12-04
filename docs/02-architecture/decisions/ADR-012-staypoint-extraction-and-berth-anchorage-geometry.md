# ADR-012: Stay-Point Extraction with Point-in-Time Anchorage Geometry and Berth-Exclusion Reference Infrastructure

**Status:** Accepted (Implementation pending W4-01)  
**Date:** 2026-12-02  
**Deciders:** NipunaBhanuka18 (Project Lead & Primary Researcher)  
**Technical Scope:** Stay-Point & Anchorage Intelligence (Track A, Milestone W4-01; prepares W4-02)  
**Relates to:** [ADR-006](ADR-006-spatiotemporal-neighborhood-semantics.md) (stay-points handle velocity-adaptive dwell), [ADR-010](ADR-010-separate-integrated-behavioral-ml-workstream.md) (Track A boundary), [ADR-011](ADR-011-dataset-provenance-and-content-fingerprinting.md) (provenance discipline)

---

## 1. Context and Problem Statement

W4-01 must separate berthed vessels from vessels at anchor (BR-ANC-01, BR-ANC-02, FR-ANC-01, FR-ANC-02; BRS §6 Rule 3). That needs three things: a stay-point definition, berth geometry, and anchorage geometry. None of the three can be taken from AIS reports or from a single public layer without introducing a known error.

### 1.1 Why AIS navigational status cannot drive classification

- **Null status is the majority.** On the 2025-01-01 LA/LB day, 74,924 of 143,156 sampled pings (52.3%) have a null navigational status ([datasets.md §2](../../03-research/datasets.md), "Null Navigational Status"). This registered figure is the only navigational-status statistic this ADR relies on.
- **Speed shows most pings are stationary.** 90.0% of SOG values are < 0.5 kt, and only 135 of 362 vessels ever reach SOG ≥ 1.5 kt (`CLM-ANO-02`). So for most stationary pings, the AIS status field is the only evidence of berthed versus anchored, and on this day that field is null for most rows.
- **Geography defeats simple rules.** Commercial Anchorages B–E lie *inside* the federal breakwater, alongside terminal basins. A latitude or "outside the breakwater" cut would misclassify them.

### 1.2 Point-in-time regulatory finding

33 CFR § 110.214 was substantively amended **after** the AIS observation date. eCFR's version history (`raw/ecfr_33cfr110.214_versions.json`) lists substantive versions dated 2016-12-27, 2025-09-09 (amendment notice only) and 2025-10-09. The 2025-10-09 version applies **90 FR 43393** (USCG-2023-0868), which:

- moves the **Anchorage F** boundary (four vertices become six; the largest offset of a 2025-01-01 vertex from the amended boundary is **1,391 m**);
- moves the **Anchorage G** boundary (five vertices become six; largest offset **782 m**);
- removes Anchorage A from Table 110.214(c). On 2025-01-01, A was listed in the Table but § 110.214(b)(1) was `[Reserved]`, so it had no boundary.

The current text (2026-11-19 issue) is identical to the 2025-10-09 version. The geometry valid for 2025-01-01 is therefore the **pre-amendment** text.

### 1.3 Verified public source inventory

All sources were downloaded on 2026-12-02 to the git-ignored folder `experiments/outputs/w4_01_geometry_inventory/raw/`. The SHA-256 of every file is in `experiments/outputs/w4_01_geometry_inventory/SHA256SUMS.txt`, and all 42 hashes were re-verified on 2026-12-02. Findings:

- **No public berth polygons exist for either port.** NOAA ENC `BERTHS` in the LA/LB bbox has 296 points, 0 lines and 0 areas. POLA publishes berth *lines* only. The only public POLB berth-related layer is pier *land* boundaries.
- **Long Beach has no public berth lines.** POLB "Port Atlas" has no public endpoint. POLB's public ArcGIS directory lists five services, none of them berths.
- **NOAA ENC is a current chart, not a 2025-01-01 chart.** ENC Direct is rebuilt weekly. Its `ACHARE` F and G polygons carry SORDAT `20250909` (LNM `L-383-2025`) and match the **amended** text to 0.0 m.
- **ENC `LNDARE` is incomplete.** Several reclaimed terminal areas (Pier 400, parts of Terminal Island, Pier T) have no `LNDARE` polygon in the harbour band.

---

## 2. Considered Alternatives

### Alternative A: Use NOAA ENC (`ACHARE`, `BERTHS`, `LNDARE`) as the single geometry source
- **Evaluation:** Rejected for anchorages. ENC F and G are post-amendment (1,391 m and 782 m from the 2025-01-01 legal boundary). ENC Q is up to 365 m and P up to 32 m from the 2025-01-01 CFR vertices. ENC also lacks the six deep-draft sub-anchorages. ENC is **retained** for berth points and pier/wharf lines (Decision 1.3), where no better public source exists.

### Alternative B: Hand-digitize berth and anchorage polygons, or trace them from AIS stationary clusters
- **Evaluation:** Rejected. Hand-digitizing has no provenance and cannot be reproduced. Tracing from the v1.1 AIS clusters is circular: W4-01's output would then be validated against geometry derived from the same data (Decision 1.4).

### Alternative C: Use POLB `Piers` polygons as Long Beach berth or land geometry
- **Evaluation:** Rejected. The layer (`services2.arcgis.com/1vFFls5P7DzC96uN/.../Piers/FeatureServer/14`) states no licence, description or lineage, and is owned by an individual staff account. It was last edited on **2025-01-13**, after the observation date, so its 2025-01-01 state cannot be recovered. It also describes pier land parcels, not berth faces.

### Alternative D: Rebuild anchorages directly from eCFR text
- **Evaluation:** Rejected as the primary source, retained as the verification oracle. Vertex polygons and circles can be rebuilt exactly, but N, P and Q have **shoreline-defined** edges ("thence along the shoreline…") with no coordinates. Rebuilding those would require choosing and documenting a shoreline product, which MarineCadastre has already done to a stated accuracy.

### Alternative E: Classify by navigational status, or by an "inside/outside breakwater" rule
- **Evaluation:** Rejected (§1.1).

---

## 3. Decision

### Decision 1: B-first hybrid geometry sources and provenance contract

#### 1.1 Anchorages: pinned NOAA MarineCadastre, verified against eCFR @ 2025-01-01

- **Source:** NOAA MarineCadastre Anchorages, `https://coast.noaa.gov/arcgis/rest/services/Hosted/Anchorages/FeatureServer/0`, queried over the LA/LB bbox. Raw slice `raw/mc_anchorages_lalb.geojson`, SHA-256 `6c565dc6…5d5c`.
- **Facts:**
  - Last edited 2023-10-27.
  - Hub record modified 2025-12-23.
  - Metadata (InPort 48849) states NAD83 (EPSG:4269) and "compiled to meet 10 meters horizontal accuracy at 95% confidence level". Completeness is "Untested".
  - Lineage: CFR, ENC and RNC.
  - Served in WGS84 Web Mercator and requested as EPSG:4326.
  - Access and use terms are listed in Decision 1.5.
- **Verification oracle:**
  - eCFR point-in-time text for § 110.214 @ 2025-01-01 (`raw/ecfr_33cfr110.214_2025-01-01.xml`, `d16c72c9…`).
  - eCFR point-in-time text for § 110.100 @ 2025-01-01 (`raw/ecfr_33cfr110.100_2025-01-01.xml`, `670bd02f…`).
- **Verified agreement:**
  - **Vertex zones** B, C, D, E, F and G: every CFR vertex is **1.2 m** from the MarineCadastre boundary. This is a uniform offset consistent with a NAD83→WGS84 shift; that cause is inferred, not stated by NOAA.
  - **Explosives circle:** centre 0.1 m off, radius 1,744.0–1,746.2 m (CFR: 1,745 m).
  - **Deep-draft circles:** centres 1.2 m off, radii within 0.6 m.
  - **Q arc:** 25 vertices lie 459.6–476.4 m from the CFR arc centre (CFR: 460 m).
  - **P:** non-shoreline vertices within 6.7 m.
- **Explicit rejection:** live NOAA ENC `ACHARE` is **not** used for any anchorage, and specifically not for F or G (§1.2).
- **Documented uncertainty:**
  - **N** is "shoreward of" a two-point CFR line. MarineCadastre's closing line is up to **55 m** from the CFR endpoints, and both endpoints fall outside the MarineCadastre polygon.
  - **A** has no boundary (`[Reserved]`) and is not modelled.
  - **C-1** (§ 110.100(d)) is absent from MarineCadastre as a separate feature. Its CFR vertices nearly coincide with Anchorage C's (one vertex differs by 0.3″ of latitude), so it is covered by C.

#### 1.2 Layered anchorage schema and output fields

**Output fields.** Each stay-point that is not `BERTHED` gets four anchorage fields:

| Field | Type | Meaning |
|---|---|---|
| `primary_anchorage_zone` | string or null | Exactly one ranked primary zone (table below), or null |
| `special_anchorage_overlay` | string or null | `EXPLOSIVES_ANCHORAGE` when the centroid lies in the § 110.214(b)(11) circle, else null |
| `deep_draft_subzone` | string or null | One of `B-7`, `B-9`, `B-11`, `D-5`, `D-6`, `D-7`, else null |
| `all_matching_anchorages` | sorted list of strings | Every MarineCadastre feature containing the centroid (audit trail) |

`BERTHED` stay-points record `overlapping_anchorage_zone` instead (Decision 2.3).

**Primary zones.** These are mutually prioritized; the lowest rank wins:

| Rank | Group | Zones |
|---|---|---|
| 1–6 | Commercial (§ 110.214) | B, C, D, E, F, G |
| 7–9 | General (§ 110.214) | N, P, Q |
| 10–13 | Special (§ 110.100) | A-2 Part 1, A-2 Part 2, B-1, E-1 |
| 14–15 | Naval explosives (§ 110.215) | Anaheim Bay East, Anaheim Bay West |
| 16 (fallback) | Explosives (§ 110.214(b)(11)) | `EXPLOSIVES_ANCHORAGE`, only where no rank 1–15 zone matches |

**Tie-breaking.**
- The order is fixed by rank and then by zone identifier (lexicographic).
- The only material primary–primary overlap is the **Q × D CFR wedge (10,642.7 m², 0.23% of Q)**. D wins because rank 3 < rank 9.
- The remaining primary pairs only share edges, with negligible area: D × E 42.9 m², B-1 × B 1.0 m², Q × P 0.15 m², E-1 × E 0.0 m². In each case the lower rank wins.

**Explosives Anchorage.** The 1,745 m circle is 9.560 km².
- **Where it overlaps ordinary zones.** It overlaps D (77.05% of D), C (53.73% of C), F (16.16% of the circle) and Q (6.24% of Q). There, the ordinary zone is `primary_anchorage_zone` and `EXPLOSIVES_ANCHORAGE` is `special_anchorage_overlay`.
- **The outer portion.** **2.5915 km² (27.1%) of the circle lies outside every ordinary anchorage polygon.** There, `EXPLOSIVES_ANCHORAGE` is the fallback `primary_anchorage_zone` and is also recorded in `special_anchorage_overlay`. Stay-points in this area are therefore `ANCHORED_DESIGNATED`, not `STATIONARY_UNDESIGNATED`.
- **Legal caveat.** Under 33 CFR § 110.214(c), Table note g, and (d), the explosives anchorage's special operational requirements apply **when the anchorage is activated** (§ 110.214(a)(2)(iii) asks vessels to contact the Captain of the Port at least 24 hours ahead "to allow for proper activation"). The geometry represents the **designated geographic area only**. AegisMar makes **no claim** that the explosives anchorage was activated on 2025-01-01, and no claim that any vessel inside it carried explosives or was subject to its restrictions.

**Deep-draft sub-anchorages.**
- B-7, B-9 and B-11 lie 100% inside B; D-5, D-6 and D-7 lie 99.98% inside D.
- They are recorded **only** in `deep_draft_subzone`. They are never counted as separate anchorages and never double-counted in W4-02 metrics.
- The D-circle remainders outside D are 85.7–95.2 m² edge slivers. A centroid there carries the sub-zone flag, and its primary zone comes from the ranked table.

#### 1.3 Berth-exclusion reference infrastructure

| Component | Source | Count | Raw SHA-256 |
|---|---|---|---|
| POLA Berth Lines | City of Los Angeles open data, `data.lacity.org` dataset `9r7y-tdse` (GeoJSON + `BerthLines.zip` original) | 263 MultiLineStrings (261 tagged POLA, 2 tagged POLB) | `1a25b669…`; zip `654d5d89…` |
| ENC berth-adjacent pier/wharf lines | NOAA ENC Direct `enc_harbour` layer 85 (`SLCONS`), `CATSLC ∈ {pier, wharf}` within 50 m of any ENC `BERTHS` point | 163 lines (141 pier, 22 wharf), 33.98 km | `44c27c02…` |
| ENC berth points | NOAA ENC Direct `enc_harbour` layer 49 (`BERTHS`) | 296 Points | `a16e3537…` |

Access and use terms are listed per source in Decision 1.5. No "quay" category exists in these cells.

> **Implementation note (W4-01, 2026-12-03).** The counts above come from the pre-ADR throwaway UTM 11N analysis. The deterministic runtime build (`scripts/build_w4_reference_geometry.py`, spherical distance per Decision 2.1) selects **164** ENC `SLCONS` pier/wharf lines (142 pier, 22 wharf, 34.01 km), for **723** berth-infrastructure features in total. The single extra line is `FID 2462622` (pier) at **49.989 m** spherical, 11 mm inside the 50 m threshold; a sphere-vs-projection difference of this size is expected for a line within centimetres of the threshold. The line is retained as built, without hand-editing. Lines within ±1 m of the threshold are recorded in the artifact's `metadata.selection_summary`.

**Coverage.** Of the 296 ENC berth points:
- 158 lie within 100 m of a POLA berth line.
- 137 do not, but lie within 300 m of a POLB pier polygon ("Long Beach").
- 1 (berth `115`, POLA West Basin) is neither.

Of the 137 Long Beach points, 39 have no pier/wharf `SLCONS` line within 50 m, and 28 have none within 100 m. Those points are covered only by their own point buffer.

**Rejected or bypassed:**
- **POLB `Piers`:** rejected (Alternative C).
- **ENC `LNDARE` land mask:** bypassed. Berth buffers are **not** clipped against land. A buffer that extends over land is harmless, because vessels are not observed on land, whereas clipping against an incomplete mask could leave a terminal unprotected without anyone noticing.
- **Excluded `SLCONS` categories:** breakwater, seawall, rip rap, groin, mole, ramp, slipway, fender and blank categories are excluded from berth infrastructure.

#### 1.4 Non-circular validation rule (non-negotiable)

v1.1 AIS observations, stay-points and ST-DBSCAN clusters **must never** be used to draw, select, tune or adjust berth or anchorage boundaries, buffer widths, overlay rules or zone priorities. Every geometric parameter in this ADR is fixed from regulatory text, chart data, source terms or engineering judgement before W4-01 runs on AIS data. AIS-derived stay-points may be used **only** for post-hoc independent QA. QA findings may motivate a new, separately justified ADR revision; they may never be used to fit a parameter in place.

#### 1.5 Provenance metadata and per-source terms

**Per artifact.** Each derived reference artifact carries a top-level `metadata` object with:
- source name and URL or citation;
- retrieval timestamp (UTC);
- regulatory or effective date (`2025-01-01` for anchorages);
- original CRS and datum;
- raw-file SHA-256;
- the source's own access and use terms (table below);
- the construction rule (for example "SLCONS pier/wharf within 50 m of any BERTHS point");
- the source's stated positional accuracy (or "not stated");
- a confidence level;
- known limitations.

**Per feature.** Each feature carries `source_layer`, its source identifier and the raw SHA-256 of its source file.

**Separation.** Raw downloads stay in `experiments/outputs/` (never committed). Derived reference geometry is a separate artifact that cites the raw hashes; it never re-embeds raw files.

**Per-source terms.** These are recorded as published by each source. No blanket licence label is applied to the derived artifacts.

| Source | Publisher's stated terms | Stated positional accuracy |
|---|---|---|
| POLA Berth Lines (`9r7y-tdse`) | City of Los Angeles open data portal: **Creative Commons 1.0 Universal (CC0 1.0, Public Domain Dedication)**; attribution "Port of Los Angeles"; data owner "Harbor" department | Not stated. Compiled from field verification and as-built drawings (2014 shapefile metadata). |
| NOAA MarineCadastre Anchorages (InPort 48849) | Data access constraints: **"None"**. Data use constraints: **"For coastal and ocean planning"**. Liability: MarineCadastre disclaimer (`https://www.marinecadastre.gov/about/disclaimer.html`). Hub licence text: U.S. Government material not subject to copyright within the United States (17 U.S.C. 403 notice). | **10 m horizontal at 95% confidence**. This applies to this anchorage dataset only. |
| NOAA ENC Direct (`enc_harbour` layers 49, 85) | Official NOAA Office of Coast Survey chart-data map service, updated weekly. The service states it "is not intended for navigation purpose". It is used here as charted reference geometry under NOAA's chart-data terms, never for navigation. | Not stated per feature in the service. The relevant SORDAT values range from 2000-11-18 to 2024-10-30. |
| eCFR 33 CFR §§ 110.100, 110.214 (point-in-time 2025-01-01) | Official federal regulatory text (eCFR versioner API). Used as the legal definition and verification oracle, not as geometry. | Coordinates as published (NAD 83 per § 110.214(b)). |

#### 1.6 Reference-file location, narrow allowlist and size

**Location and allowlist.** Derived non-AIS reference artifacts are tracked in git under `data/reference/`, using a **narrow file-level allowlist**:

- `data/reference/lalb_anchorages_20250101.geojson`
- `data/reference/lalb_berth_infrastructure.geojson`
- `data/reference/README.md` (provenance and usage manifest)

The rest of `data/` is unchanged:
- `data/reference/*` stays ignored by default; only the files above (and `.gitkeep`) are re-included.
- `data/raw/` and `data/processed/` stay strictly git-ignored and immutable.
- Adding any further file under `data/reference/` requires an ADR amendment.

**Estimated sizes.** These were computed in memory from the raw files on 2026-12-02 (compact JSON, per-feature properties plus the metadata block above). The target is compact JSON with coordinates written to 7 decimal places:

| Planned artifact | Features / vertices | Full precision | **7 dp (target)** | 6 dp | 7 dp, indented |
|---|---|---|---|---|---|
| `lalb_anchorages_20250101.geojson` | 22 / 5,100 | 208.8 KB | **137.8 KB** | 127.8 KB | 420.8 KB |
| `lalb_berth_infrastructure.geojson` | 722 / 4,350 | 362.1 KB | **302.1 KB** | 293.6 KB | 609.3 KB |

**Actual generated sizes (W4-01 build, 2026-12-03).** `lalb_anchorages_20250101.geojson`: **151,918 B** (22 features). `lalb_berth_infrastructure.geojson`: **407,312 B** (723 features). Both are below the 500 KB limit. They exceed the estimates above mainly because each feature carries the Decision 1.5 per-feature provenance (`source_layer`, `source_feature_id`, `source_sha256`) and a few audit attributes, and because the berth file has one more `SLCONS` line (§1.3 implementation note).

**Precision is not accuracy.** The **7-decimal precision** (about 1.1 cm of longitude at 33.7°N) only makes the GeoJSON compact and stable; it says nothing about how accurate the positions are. **Source positional accuracy** is bounded by each source's own survey or digitization accuracy (Decision 1.5), which is metres to tens of metres, not centimetres. No consumer may interpret the stored precision as accuracy.

**Enforcement.** `.gitignore` controls only which files git tracks; it cannot enforce file size, licensing or provenance. W4-01 therefore adds an automated repository test that fails if:
- any tracked file under `data/reference/` exceeds **500 KB**;
- a tracked file is not one of the allowlisted names;
- `data/reference/README.md` is missing;
- a GeoJSON artifact lacks the Decision 1.5 `metadata` fields.

### Decision 2: Pure Python/NumPy geometry engine, berth buffer and precedence

#### 2.1 Engine (no `shapely` runtime dependency)

- **Point-in-polygon:** exact even-odd ray casting over GeoJSON `Polygon` and `MultiPolygon`, honouring interior rings (holes), with a per-ring bounding-box precheck. Boundary points count as inside (closed sets). Synthetic tests must cover vertex hits, horizontal edges, holes and multipart features.
- **Distances:**
  - point-to-point uses the project's haversine on `EARTH_RADIUS_METERS`;
  - point-to-segment uses spherical cross-track and along-track distance on great-circle segments, with an endpoint fallback;
  - `LineString` and `MultiLineString` take the minimum over their segments.
- **Error budget.** The spherical-model error against WGS84 is about 0.5% at most, i.e. ≤ 0.4 m at a 75 m threshold. The bound is to be stated in the docstrings.
- **Analysis only.** `shapely` and `pyproj` were used only in read-only pre-ADR analysis (throwaway environments). They are not runtime dependencies.

#### 2.2 Berth buffer

**Default: `berth_buffer_m = 75.0`.** This is a configurable, conservative **engineering exclusion margin** and an initial hypothesis. A stay-point centroid within this distance of any berth-infrastructure feature (POLA line, adjacent SLCONS line, or ENC `BERTHS` point) is berth-adjacent.

**What 75 m is not.** It is **not** derived by formula from vessel dimensions or source accuracy. For reference:
- The *half-beams* of New Panamax (beam ~49–51 m) and ULCV (~60–62 m) container vessels are only about **25–31 m**.
- The 10 m (95%) accuracy in InPort 48849 describes the **MarineCadastre anchorage dataset**, not POLA berth lines, ENC berth features or AIS positions.

The margin covers several things a formula cannot pin down:
- AIS antenna placement and GNSS error;
- the offset between a charted berth line or point and the actual wharf face;
- vessels lying off or rafted alongside;
- the sparse ENC berth points along Long Beach wharves (§5).

**Sensitivity runs: `25.0 m`, `50.0 m` and `75.0 m`.** These are reported together and never used to select the default (Decision 1.4).

**Verified clearance (minimum distance from any berth feature to each anchorage polygon):**

| Anchorage | Minimum distance | Overlap at 25 / 50 / 75 m |
|---|---|---|
| E | **98.3 m** (pier/wharf line; nearest ENC point `4` at 107.3 m) | None |
| B-1 | 233.3 m | None |
| B | 233.5 m | None |
| All other commercial, deep-draft, explosives and naval zones | ≥ 644 m | None |
| N | **0.0 m** (POLA berth B 29 lies entirely inside N; B 30 touches it) | Overlaps (Decision 2.3) |
| A-2 Part 1 | **0.0 m** (B 255, B 256) | Overlaps (Decision 2.3) |
| A-2 Part 2 | **0.0 m** (B 270, B 301) | Overlaps (Decision 2.3) |

All three sensitivity values keep **zero overlap with every commercial anchorage**: E sits 98.3 m away and every other non-special zone is at least 233.3 m away.

#### 2.3 Precedence

- **BERTHED wins.** Following BRS §6 Rule 3 ("Port Perimeter Priority"), a stay-point classified `BERTHED` stays `BERTHED` even if its centroid lies in a designated anchorage. Rule 3 is written for "terminal or dock polygons". Applying it to buffered berth lines and points is an interpretation this ADR makes explicit, because no public berth polygons exist.
- **Record the overlap.** When a `BERTHED` centroid is also inside an anchorage polygon, `overlapping_anchorage_zone` records the ranked primary zone (for example `N`, `A-2 Part 2`). This is expected only for N and A-2, the small-craft and special areas at Cabrillo Beach and Fish Harbor.

### Decision 3: Stay-point extraction, gap handling and conservative classification

#### 3.1 Pipeline position

Stay-points are extracted **independently, per vessel**, from the canonical cleaned v1.1 Parquet (`bdde2581…`, fingerprint `d8a619f7…`) after `QualityFilterPolicy()` with its defaults. This runs **in parallel to** ST-DBSCAN; it does not consume ST-DBSCAN labels.

This clarifies [system-architecture.md §3.6](../system-architecture.md), which lists "Cluster non-berth stay-points" among the module's responsibilities without placing it in the pipeline. That clustering happens downstream of extraction (W4-02); ST-DBSCAN labels are not an input to it.

#### 3.2 Initial hypotheses (configurable, recorded in run provenance)

| Parameter | Default | Sensitivity | Notes |
|---|---|---|---|
| `max_displacement_m` | 500.0 | — | FR-ANC-01 example value |
| `min_duration_s` | 1800 | — | 30 min; FR-ANC-01 |
| `max_sog_knots` | 1.0 | — | If `sog_knots` is null, use `implied_speed_knots ≤ 1.0`; if both are null, the ping fails closed (it cannot extend a stay) |
| `min_points` | 3 | — | |
| `max_gap_s` | **900** | 1200, 1800 | See the silence arithmetic below |

**`max_gap_s = 900 s` is locked as the conservative initial default.** Its purpose is to avoid stitching a stay across time nobody observed.

- The two documented feed-wide reception silences on 2025-01-01 last **768 s** (03:07:37–03:20:25 UTC) and **731 s** (12:06:09–12:18:20 UTC) (`CLM-ANO-03`).
- A stationary vessel reporting every 180 s (the dominant stationary cadence, `CLM-ANO-02`) can therefore see consecutive-ping gaps of about **948 s** and **911 s** across them.
- At 900 s, such a vessel's stay is intentionally split at the silence rather than bridged.
- The **1200 s** and **1800 s** sensitivity runs measure the resulting fragmentation trade-off on the data. They do not select the default (Decision 1.4).

#### 3.3 Duration accounting

Each stay-point records:
- `start_ts`, `end_ts`;
- `duration_s = end_ts − start_ts` (elapsed time across bridged gaps);
- `max_internal_gap_s`;
- `num_points`;
- the centroid;
- `near_study_boundary`, which is true when any member ping lies within 500 m of the **dataset slicing bbox** (lat [33.5, 33.9], lon [−118.4, −118.0]; [datasets.md §2](../../03-research/datasets.md)).

The flag uses the slicing bbox, not the geometry-inventory bbox (lat [33.55, 33.86], lon [−118.41, −118.04]), because the slicing bbox is where observations are actually cut. Stays that touch 00:00 or 24:00 UTC are flagged as day-truncated.

#### 3.4 Dropped rule

The "water depth > 10 m" condition in [datasets.md §4](../../03-research/datasets.md) is dropped. No bathymetry dataset is pinned, and adding one is outside W4-01.

#### 3.5 W4-01 classes

| Class | Meaning |
|---|---|
| `BERTHED` | Centroid within `berth_buffer_m` of berth infrastructure (Decision 2.3) |
| `ANCHORED_DESIGNATED` | Not berthed, and `primary_anchorage_zone` is non-null (including the `EXPLOSIVES_ANCHORAGE` fallback) |
| `STATIONARY_UNDESIGNATED` | Not berthed, and `primary_anchorage_zone` is null |

Deferred work:
- `CANDIDATE_INFORMAL_WAITING_ZONE` (clustering of undesignated stays) moves to W4-02.
- DuckDB ingestion of stay-points moves to W5-01.

### Verification and honest acceptance claims

The W4-01 acceptance check "Berthed vessels are 100% excluded" ([milestones.md](../../04-development/milestones.md)) is split into two separate claims:

- **(a) Deterministic geometric exclusion (testable, 100%).** Every stay-point whose centroid lies within `berth_buffer_m` of the *supplied* berth geometry is classified `BERTHED` and excluded from anchorage candidates. This is verified by synthetic unit tests (boundary-distance pairs, holes, multipart geometry, precedence over anchorages, the explosives fallback and overlay fields) and by reference-geometry tests on the pinned artifacts.
- **(b) Real-world berth completeness (bounded, audited, never tuned).** Completeness is limited by POLA lines last compiled in 2014, a current-vintage ENC (not 2025-01-01), and the Long Beach coverage gaps in §1.3. It is audited post-hoc against AIS without adjusting any parameter (Decision 1.4).

Claim (a) must never be reported as evidence for claim (b).

---

## 4. Rationale

1. **Point-in-time correctness.** Only MarineCadastre and the eCFR versioner give the 2025-01-01 F/G boundaries, and the two agree to 1.2 m.
2. **Traceable terms.** Each source's own access and use terms are recorded rather than summarized under one label, and sources with no stated terms or a post-dated state are rejected.
3. **No circularity.** Geometry is fixed before any AIS run, so later anchorage statistics are not self-confirming.
4. **Conservative defaults.** The berth margin and the gap threshold both err toward *not* producing anchorage statistics from uncertain evidence.

---

## 5. Consequences and Trade-offs

### Positive Consequences
- Anchorage assignment is deterministic and legally traceable to the regulation in force on the observation date.
- Every overlap is explicit and auditable through `all_matching_anchorages`, `special_anchorage_overlay` and `deep_draft_subzone`.
- No new runtime dependency. Reference artifacts are small, allowlisted and test-enforced.

### Negative Consequences / Trade-offs
- **Long Beach berth coverage is weaker than POLA's.**
  - 28 Long Beach berth points have no pier/wharf line within 100 m and depend on a point buffer.
  - Median nearest-neighbour spacing between Long Beach berth points is 138.1 m (p90 259.8 m, maximum 1,000.8 m).
  - Along the berth-adjacent Long Beach pier/wharf line, 4.55 km (21.7%) lies more than 100 m from any berth point. That line is itself buffered, so this measures how sparse the points are, not an exclusion gap.
- **900 s splits stays at feed silences** for 180 s reporters. The sensitivity runs quantify this rather than hide it.
- **Recreational marinas** (Cabrillo, Long Beach Shoreline, Alamitos Bay) are outside the commercial berth layers. Stays there fall into N or P, or into `STATIONARY_UNDESIGNATED`.
- **Single-day truncation.** Stays at the bbox edges and at day boundaries are flagged, not corrected.

---

## 6. Implementation Status and Evidence Links

- **Status:** Accepted. No W4-01 code, tests or derived reference files exist yet; they are W4-01 deliverables.
- **Evidence (local, git-ignored):**
  - Raw sources and hashes: `experiments/outputs/w4_01_geometry_inventory/raw/` and `SHA256SUMS.txt`.
  - Visual overlay: `experiments/outputs/w4_01_geometry_inventory/w4_geometry_overlay.png`.
  - Pure-geometry clearance and overlap check: run on 2026-12-02 in a throwaway `uv run --no-project --with shapely --with pyproj` environment, UTM 11N. Its output is summarized in Decisions 1.2, 1.3 and 2.2.
- **Pre-acceptance items, all resolved on 2026-12-02:**
  - [x] Navigational-status evidence limited to the registered `datasets.md` figure (§1.1).
  - [x] Reference-file location locked to a narrow `data/reference/` allowlist (Decision 1.6). `.gitignore`, `CLAUDE.md` and `testing-strategy.md` were updated in the same change.
  - [x] Per-source access and use terms recorded, with no blanket licence label (Decision 1.5).
  - [x] Coordinate precision separated from source accuracy (Decision 1.6).
  - [x] Explosives Anchorage output fields and activation caveat specified (Decision 1.2).
  - [x] Berth buffer restated as an engineering margin, with 25 / 50 / 75 m sensitivity (Decision 2.2).
  - [x] `max_gap_s` locked at 900 s, with 1200 / 1800 s sensitivity and the silence arithmetic (Decision 3.2).
- **W4-01 deliverables required by this ADR:**
  - the `aegismar.staypoint` extractor and geometry engine;
  - the two reference GeoJSONs plus `data/reference/README.md`;
  - the reference-file size, allowlist and metadata repository test;
  - a committed, reproducible version of the clearance/overlap script under `experiments/`;
  - evidence-register entries for the overlap and clearance figures.
- **Implementation note (W4-01, 2026-12-03).** The runtime reference build selects **164** `SLCONS` lines (142 pier, 22 wharf, 34.01 km; **723** berth features, **407,312 B**). The pre-ADR UTM 11N analysis selected **163**. The difference is the single line `FID 2462622` (pier) at **49.989 m** spherical, 11 mm inside the 50 m threshold, which is retained without hand-editing (§1.3 note). The anchorage artifact is **151,918 B** (Decision 1.6 note). The committed clearance script is `experiments/staypoint/w4_01_geometry_clearance.py` (pure NumPy and spherical, no `shapely`/`pyproj`, no AIS).

---

## 7. Known Limitations

- **POLA Berth Lines date from 2014.** Data was created 2014-02-03 and modified 2014-05-23. They are "operational" lines, explicitly not POLA Engineering's pierhead-based lines. Berths built or renumbered since 2014 are missing.
- **ENC vintage.** ENC `BERTHS` and `SLCONS` reflect the chart as of retrieval (2026-12-02), not 2025-01-01. No post-2025-01-01 source date was observed in the relevant layers. Re-querying the live service will not reproduce the pinned hashes.
- **Anchorage N** has up to 55 m of closing-line uncertainty, and the P and Q shoreline edges depend on MarineCadastre's digitization (10 m at 95%).
- **C-1 and A-2.** C-1 is represented only by C. The A-2 boundaries are described in feet and bearings in the CFR, so MarineCadastre's A-2 polygons cannot be checked against coordinates.
- **Explosives activation.** Whether the explosives anchorage was activated on 2025-01-01 is unknown and not claimed (Decision 1.2).
- **Spherical distance.** Distances use a spherical Earth model (≤ ~0.5% error).

---

## 8. Conditions for Revisiting

- A POLB berth-line or berth-polygon dataset becomes public, with stated terms and a verifiable 2025-01-01 state.
- Analysis extends to dates on or after 2025-10-09. The amended F/G text then applies, and a date-keyed anchorage artifact is required.
- Post-hoc QA reveals a systematic misclassification mode. That requires a new, independently justified revision; parameters are never re-fitted to the same data.
- A bathymetry or land-mask source is pinned with provenance.
- A further reference file is proposed for `data/reference/` (this requires an ADR amendment and an allowlist update).
