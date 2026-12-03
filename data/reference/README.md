# `data/reference/` — ADR-012 Reference Geometry (non-AIS)

Derived, allowlisted reference geometry for W4-01 stay-point berth exclusion and anchorage
classification ([ADR-012](../../docs/02-architecture/decisions/ADR-012-staypoint-extraction-and-berth-anchorage-geometry.md)).
This directory contains **no AIS data**. Only the three files below may be tracked here
(ADR-012 Decision 1.6); adding any other file requires an ADR amendment. A repository test
(`tests/unit/test_reference_geometry.py`) enforces the allowlist, the 500 KB per-file limit,
this README and the Decision 1.5 metadata.

| File | Bytes | SHA-256 (as generated, LF line ending) |
|---|---|---|
| `lalb_anchorages_20250101.geojson` | 151,918 | `7e455a159ffb25d202312f59ecfd1bfda43ac7aa06b8f670a62431caa596ace6` |
| `lalb_berth_infrastructure.geojson` | 407,312 | `fdce702ff6e6a39fb33d58f6d9550dce76899a7f10289cf65fad81ee180b911b` |
| `README.md` | — | (this file) |

## Files

- **`lalb_anchorages_20250101.geojson`** — 22 NOAA MarineCadastre anchorage features valid on
  **2025-01-01**, each with `zone_id`, `zone_name`, `cfr_section`, `zone_group`,
  `primary_rank`, `layer_role` (`primary` / `deep_draft_subzone` /
  `explosives_overlay_fallback`) and per-feature provenance (`source_layer`,
  `source_feature_id`, `source_sha256`). Ranks: B–G 1–6, N/P/Q 7–9, A-2 Part 1/2, B-1, E-1
  10–13, Anaheim Bay East/West 14–15, `EXPLOSIVES_ANCHORAGE` 16 (fallback only). Deep-draft
  sub-anchorages B-7, B-9, B-11, D-5, D-6, D-7 are flags only.
- **`lalb_berth_infrastructure.geojson`** — 263 POLA Berth Lines
  (2 tagged Port of Long Beach),
  164 ENC `SLCONS` pier/wharf lines
  (142 pier, 22 wharf,
  34.01 km) within 50.0 m of any ENC
  `BERTHS` point, and 296 ENC `BERTHS` points.
- **`README.md`** — this provenance and usage manifest.

## Regulatory effective date

The anchorage geometry is the regulation in force on **2025-01-01** (pre-amendment text of
33 CFR § 110.214). The 2025-10-09 eCFR version applies **90 FR 43393** (USCG-2023-0868),
which moves the Anchorage F boundary (largest offset 1,391 m) and Anchorage G boundary
(782 m) and removes Anchorage A from Table 110.214(c). Do **not** use this artifact for
dates on or after 2025-10-09. Live NOAA ENC `ACHARE` is not used for any anchorage.

**Explosives Anchorage caveat.** Under 33 CFR 110.214(c) Table note g and (d), the explosives anchorage's special operational requirements apply when the anchorage is activated (110.214(a)(2)(iii)). The geometry represents the designated geographic area only. AegisMar makes no claim that the explosives anchorage was activated on 2025-01-01, and no claim that any vessel inside it carried explosives or was subject to its restrictions.

## Raw provenance (pinned SHA-256)

Raw downloads live only in the git-ignored
`experiments/outputs/w4_01_geometry_inventory/` (retrieved 2026-12-02). The builder verifies
every entry of its `SHA256SUMS.txt` and the pinned hashes below before processing, and stops
on any mismatch.

| Raw file | SHA-256 |
|---|---|
| `raw/ecfr_33cfr110.100_2025-01-01.xml` | `670bd02fdb8487aa8a53e2dec880cc42e27ab4d1b1e3cda7ba4e38733d735701` |
| `raw/ecfr_33cfr110.214_2025-01-01.xml` | `d16c72c96b83d0cb7fbf93159fac535e1a579ee5baf5b0d915cac2b14d10463f` |
| `raw/ecfr_33cfr110.214_2025-10-09.xml` | `4741ad213c0be7e616b645d0dbf2beb823f292601bd3897b4b387f044f57093b` |
| `raw/ecfr_33cfr110.214_versions.json` | `22df4f87ce75dee9d0ae3088424821eae85bdd50a6315761d679ee6e2d7d01bc` |
| `raw/enc_harbour_49_Berth_point.geojson` | `a16e35373ad853c97f37b8a5c773d3f7cdb4abb41e745d912da43f597adc5236` |
| `raw/enc_harbour_85_Shoreline_Construction_line.geojson` | `44c27c02afa3fafaa377ace9fed4dbc368075f9f8e3deb339c2d8d6a5e0de9f4` |
| `raw/mc_anchorages_hub_record.json` | `e7d398d872ff2ef5eb8bd60a03d92a203b39c0813dcc65e6356e4349dbfbfc05` |
| `raw/mc_anchorages_inport_48849.xml` | `ce6a5d1ff97292ca66ebbd19d04c4c3270c3fbc7ba5c46167f908d0333175ddb` |
| `raw/mc_anchorages_lalb.geojson` | `6c565dc6e2a52e9cc6a17516f274d9b22519d1a08a693f185196d802d4c39d0a` |
| `raw/pola_BerthLines_attachment.zip` | `654d5d892d0bc83f84889147bf0fca943a02706debec81c78ceb0ea5987a5922` |
| `raw/pola_berth_lines_9r7y-tdse.geojson` | `1a25b669aa42ac7d53f37ab17c83986be0cf73093cf1b8de0a5a02c95861bc96` |
| `raw/pola_berth_lines_9r7y-tdse_view_meta.json` | `6c19733c1501c2f05769892e880ebfc828f33dc3a1fc75c9ebdff150de8b088b` |

