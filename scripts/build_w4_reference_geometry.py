"""Build the ADR-012 allowlisted reference geometry under ``data/reference/`` (W4-01).

Reads ONLY the pinned, git-ignored raw inventory in
``experiments/outputs/w4_01_geometry_inventory/`` (non-AIS geometry and metadata), verifies
every SHA-256 listed in ``SHA256SUMS.txt`` plus the pinned hashes of the files used here
(fail-closed), and writes three deterministic artifacts:

* ``data/reference/lalb_anchorages_20250101.geojson``
* ``data/reference/lalb_berth_infrastructure.geojson``
* ``data/reference/README.md``

Dependencies: Python standard library + ``aegismar.staypoint.geometry`` (NumPy). No
``shapely``/``pyproj``. No AIS data is read (ADR-012 Decision 1.4, non-circular rule).

Usage::

    uv run python scripts/build_w4_reference_geometry.py
"""

# Long provenance literals (verbatim terms, SHA-256 pins) are kept on one line for auditability.
# ruff: noqa: E501

from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import sys
import zipfile
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np

from aegismar.staypoint.geometry import PreparedSegments, haversine_distances_m

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_INVENTORY_DIR = REPO_ROOT / "experiments" / "outputs" / "w4_01_geometry_inventory"
DEFAULT_OUTPUT_DIR = REPO_ROOT / "data" / "reference"
REPRODUCTION_COMMAND = "uv run python scripts/build_w4_reference_geometry.py"

ANCHORAGES_FILENAME = "lalb_anchorages_20250101.geojson"
BERTHS_FILENAME = "lalb_berth_infrastructure.geojson"
README_FILENAME = "README.md"

COORDINATE_DECIMALS = 7
SLCONS_BERTH_PROXIMITY_M = 50.0
SLCONS_CATEGORIES = ("pier", "wharf")
PRE_ADR_UTM_SLCONS_COUNT = 163  # ADR-012 Decision 1.3 (throwaway shapely/pyproj, UTM 11N)
BORDERLINE_WINDOW_M = 1.0

# Pinned SHA-256 of every raw file this builder reads (ADR-012 §1.3 / SHA256SUMS.txt).
PINNED_SHA256: dict[str, str] = {
    "raw/mc_anchorages_lalb.geojson": "6c565dc6e2a52e9cc6a17516f274d9b22519d1a08a693f185196d802d4c39d0a",
    "raw/mc_anchorages_inport_48849.xml": "ce6a5d1ff97292ca66ebbd19d04c4c3270c3fbc7ba5c46167f908d0333175ddb",
    "raw/mc_anchorages_hub_record.json": "e7d398d872ff2ef5eb8bd60a03d92a203b39c0813dcc65e6356e4349dbfbfc05",
    "raw/ecfr_33cfr110.214_2025-01-01.xml": "d16c72c96b83d0cb7fbf93159fac535e1a579ee5baf5b0d915cac2b14d10463f",
    "raw/ecfr_33cfr110.100_2025-01-01.xml": "670bd02fdb8487aa8a53e2dec880cc42e27ab4d1b1e3cda7ba4e38733d735701",
    "raw/ecfr_33cfr110.214_versions.json": "22df4f87ce75dee9d0ae3088424821eae85bdd50a6315761d679ee6e2d7d01bc",
    "raw/ecfr_33cfr110.214_2025-10-09.xml": "4741ad213c0be7e616b645d0dbf2beb823f292601bd3897b4b387f044f57093b",
    "raw/pola_berth_lines_9r7y-tdse.geojson": "1a25b669aa42ac7d53f37ab17c83986be0cf73093cf1b8de0a5a02c95861bc96",
    "raw/pola_berth_lines_9r7y-tdse_view_meta.json": "6c19733c1501c2f05769892e880ebfc828f33dc3a1fc75c9ebdff150de8b088b",
    "raw/pola_BerthLines_attachment.zip": "654d5d892d0bc83f84889147bf0fca943a02706debec81c78ceb0ea5987a5922",
    "raw/enc_harbour_49_Berth_point.geojson": "a16e35373ad853c97f37b8a5c773d3f7cdb4abb41e745d912da43f597adc5236",
    "raw/enc_harbour_85_Shoreline_Construction_line.geojson": "44c27c02afa3fafaa377ace9fed4dbc368075f9f8e3deb339c2d8d6a5e0de9f4",
}

# Download-completion times (UTC) of the pinned raw files, recorded from the inventory on
# 2026-12-02. Hard-coded (not read from file mtimes) so the build is byte-reproducible.
RETRIEVAL_TIMESTAMP_UTC: dict[str, str] = {
    "raw/mc_anchorages_lalb.geojson": "2026-12-02T16:28:37Z",
    "raw/ecfr_33cfr110.214_2025-01-01.xml": "2026-12-02T16:27:35Z",
    "raw/ecfr_33cfr110.100_2025-01-01.xml": "2026-12-02T16:28:50Z",
    "raw/pola_berth_lines_9r7y-tdse.geojson": "2026-12-02T16:35:45Z",
    "raw/enc_harbour_49_Berth_point.geojson": "2026-12-02T16:30:58Z",
    "raw/enc_harbour_85_Shoreline_Construction_line.geojson": "2026-12-02T16:33:47Z",
}

# MarineCadastre ``anchoragename`` -> (zone_id, zone_name, expected CFR citation,
# zone_group, primary_rank, layer_role). ADR-012 Decision 1.2.
ZONE_MAP: dict[str, tuple[str, str, str, str, int | None, str]] = {
    "Anchorage B": ("B", "Commercial Anchorage B", "110.214(b)(2)", "commercial", 1, "primary"),
    "Anchorage C": ("C", "Commercial Anchorage C", "110.214(b)(3)", "commercial", 2, "primary"),
    "Anchorage D": ("D", "Commercial Anchorage D", "110.214(b)(4)", "commercial", 3, "primary"),
    "Anchorage E": ("E", "Commercial Anchorage E", "110.214(b)(5)", "commercial", 4, "primary"),
    "Anchorage F": ("F", "Commercial Anchorage F", "110.214(b)(6)", "commercial", 5, "primary"),
    "Anchorage G": ("G", "Commercial Anchorage G", "110.214(b)(7)", "commercial", 6, "primary"),
    "Anchorage N": ("N", "General Anchorage N", "110.214(b)(8)", "general", 7, "primary"),
    "Anchorage P": ("P", "General Anchorage P", "110.214(b)(9)", "general", 8, "primary"),
    "Anchorage Q": ("Q", "General Anchorage Q", "110.214(b)(10)", "general", 9, "primary"),
    "Area A2 Part 1": ("A-2 Part 1", "Special Anchorage Area A-2 Part 1", "110.100(b)(1)", "special", 10, "primary"),
    "Area A2 Part 2": ("A-2 Part 2", "Special Anchorage Area A-2 Part 2", "110.100(b)(2)", "special", 11, "primary"),
    "Area B1": ("B-1", "Special Anchorage Area B-1", "110.100(c)", "special", 12, "primary"),
    "Area E1": ("E-1", "Special Anchorage Area E-1", "110.100(e)", "special", 13, "primary"),
    "East Side Naval Explosives Anchorage": ("Anaheim Bay East", "Anaheim Bay East Side Naval Explosives Anchorage", "110.215(a)(1)", "naval_explosives", 14, "primary"),
    "West Side Naval Explosives Anchorage": ("Anaheim Bay West", "Anaheim Bay West Side Naval Explosives Anchorage", "110.215(a)(2)", "naval_explosives", 15, "primary"),
    "Explosives anchorage": ("EXPLOSIVES_ANCHORAGE", "Explosives Anchorage (Long Beach Harbor)", "110.214(b)(11)", "explosives", 16, "explosives_overlay_fallback"),
    "Deep Draft B7": ("B-7", "Deep Draft Sub-anchorage B-7", "110.214(a)(2)(i)(A)", "deep_draft", None, "deep_draft_subzone"),
    "Deep Draft B9": ("B-9", "Deep Draft Sub-anchorage B-9", "110.214(a)(2)(i)(A)", "deep_draft", None, "deep_draft_subzone"),
    "Deep Draft B11": ("B-11", "Deep Draft Sub-anchorage B-11", "110.214(a)(2)(i)(A)", "deep_draft", None, "deep_draft_subzone"),
    "Deep Draft D5": ("D-5", "Deep Draft Sub-anchorage D-5", "110.214(a)(2)(i)(A)", "deep_draft", None, "deep_draft_subzone"),
    "Deep Draft D6": ("D-6", "Deep Draft Sub-anchorage D-6", "110.214(a)(2)(i)(A)", "deep_draft", None, "deep_draft_subzone"),
    "Deep Draft D7": ("D-7", "Deep Draft Sub-anchorage D-7", "110.214(a)(2)(i)(A)", "deep_draft", None, "deep_draft_subzone"),
}  # fmt: skip
ROLE_ORDER = {"primary": 0, "explosives_overlay_fallback": 1, "deep_draft_subzone": 2}

PRECISION_NOTE = (
    "Coordinates are serialized with 7 decimal places (about 1.1 cm of longitude at 33.7 N) "
    "only to keep the GeoJSON compact and byte-stable. This serialization precision is NOT "
    "positional accuracy: positional accuracy is bounded by each source's own survey or "
    "digitization accuracy (sources[].stated_positional_accuracy), which is metres to tens of "
    "metres. No consumer may interpret the stored precision as accuracy."
)
NON_CIRCULAR_RULE = (
    "ADR-012 Decision 1.4: v1.1 AIS observations, stay-points and ST-DBSCAN clusters must never "
    "be used to draw, select, tune or adjust berth or anchorage boundaries, buffer widths, "
    "overlay rules or zone priorities. This artifact was built from the pinned non-AIS raw "
    "inventory only. AIS-derived stay-points may be used only for post-hoc independent QA."
)
EXPLOSIVES_CAVEAT = (
    "Under 33 CFR 110.214(c) Table note g and (d), the explosives anchorage's special "
    "operational requirements apply when the anchorage is activated (110.214(a)(2)(iii)). The "
    "geometry represents the designated geographic area only. AegisMar makes no claim that the "
    "explosives anchorage was activated on 2025-01-01, and no claim that any vessel inside it "
    "carried explosives or was subject to its restrictions."
)
REGULATORY_CAVEAT = (
    "Geometry is valid for 2025-01-01, i.e. the pre-amendment text of 33 CFR 110.214. The "
    "2025-10-09 eCFR version applies 90 FR 43393 (USCG-2023-0868), which moves the Anchorage F "
    "boundary (largest 2025-01-01 vertex offset 1,391 m) and the Anchorage G boundary (782 m) "
    "and removes Anchorage A from Table 110.214(c). Analysis of dates on or after 2025-10-09 "
    "requires a separate date-keyed anchorage artifact (ADR-012 Section 8). Live NOAA ENC "
    "ACHARE is not used for any anchorage."
)
ENC_TERMS = (
    "Official NOAA Office of Coast Survey chart-data map service (ENC Direct), updated weekly. "
    'The service states it "is not intended for navigation purpose". Used here as charted '
    "reference geometry under NOAA's chart-data terms, never for navigation. (Recorded as stated "
    "in ADR-012 Decision 1.5; no separate terms document is pinned in the raw inventory.)"
)
SPHERICAL_NOTE = (
    "Derived distances use a spherical Earth (EARTH_RADIUS_METERS = 6371008.8 m); error versus "
    "WGS84 is <= ~0.5% (<= ~0.4 m at 75 m)."
)


class BuildError(RuntimeError):
    """Fail-closed build error (hash mismatch, unexpected source content)."""


# ---------------------------------------------------------------------------
# Provenance helpers
# ---------------------------------------------------------------------------


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_inventory(inventory_dir: Path) -> dict[str, str]:
    """Verify every SHA256SUMS.txt entry and every pinned hash; return the manifest."""
    sums_path = inventory_dir / "SHA256SUMS.txt"
    if not sums_path.is_file():
        raise BuildError(f"Missing {sums_path}")
    manifest: dict[str, str] = {}
    for line_number, raw_line in enumerate(sums_path.read_text(encoding="utf-8").splitlines(), 1):
        if not raw_line.strip():
            continue
        match = re.fullmatch(r"([0-9a-f]{64}) [ *](.+)", raw_line.strip())
        if match is None:
            raise BuildError(f"SHA256SUMS.txt line {line_number} is malformed: {raw_line!r}")
        manifest[match.group(2)] = match.group(1)

    for relative, expected in manifest.items():
        path = inventory_dir / relative
        if not path.is_file():
            raise BuildError(f"Inventory file missing: {relative}")
        actual = sha256_file(path)
        if actual != expected:
            raise BuildError(f"SHA-256 mismatch for {relative}: {actual} != {expected}")

    for relative, pinned in PINNED_SHA256.items():
        if manifest.get(relative) != pinned:
            raise BuildError(f"SHA256SUMS.txt does not pin {relative} to {pinned}")
    return manifest