## Per-source access and use terms (as published; no blanket licence label)

**NOAA MarineCadastre Anchorages (InPort 48849)**
- Data access constraints: "None"
- Data use constraints: "For coastal and ocean planning"
- Liability: https://www.marinecadastre.gov/about/disclaimer.html
- Hub licence text: "As required by 17 U.S.C. 403, third parties producing copyrighted works consisting predominantly of the material produced by U.S. government agencies must provide notice with such work(s) identifying the U.S. Government material incorporated and stating that such material is not subject to copyright protection within the United States. The information on government web pages is in the public domain and not subject to copyright protection within the United States unless specifically annotated otherwise (copyright may be held elsewhere). Foreign copyrights may apply."
- Stated positional accuracy: "Compiled to meet 10 meters horizontal accuracy at 95% confidence level" (this anchorage
  dataset only). Completeness: "Untested".

**Port of Los Angeles Berth Lines (`data.lacity.org` `9r7y-tdse`)**
- Licence: "Creative Commons 1.0 Universal (Public Domain Dedication)" (`CC0_10`, http://creativecommons.org/publicdomain/zero/1.0/legalcode)
- Attribution: "Port of Los Angeles"; data owner department: "Harbor"
- Stated positional accuracy: not stated (compiled from field verification and as-built
  drawings, 2014 shapefile metadata). Original CRS: `NAD_1983_StatePlane_California_V_FIPS_0405_Feet`.

**NOAA ENC Direct (`enc_harbour` layers 49 `BERTHS`, 85 `SLCONS`)**
- Official NOAA Office of Coast Survey chart-data map service (ENC Direct), updated weekly. The service states it "is not intended for navigation purpose". Used here as charted reference geometry under NOAA's chart-data terms, never for navigation. (Recorded as stated in ADR-012 Decision 1.5; no separate terms document is pinned in the raw inventory.)
- Stated positional accuracy: not stated per feature in the service.

**eCFR 33 CFR §§ 110.100, 110.214 (point-in-time 2025-01-01)** — official federal regulatory
text, used as the legal definition and verification oracle, not as geometry. Coordinates as
published (NAD 83 per § 110.214(b)).

## Precision is not accuracy

Coordinates are serialized with 7 decimal places (about 1.1 cm of longitude at 33.7 N) only to keep the GeoJSON compact and byte-stable. This serialization precision is NOT positional accuracy: positional accuracy is bounded by each source's own survey or digitization accuracy (sources[].stated_positional_accuracy), which is metres to tens of metres. No consumer may interpret the stored precision as accuracy.

## Construction notes

- Derived distances use a spherical Earth (EARTH_RADIUS_METERS = 6371008.8 m); error versus WGS84 is <= ~0.5% (<= ~0.4 m at 75 m). No `shapely`/`pyproj`.
- `SLCONS` selection: spherical count = **164** lines versus
  **163** in the pre-ADR UTM 11N analysis. Candidate lines within
  ±1.0 m of the 50.0 m threshold: FID 2462657 (pier, 49.011 m), FID 2462425 (pier, 49.755 m), FID 2462622 (pier, 49.989 m), FID 2462509 (pier, 50.624 m), FID 2463960 (pier, 50.703 m), FID 2464115 (pier, 50.781 m), FID 2464129 (pier, 50.945 m).
- Berth buffer default 75 m (engineering margin; sensitivity 25/50/75 m) is applied at
  classification time, not baked into the geometry.

## Non-circular validation rule

ADR-012 Decision 1.4: v1.1 AIS observations, stay-points and ST-DBSCAN clusters must never be used to draw, select, tune or adjust berth or anchorage boundaries, buffer widths, overlay rules or zone priorities. This artifact was built from the pinned non-AIS raw inventory only. AIS-derived stay-points may be used only for post-hoc independent QA.

## Reproduction

```bash
uv run python scripts/build_w4_reference_geometry.py
```

The build is deterministic: identical pinned inputs produce byte-identical outputs.