def load_json(inventory_dir: Path, relative: str) -> Any:
    with (inventory_dir / relative).open("r", encoding="utf-8") as handle:
        return json.load(handle)


def first_xml_text(document: str, tag: str) -> str:
    match = re.search(rf"<{tag}>(.*?)</{tag}>", document, re.S)
    if match is None:
        raise BuildError(f"InPort metadata is missing <{tag}>")
    return html.unescape(match.group(1).strip())


def strip_html(text: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", text)).split())


def require(condition: bool, message: str) -> None:
    if not condition:
        raise BuildError(message)


# ---------------------------------------------------------------------------
# Geometry helpers
# ---------------------------------------------------------------------------


def round_coordinates(value: Any) -> Any:
    if isinstance(value, list):
        return [round_coordinates(item) for item in value]
    rounded = round(float(value), COORDINATE_DECIMALS)
    return 0.0 if rounded == 0.0 else rounded


def line_length_m(coordinates: Sequence[Sequence[float]]) -> float:
    total = 0.0
    for (lon1, lat1), (lon2, lat2) in zip(coordinates[:-1], coordinates[1:], strict=True):
        total += float(haversine_distances_m(lat1, lon1, np.array([lat2]), np.array([lon2]))[0])
    return total


def ms_to_date(milliseconds: int) -> str:
    return datetime.fromtimestamp(milliseconds / 1000.0, tz=UTC).date().isoformat()


# ---------------------------------------------------------------------------
# Source term extraction (verbatim, from hash-verified raw metadata)
# ---------------------------------------------------------------------------


def marinecadastre_terms(inventory_dir: Path) -> dict[str, str]:
    inport = (inventory_dir / "raw/mc_anchorages_inport_48849.xml").read_text(encoding="utf-8")
    hub = load_json(inventory_dir, "raw/mc_anchorages_hub_record.json")
    properties = hub["properties"]
    require(
        "North American Datum 1983" in first_xml_text(inport, "datum-name"),
        "InPort datum is not NAD83",
    )
    require(str(properties.get("spatialReference")) == "102100", "Hub spatialReference changed")
    return {
        "data_access_constraints": first_xml_text(inport, "data-access-constraints"),
        "data_use_constraints": first_xml_text(inport, "data-use-constraints"),
        "distribution_liability": first_xml_text(inport, "distribution-liability"),
        "horizontal_positional_accuracy": first_xml_text(inport, "horizontal-positional-accuracy"),
        "completeness_report": first_xml_text(inport, "completeness-report"),
        "hub_license_info": strip_html(str(properties["licenseInfo"])),
        "hub_access_information": str(properties["accessInformation"]),
    }


def pola_terms(inventory_dir: Path) -> dict[str, str]:
    meta = load_json(inventory_dir, "raw/pola_berth_lines_9r7y-tdse_view_meta.json")
    with zipfile.ZipFile(inventory_dir / "raw/pola_BerthLines_attachment.zip") as archive:
        prj = archive.read("BerthLines.prj").decode("ascii", errors="replace")
    crs_name = re.match(r'PROJCS\["([^"]+)"', prj)
    require(crs_name is not None, "BerthLines.prj has no PROJCS name")
    assert crs_name is not None
    return {
        "license_name": str(meta["license"]["name"]),
        "license_id": str(meta["licenseId"]),
        "license_terms_link": str(meta["license"]["termsLink"]),
        "attribution": str(meta["attribution"]),
        "data_owner_department": str(meta["metadata"]["custom_fields"]["Data Owner"]["Department"]),
        "provenance": str(meta["provenance"]),
        "original_projection": crs_name.group(1),
    }


# ---------------------------------------------------------------------------
# Anchorages
# ---------------------------------------------------------------------------


def build_anchorages(inventory_dir: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    source_rel = "raw/mc_anchorages_lalb.geojson"
    raw = load_json(inventory_dir, source_rel)
    features = raw["features"]
    require(len(features) == 22, f"Expected 22 MarineCadastre features, got {len(features)}")
    names = [feature["properties"]["anchoragename"] for feature in features]
    require(sorted(names) == sorted(ZONE_MAP), f"Unexpected anchorage names: {sorted(names)}")

    ecfr_214 = (inventory_dir / "raw/ecfr_33cfr110.214_2025-01-01.xml").read_text(encoding="utf-8")
    require("All coordinates referenced use datum: NAD 83" in ecfr_214, "eCFR datum text changed")
    require("1,745 meters" in ecfr_214, "eCFR explosives radius text changed")
    terms = marinecadastre_terms(inventory_dir)

    out_features: list[dict[str, Any]] = []
    for feature in features:
        props = feature["properties"]
        zone_id, zone_name, cfr, group, rank, role = ZONE_MAP[props["anchoragename"]]
        require(
            props["codefederalregulations"] == cfr,
            f"{zone_id}: MarineCadastre CFR citation {props['codefederalregulations']!r} != {cfr!r}",
        )
        geometry = feature["geometry"]
        require(geometry["type"] in ("Polygon", "MultiPolygon"), f"{zone_id}: not polygonal")
        out_features.append(
            {
                "type": "Feature",
                "properties": {
                    "zone_id": zone_id,
                    "zone_name": zone_name,
                    "cfr_section": f"33 CFR {cfr}",
                    "zone_group": group,
                    "primary_rank": rank,
                    "layer_role": role,
                    "source_layer": "noaa_marinecadastre_anchorages",
                    "source_feature_id": int(props["objectid"]),
                    "source_sha256": PINNED_SHA256[source_rel],
                    "source_anchoragename": props["anchoragename"],
                    "source_anchoragetype": props["anchoragetype"],
                    "source_effectivedate": ms_to_date(int(props["effectivedate"])),
                },
                "geometry": {
                    "type": geometry["type"],
                    "coordinates": round_coordinates(geometry["coordinates"]),
                },
            }
        )

    def order(item: dict[str, Any]) -> tuple[int, int, int, str]:
        p = item["properties"]
        deep_index = (
            [name for name, *_ in ZONE_MAP.values()].index(p["zone_id"])
            if p["layer_role"] == "deep_draft_subzone"
            else 0
        )
        return (ROLE_ORDER[p["layer_role"]], p["primary_rank"] or 0, deep_index, p["zone_id"])

    out_features.sort(key=order)

    sources = [
        {
            "source_name": "NOAA MarineCadastre Anchorages (InPort 48849)",
            "source_url_or_citation": (
                "https://coast.noaa.gov/arcgis/rest/services/Hosted/Anchorages/FeatureServer/0 "
                "(queried over the LA/LB bbox; metadata https://www.fisheries.noaa.gov/inport/item/48849)"
            ),
            "retrieval_timestamp_utc": RETRIEVAL_TIMESTAMP_UTC[source_rel],
            "original_crs_datum": (
                "NAD83 (EPSG:4269) per InPort 48849; served by the FeatureServer in WGS84 Web "
                "Mercator (spatialReference 102100) and requested as EPSG:4326 longitude/latitude"
            ),
            "raw_file": source_rel,
            "raw_sha256": PINNED_SHA256[source_rel],
            "access_and_use_terms": {
                "data_access_constraints": terms["data_access_constraints"],
                "data_use_constraints": terms["data_use_constraints"],
                "liability": terms["distribution_liability"],
                "hub_license_info": terms["hub_license_info"],
                "hub_access_information": terms["hub_access_information"],
            },
            "stated_positional_accuracy": terms["horizontal_positional_accuracy"],
            "stated_completeness": terms["completeness_report"],
            "source_facts": "Layer last edited 2023-10-27; hub record modified 2025-12-23; lineage: CFR, ENC and RNC (ADR-012 Decision 1.1).",
        },
        {
            "source_name": "eCFR 33 CFR 110.214 point-in-time 2025-01-01 (verification oracle, not geometry)",
            "source_url_or_citation": "eCFR versioner API, Title 33, section 110.214, date 2025-01-01",
            "retrieval_timestamp_utc": RETRIEVAL_TIMESTAMP_UTC["raw/ecfr_33cfr110.214_2025-01-01.xml"],
            "original_crs_datum": "NAD 83 (33 CFR 110.214(b): 'All coordinates referenced use datum: NAD 83')",
            "raw_file": "raw/ecfr_33cfr110.214_2025-01-01.xml",
            "raw_sha256": PINNED_SHA256["raw/ecfr_33cfr110.214_2025-01-01.xml"],
            "access_and_use_terms": "Official federal regulatory text (eCFR versioner API). Used as the legal definition and verification oracle, not as geometry.",
            "stated_positional_accuracy": "Coordinates as published (NAD 83 per 110.214(b)).",
        },
        {
            "source_name": "eCFR 33 CFR 110.100 point-in-time 2025-01-01 (verification oracle, not geometry)",
            "source_url_or_citation": "eCFR versioner API, Title 33, section 110.100, date 2025-01-01",
            "retrieval_timestamp_utc": RETRIEVAL_TIMESTAMP_UTC["raw/ecfr_33cfr110.100_2025-01-01.xml"],
            "original_crs_datum": "As published in 33 CFR 110.100 (A-2 described in feet and bearings)",
            "raw_file": "raw/ecfr_33cfr110.100_2025-01-01.xml",
            "raw_sha256": PINNED_SHA256["raw/ecfr_33cfr110.100_2025-01-01.xml"],
            "access_and_use_terms": "Official federal regulatory text (eCFR versioner API). Used as the legal definition and verification oracle, not as geometry.",
            "stated_positional_accuracy": "Coordinates as published.",
        },
    ]  # fmt: skip

    rank_table = [
        {"rank": "1-6", "group": "commercial (110.214)", "zones": ["B", "C", "D", "E", "F", "G"]},
        {"rank": "7-9", "group": "general (110.214)", "zones": ["N", "P", "Q"]},
        {"rank": "10-13", "group": "special (110.100)", "zones": ["A-2 Part 1", "A-2 Part 2", "B-1", "E-1"]},
        {"rank": "14-15", "group": "naval explosives (110.215)", "zones": ["Anaheim Bay East", "Anaheim Bay West"]},
        {"rank": "16 (fallback)", "group": "explosives (110.214(b)(11))", "zones": ["EXPLOSIVES_ANCHORAGE"], "rule": "primary only where no rank 1-15 zone matches; always reported in special_anchorage_overlay"},
        {"rank": None, "group": "deep-draft sub-anchorages (110.214(a)(2)(i)(A))", "zones": ["B-7", "B-9", "B-11", "D-5", "D-6", "D-7"], "rule": "flag only (deep_draft_subzone); never a primary zone, never double-counted"},
    ]  # fmt: skip

    metadata: dict[str, Any] = {
        "artifact": ANCHORAGES_FILENAME,
        "schema_version": "1.0",
        "adr": "ADR-012 (docs/02-architecture/decisions/ADR-012-staypoint-extraction-and-berth-anchorage-geometry.md)",
        "description": "Los Angeles / Long Beach anchorage geometry valid on 2025-01-01 (22 MarineCadastre features) with ADR-012 layered ranks and roles.",
        "sources": sources,
        "regulatory_or_effective_date": "2025-01-01",
        "regulatory_caveat": REGULATORY_CAVEAT,
        "verification_oracle": {
            "ecfr_110_214_2025_01_01_sha256": PINNED_SHA256["raw/ecfr_33cfr110.214_2025-01-01.xml"],
            "ecfr_110_100_2025_01_01_sha256": PINNED_SHA256["raw/ecfr_33cfr110.100_2025-01-01.xml"],
            "ecfr_110_214_versions_sha256": PINNED_SHA256["raw/ecfr_33cfr110.214_versions.json"],
            "ecfr_110_214_2025_10_09_sha256": PINNED_SHA256["raw/ecfr_33cfr110.214_2025-10-09.xml"],
            "verified_agreement": "Vertex zones B-G: every CFR vertex 1.2 m from the MarineCadastre boundary; explosives circle centre 0.1 m off, radius 1,744.0-1,746.2 m (CFR 1,745 m); deep-draft centres 1.2 m off, radii within 0.6 m; Q arc vertices 459.6-476.4 m from the CFR arc centre (CFR 460 m); P non-shoreline vertices within 6.7 m (ADR-012 Decision 1.1).",
        },
        "construction_rule": "All 22 MarineCadastre Anchorages features in the LA/LB bbox, geometry copied unchanged except rounding to 7 decimal places; each feature mapped to an ADR-012 Decision 1.2 zone_id, zone_group, primary_rank and layer_role; MarineCadastre CFR citations checked against the expected mapping (fail-closed).",
        "primary_rank_table": rank_table,
        "tie_breaking": "Lowest primary_rank wins, then lexicographic zone_id. Q x D CFR wedge (10,642.7 m2): D (rank 3) beats Q (rank 9).",
        "explosives_activation_caveat": EXPLOSIVES_CAVEAT,
        "explosives_outer_fallback_area": "2.5915 km2 (27.1%) of the 9.560 km2 circle lies outside every ordinary anchorage polygon; stay-points there are ANCHORED_DESIGNATED with primary_anchorage_zone = EXPLOSIVES_ANCHORAGE (ADR-012 Decision 1.2).",
        "confidence_level": "High for vertex zones B-G and the explosives / deep-draft circles (CFR-verified within 1.2 m; MarineCadastre 10 m at 95%). Moderate for N (closing line up to 55 m from CFR endpoints) and for P/Q shoreline-defined edges (MarineCadastre digitization). A-2 Parts 1/2 cannot be checked against CFR coordinates.",
        "known_limitations": [
            "Anchorage N is 'shoreward of' a two-point CFR line; MarineCadastre's closing line is up to 55 m from the CFR endpoints and both endpoints fall outside the polygon.",
            "Anchorage A had no boundary on 2025-01-01 (110.214(b)(1) [Reserved]) and is not modelled.",
            "C-1 (110.100(d)) is absent from MarineCadastre as a separate feature; it is covered by Anchorage C.",
            "A-2 boundaries are described in feet and bearings in the CFR and cannot be checked against coordinates.",
            "P and Q shoreline edges depend on MarineCadastre's digitization (10 m at 95%).",
            "Whether the explosives anchorage was activated on 2025-01-01 is unknown and not claimed.",
            "Containment edges are straight lines in lon/lat; distances use a spherical Earth (<= ~0.5% vs WGS84).",
            "Not valid for dates on or after 2025-10-09 (90 FR 43393).",
        ],
        "coordinate_precision": {"decimal_places": COORDINATE_DECIMALS, "note": PRECISION_NOTE},
        "spherical_model_note": SPHERICAL_NOTE,
        "non_circular_validation_rule": NON_CIRCULAR_RULE,
        "generated_by": "scripts/build_w4_reference_geometry.py",
        "reproduction_command": REPRODUCTION_COMMAND,
        "feature_count": len(out_features),
    }  # fmt: skip
    collection = {"type": "FeatureCollection", "metadata": metadata, "features": out_features}
    return collection, terms


# ---------------------------------------------------------------------------
# Berth infrastructure
# ---------------------------------------------------------------------------


def select_slcons(
    slcons_features: Sequence[Mapping[str, Any]],
    berth_lats: np.ndarray,
    berth_lons: np.ndarray,
    berth_ids: Sequence[str],
) -> list[tuple[Mapping[str, Any], float, str]]:
    """Return (feature, min distance m, nearest berth point id) for every pier/wharf line."""
    candidates = [f for f in slcons_features if f["properties"]["CATSLC"] in SLCONS_CATEGORIES]
    for feature in candidates:
        require(feature["geometry"]["type"] == "LineString", "SLCONS feature is not a LineString")
    segments = PreparedSegments.from_lines(
        [feature["geometry"]["coordinates"] for feature in candidates]
    )
    best = np.full(len(candidates), np.inf)
    best_point = np.full(len(candidates), -1, dtype=np.intp)
    for point_index, (lat, lon) in enumerate(zip(berth_lats, berth_lons, strict=True)):
        per_segment = segments.distances_m(float(lat), float(lon))
        per_line = np.full(len(candidates), np.inf)
        np.minimum.at(per_line, segments.owners, per_segment)
        improved = per_line < best
        best[improved] = per_line[improved]
        best_point[improved] = point_index
    return [
        (feature, float(best[i]), berth_ids[int(best_point[i])])
        for i, feature in enumerate(candidates)
    ]


def build_berths(inventory_dir: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    pola_rel = "raw/pola_berth_lines_9r7y-tdse.geojson"
    berths_rel = "raw/enc_harbour_49_Berth_point.geojson"
    slcons_rel = "raw/enc_harbour_85_Shoreline_Construction_line.geojson"
    pola = load_json(inventory_dir, pola_rel)["features"]
    berths = load_json(inventory_dir, berths_rel)["features"]
    slcons = load_json(inventory_dir, slcons_rel)["features"]
    require(len(pola) == 263, f"Expected 263 POLA berth lines, got {len(pola)}")
    require(len(berths) == 296, f"Expected 296 ENC BERTHS points, got {len(berths)}")
    terms = pola_terms(inventory_dir)

    out: list[dict[str, Any]] = []
    for feature in pola:
        props = feature["properties"]
        require(feature["geometry"]["type"] == "MultiLineString", "POLA line is not multipart")
        row_id = str(props[":id"])
        out.append(
            {
                "type": "Feature",
                "properties": {
                    "feature_id": f"pola:{row_id}",
                    "infrastructure_type": "pola_berth_line",
                    "berth_name": props.get("berth_num") or None,
                    "admin_boundary": props.get("adminbound") or None,
                    "source_layer": "pola_berth_lines_9r7y-tdse",
                    "source_feature_id": row_id,
                    "source_sha256": PINNED_SHA256[pola_rel],
                },
                "geometry": {
                    "type": "MultiLineString",
                    "coordinates": round_coordinates(feature["geometry"]["coordinates"]),
                },
            }
        )

    berths_sorted = sorted(berths, key=lambda f: int(f["properties"]["OBJECTID"]))
    berth_ids = [f"enc_berths:{int(f['properties']['OBJECTID'])}" for f in berths_sorted]
    berth_lons = np.array([f["geometry"]["coordinates"][0] for f in berths_sorted], dtype=float)
    berth_lats = np.array([f["geometry"]["coordinates"][1] for f in berths_sorted], dtype=float)

    evaluated = select_slcons(slcons, berth_lats, berth_lons, berth_ids)
    selected = [item for item in evaluated if item[1] <= SLCONS_BERTH_PROXIMITY_M]
    selected.sort(key=lambda item: int(item[0]["properties"]["HARBOUR.SLCONS_LINE.FID"]))
    borderline = sorted(
        (
            (int(f["properties"]["HARBOUR.SLCONS_LINE.FID"]), f["properties"]["CATSLC"], d)
            for f, d, _ in evaluated
            if abs(d - SLCONS_BERTH_PROXIMITY_M) <= BORDERLINE_WINDOW_M
        ),
        key=lambda item: item[2],
    )

    slcons_length_m = 0.0
    category_counts = dict.fromkeys(SLCONS_CATEGORIES, 0)
    for feature, distance, nearest_id in selected:
        props = feature["properties"]
        fid = int(props["HARBOUR.SLCONS_LINE.FID"])
        category = props["CATSLC"]
        category_counts[category] += 1
        coordinates = feature["geometry"]["coordinates"]
        slcons_length_m += line_length_m(coordinates)
        out.append(
            {
                "type": "Feature",
                "properties": {
                    "feature_id": f"enc_slcons:{fid}",
                    "infrastructure_type": f"enc_slcons_{category}",
                    "berth_name": props.get("OBJNAM") or None,
                    "catslc": category,
                    "nearest_enc_berth_point": nearest_id,
                    "nearest_enc_berth_point_distance_m": round(distance, 2),
                    "sordat": props.get("SORDAT"),
                    "dsnm": props.get("DSNM"),
                    "source_layer": "enc_harbour_85_SLCONS",
                    "source_feature_id": fid,
                    "source_sha256": PINNED_SHA256[slcons_rel],
                },
                "geometry": {"type": "LineString", "coordinates": round_coordinates(coordinates)},
            }
        )

    for feature, feature_id in zip(berths_sorted, berth_ids, strict=True):
        props = feature["properties"]
        require(feature["geometry"]["type"] == "Point", "ENC BERTHS feature is not a Point")
        out.append(
            {
                "type": "Feature",
                "properties": {
                    "feature_id": feature_id,
                    "infrastructure_type": "enc_berth_point",
                    "berth_name": props.get("OBJNAM") or None,
                    "sordat": props.get("SORDAT"),
                    "dsnm": props.get("DSNM"),
                    "source_layer": "enc_harbour_49_BERTHS",
                    "source_feature_id": int(props["OBJECTID"]),
                    "source_sha256": PINNED_SHA256[berths_rel],
                },
                "geometry": {
                    "type": "Point",
                    "coordinates": round_coordinates(feature["geometry"]["coordinates"]),
                },
            }
        )

    enc_crs = "S-57 ENC horizontal datum WGS 84; served by ENC Direct as GeoJSON longitude/latitude (EPSG:4326)"
    sources = [
        {
            "source_name": "Port of Los Angeles Berth Lines (City of Los Angeles open data 9r7y-tdse)",
            "source_url_or_citation": "https://data.lacity.org dataset 9r7y-tdse (GeoJSON export; original BerthLines.zip attachment)",
            "retrieval_timestamp_utc": RETRIEVAL_TIMESTAMP_UTC[pola_rel],
            "original_crs_datum": f"Original shapefile {terms['original_projection']} (BerthLines.prj); GeoJSON export served as WGS84 longitude/latitude",
            "raw_file": pola_rel,
            "raw_sha256": PINNED_SHA256[pola_rel],
            "raw_attachment_sha256": PINNED_SHA256["raw/pola_BerthLines_attachment.zip"],
            "access_and_use_terms": {
                "license": f"{terms['license_name']} ({terms['license_id']})",
                "license_terms_link": terms["license_terms_link"],
                "attribution": terms["attribution"],
                "data_owner_department": terms["data_owner_department"],
            },
            "stated_positional_accuracy": "Not stated. Compiled from field verification and as-built drawings (2014 shapefile metadata).",
        },
        {
            "source_name": "NOAA ENC Direct enc_harbour layer 85 (Shoreline Construction line, SLCONS)",
            "source_url_or_citation": "https://encdirect.noaa.gov/arcgis/rest/services/encdirect/enc_harbour/MapServer/85",
            "retrieval_timestamp_utc": RETRIEVAL_TIMESTAMP_UTC[slcons_rel],
            "original_crs_datum": enc_crs,
            "raw_file": slcons_rel,
            "raw_sha256": PINNED_SHA256[slcons_rel],
            "access_and_use_terms": ENC_TERMS,
            "stated_positional_accuracy": "Not stated per feature in the service. Relevant SORDAT values range from 2000-11-18 to 2024-10-30 (ADR-012 Decision 1.5).",
        },
        {
            "source_name": "NOAA ENC Direct enc_harbour layer 49 (Berth point, BERTHS)",
            "source_url_or_citation": "https://encdirect.noaa.gov/arcgis/rest/services/encdirect/enc_harbour/MapServer/49",
            "retrieval_timestamp_utc": RETRIEVAL_TIMESTAMP_UTC[berths_rel],
            "original_crs_datum": enc_crs,
            "raw_file": berths_rel,
            "raw_sha256": PINNED_SHA256[berths_rel],
            "access_and_use_terms": ENC_TERMS,
            "stated_positional_accuracy": "Not stated per feature in the service.",
        },
    ]  # fmt: skip

    selection = {
        "pola_berth_lines": len(pola),
        "pola_berth_lines_tagged_polb": sum(
            1 for f in pola if f["properties"].get("adminbound") == "Port of Long Beach"
        ),
        "enc_slcons_candidates_pier_wharf": len(evaluated),
        "enc_slcons_selected": len(selected),
        "enc_slcons_selected_pier": category_counts["pier"],
        "enc_slcons_selected_wharf": category_counts["wharf"],
        "enc_slcons_selected_length_km": round(slcons_length_m / 1000.0, 2),
        "enc_slcons_pre_adr_utm11n_count": PRE_ADR_UTM_SLCONS_COUNT,
        "enc_slcons_count_difference_vs_pre_adr": len(selected) - PRE_ADR_UTM_SLCONS_COUNT,
        "enc_slcons_spherical_vs_utm_note": (
            "The selection uses the runtime spherical engine (ADR-012 Decision 2.1). The pre-ADR "
            "count came from a throwaway shapely/pyproj UTM 11N analysis; projection scale and "
            "ellipsoid-vs-sphere differences of ~0.1-0.2% can move a line lying within a few "
            "centimetres of the 50 m threshold. See the borderline list; no line was hand-edited."
        ),
        "enc_slcons_borderline_window_m": BORDERLINE_WINDOW_M,
        "enc_slcons_borderline_lines": [
            {"fid": fid, "catslc": cat, "min_distance_m": round(d, 3)} for fid, cat, d in borderline
        ],
        "enc_berth_points": len(berths_sorted),
    }
    metadata: dict[str, Any] = {
        "artifact": BERTHS_FILENAME,
        "schema_version": "1.0",
        "adr": "ADR-012 (docs/02-architecture/decisions/ADR-012-staypoint-extraction-and-berth-anchorage-geometry.md)",
        "description": "Los Angeles / Long Beach berth-exclusion reference infrastructure: POLA Berth Lines, berth-adjacent ENC SLCONS pier/wharf lines, and ENC BERTHS points.",
        "sources": sources,
        "regulatory_or_effective_date": "Not applicable (no regulatory effective date). POLA Berth Lines were created 2014-02-03 and modified 2014-05-23; ENC layers reflect the chart as retrieved on 2026-12-02, not a 2025-01-01 chart.",
        "construction_rule": (
            "All 263 POLA Berth Lines (MultiLineString, unchanged); ENC SLCONS lines with CATSLC in {pier, wharf} whose "
            f"spherical minimum distance to any ENC BERTHS point is <= {SLCONS_BERTH_PROXIMITY_M} m (pure NumPy great-circle "
            "point-to-segment distance, raw full-precision coordinates); all 296 ENC BERTHS points. Coordinates rounded to "
            "7 decimal places. Excluded SLCONS categories: breakwater, seawall, rip rap, groin, mole, ramp, slipway, fender, blank."
        ),
        "selection_summary": selection,
        "berth_buffer_default_m": 75.0,
        "berth_buffer_sensitivity_m": [25.0, 50.0, 75.0],
        "berth_buffer_note": "75 m is a configurable, conservative engineering exclusion margin and initial hypothesis, not derived from vessel dimensions or source accuracy; 25/50/75 m sensitivity runs never select the default (ADR-012 Decision 2.2).",
        "confidence_level": "Moderate. Deterministic geometric exclusion against this supplied geometry is testable to 100%; real-world berth completeness is bounded by 2014 POLA lines, current-vintage ENC and weaker Long Beach coverage, and is audited post-hoc only (ADR-012 verification claims (a) vs (b)).",
        "known_limitations": [
            "No public berth polygons exist for either port; berth exclusion uses buffered lines and points.",
            "POLA Berth Lines date from 2014 ('operational' lines, not POLA Engineering pierhead lines); berths built or renumbered since 2014 are missing.",
            "Long Beach has no public berth lines; 28 Long Beach ENC berth points have no pier/wharf line within 100 m and rely on their point buffer.",
            "ENC BERTHS and SLCONS reflect the chart as retrieved on 2026-12-02, not 2025-01-01; re-querying the live service will not reproduce the pinned hashes.",
            "ENC LNDARE land mask is not used; buffers are not clipped against land.",
            "Recreational marinas (Cabrillo, Long Beach Shoreline, Alamitos Bay) are outside the commercial berth layers.",
            "Distances use a spherical Earth (<= ~0.5% vs WGS84); the SLCONS 50 m selection may differ from the pre-ADR UTM 11N analysis for borderline lines (see selection_summary).",
        ],
        "coordinate_precision": {"decimal_places": COORDINATE_DECIMALS, "note": PRECISION_NOTE},
        "spherical_model_note": SPHERICAL_NOTE,
        "non_circular_validation_rule": NON_CIRCULAR_RULE,
        "generated_by": "scripts/build_w4_reference_geometry.py",
        "reproduction_command": REPRODUCTION_COMMAND,
        "feature_count": len(out),
    }  # fmt: skip
    collection = {"type": "FeatureCollection", "metadata": metadata, "features": out}
    return collection, {"terms": terms, "selection": selection}


# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------


def dump_compact(document: Mapping[str, Any]) -> bytes:
    text = json.dumps(document, ensure_ascii=True, separators=(",", ":"), allow_nan=False)
    return (text + "\n").encode("ascii")


def render_readme(
    manifest: Mapping[str, str],
    mc_terms: Mapping[str, str],
    pola: Mapping[str, Any],
    outputs: Mapping[str, bytes],
) -> str:
    terms = pola["terms"]
    selection = pola["selection"]
    used = sorted(PINNED_SHA256)
    hash_rows = "\n".join(f"| `{rel}` | `{manifest[rel]}` |" for rel in used)
    output_rows = "\n".join(
        f"| `{name}` | {len(data):,} | `{hashlib.sha256(data).hexdigest()}` |"
        for name, data in outputs.items()
    )
    borderline = selection["enc_slcons_borderline_lines"]
    borderline_text = (
        ", ".join(f"FID {b['fid']} ({b['catslc']}, {b['min_distance_m']} m)" for b in borderline)
        or "none"
    )
    return f"""# `data/reference/` — ADR-012 Reference Geometry (non-AIS)

Derived, allowlisted reference geometry for W4-01 stay-point berth exclusion and anchorage
classification ([ADR-012](../../docs/02-architecture/decisions/ADR-012-staypoint-extraction-and-berth-anchorage-geometry.md)).
This directory contains **no AIS data**. Only the three files below may be tracked here
(ADR-012 Decision 1.6); adding any other file requires an ADR amendment. A repository test
(`tests/unit/test_reference_geometry.py`) enforces the allowlist, the 500 KB per-file limit,
this README and the Decision 1.5 metadata.

| File | Bytes | SHA-256 (as generated, LF line ending) |
|---|---|---|
{output_rows}
| `README.md` | — | (this file) |

## Files

- **`{ANCHORAGES_FILENAME}`** — 22 NOAA MarineCadastre anchorage features valid on
  **2025-01-01**, each with `zone_id`, `zone_name`, `cfr_section`, `zone_group`,
  `primary_rank`, `layer_role` (`primary` / `deep_draft_subzone` /
  `explosives_overlay_fallback`) and per-feature provenance (`source_layer`,
  `source_feature_id`, `source_sha256`). Ranks: B–G 1–6, N/P/Q 7–9, A-2 Part 1/2, B-1, E-1
  10–13, Anaheim Bay East/West 14–15, `EXPLOSIVES_ANCHORAGE` 16 (fallback only). Deep-draft
  sub-anchorages B-7, B-9, B-11, D-5, D-6, D-7 are flags only.
- **`{BERTHS_FILENAME}`** — {selection["pola_berth_lines"]} POLA Berth Lines
  ({selection["pola_berth_lines_tagged_polb"]} tagged Port of Long Beach),
  {selection["enc_slcons_selected"]} ENC `SLCONS` pier/wharf lines
  ({selection["enc_slcons_selected_pier"]} pier, {selection["enc_slcons_selected_wharf"]} wharf,
  {selection["enc_slcons_selected_length_km"]} km) within {SLCONS_BERTH_PROXIMITY_M} m of any ENC
  `BERTHS` point, and {selection["enc_berth_points"]} ENC `BERTHS` points.
- **`README.md`** — this provenance and usage manifest.

## Regulatory effective date

The anchorage geometry is the regulation in force on **2025-01-01** (pre-amendment text of
33 CFR § 110.214). The 2025-10-09 eCFR version applies **90 FR 43393** (USCG-2023-0868),
which moves the Anchorage F boundary (largest offset 1,391 m) and Anchorage G boundary
(782 m) and removes Anchorage A from Table 110.214(c). Do **not** use this artifact for
dates on or after 2025-10-09. Live NOAA ENC `ACHARE` is not used for any anchorage.

**Explosives Anchorage caveat.** {EXPLOSIVES_CAVEAT}

## Raw provenance (pinned SHA-256)

Raw downloads live only in the git-ignored
`experiments/outputs/w4_01_geometry_inventory/` (retrieved 2026-12-02). The builder verifies
every entry of its `SHA256SUMS.txt` and the pinned hashes below before processing, and stops
on any mismatch.

| Raw file | SHA-256 |
|---|---|
{hash_rows}

## Per-source access and use terms (as published; no blanket licence label)

**NOAA MarineCadastre Anchorages (InPort 48849)**
- Data access constraints: "{mc_terms["data_access_constraints"]}"
- Data use constraints: "{mc_terms["data_use_constraints"]}"
- Liability: {mc_terms["distribution_liability"]}
- Hub licence text: "{mc_terms["hub_license_info"]}"
- Stated positional accuracy: "{mc_terms["horizontal_positional_accuracy"]}" (this anchorage
  dataset only). Completeness: "{mc_terms["completeness_report"]}".

**Port of Los Angeles Berth Lines (`data.lacity.org` `9r7y-tdse`)**
- Licence: "{terms["license_name"]}" (`{terms["license_id"]}`, {terms["license_terms_link"]})
- Attribution: "{terms["attribution"]}"; data owner department: "{terms["data_owner_department"]}"
- Stated positional accuracy: not stated (compiled from field verification and as-built
  drawings, 2014 shapefile metadata). Original CRS: `{terms["original_projection"]}`.

**NOAA ENC Direct (`enc_harbour` layers 49 `BERTHS`, 85 `SLCONS`)**
- {ENC_TERMS}
- Stated positional accuracy: not stated per feature in the service.

**eCFR 33 CFR §§ 110.100, 110.214 (point-in-time 2025-01-01)** — official federal regulatory
text, used as the legal definition and verification oracle, not as geometry. Coordinates as
published (NAD 83 per § 110.214(b)).

## Precision is not accuracy

{PRECISION_NOTE}

## Construction notes

- {SPHERICAL_NOTE} No `shapely`/`pyproj`.
- `SLCONS` selection: spherical count = **{selection["enc_slcons_selected"]}** lines versus
  **{PRE_ADR_UTM_SLCONS_COUNT}** in the pre-ADR UTM 11N analysis. Candidate lines within
  ±{BORDERLINE_WINDOW_M} m of the {SLCONS_BERTH_PROXIMITY_M} m threshold: {borderline_text}.
- Berth buffer default 75 m (engineering margin; sensitivity 25/50/75 m) is applied at
  classification time, not baked into the geometry.

## Non-circular validation rule

{NON_CIRCULAR_RULE}

## Reproduction

```bash
{REPRODUCTION_COMMAND}
```

The build is deterministic: identical pinned inputs produce byte-identical outputs.
"""


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--inventory-dir", type=Path, default=DEFAULT_INVENTORY_DIR)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    args = parser.parse_args(argv)
    inventory_dir: Path = args.inventory_dir
    output_dir: Path = args.output_dir

    try:
        manifest = verify_inventory(inventory_dir)
        print(f"Verified {len(manifest)} SHA-256 entries in {inventory_dir / 'SHA256SUMS.txt'}")
        anchorages, mc_terms = build_anchorages(inventory_dir)
        berths, pola = build_berths(inventory_dir)
    except BuildError as exc:
        print(f"BUILD FAILED (fail-closed): {exc}", file=sys.stderr)
        return 1

    outputs = {
        ANCHORAGES_FILENAME: dump_compact(anchorages),
        BERTHS_FILENAME: dump_compact(berths),
    }
    readme = render_readme(manifest, mc_terms, pola, outputs).encode("utf-8")

    output_dir.mkdir(parents=True, exist_ok=True)
    for name, data in {**outputs, README_FILENAME: readme}.items():
        (output_dir / name).write_bytes(data)
        print(f"wrote {output_dir / name} ({len(data):,} bytes)")

    selection = pola["selection"]
    print(
        f"anchorage features: {anchorages['metadata']['feature_count']}; "
        f"berth features: {berths['metadata']['feature_count']}"
    )
    print(
        f"SLCONS selected (spherical, <= {SLCONS_BERTH_PROXIMITY_M} m): "
        f"{selection['enc_slcons_selected']} "
        f"(pier {selection['enc_slcons_selected_pier']}, wharf {selection['enc_slcons_selected_wharf']}, "
        f"{selection['enc_slcons_selected_length_km']} km) vs pre-ADR UTM 11N {PRE_ADR_UTM_SLCONS_COUNT}"
    )
    print(f"borderline (+/-{BORDERLINE_WINDOW_M} m): {selection['enc_slcons_borderline_lines']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
