"""ADR-012 Decision 1.6 repository guard and reference-geometry sanity tests (W4-01).

Enforces the narrow ``data/reference/`` allowlist, the 500 KB per-file limit, the provenance
README and the Decision 1.5 metadata, then runs pure-geometry smoke checks (zero AIS data).

Smoke coordinates inside anchorages are taken from the **2025-01-01 eCFR text** of
33 CFR 110.214 (deep-draft circle centres, the explosives circle centre, and points derived
from published vertices), an oracle independent of the MarineCadastre geometry under test.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from aegismar.staypoint import (
    DEEP_DRAFT_SUBZONE_IDS,
    EXPLOSIVES_ANCHORAGE_ID,
    REQUIRED_ANCHORAGE_METADATA_FIELDS,
    REQUIRED_FEATURE_PROVENANCE_FIELDS,
    AnchorageLayer,
    BerthExclusionLayer,
    classify_point,
    missing_metadata_fields,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
REFERENCE_DIR = REPO_ROOT / "data" / "reference"
ANCHORAGES_PATH = REFERENCE_DIR / "lalb_anchorages_20250101.geojson"
BERTHS_PATH = REFERENCE_DIR / "lalb_berth_infrastructure.geojson"
README_PATH = REFERENCE_DIR / "README.md"

ALLOWLIST = frozenset(
    {
        "README.md",
        "lalb_anchorages_20250101.geojson",
        "lalb_berth_infrastructure.geojson",
        ".gitkeep",
    }
)
MAX_FILE_BYTES = 500 * 1024  # 512,000 bytes (ADR-012 Decision 1.6)

EXPECTED_RANKS: dict[str, int] = {
    "B": 1,
    "C": 2,
    "D": 3,
    "E": 4,
    "F": 5,
    "G": 6,
    "N": 7,
    "P": 8,
    "Q": 9,
    "A-2 Part 1": 10,
    "A-2 Part 2": 11,
    "B-1": 12,
    "E-1": 13,
    "Anaheim Bay East": 14,
    "Anaheim Bay West": 15,
    EXPLOSIVES_ANCHORAGE_ID: 16,
}
EXPECTED_POLA_LINES = 263
EXPECTED_SLCONS_LINES = 164  # spherical <= 50.0 m selection (pre-ADR UTM 11N analysis: 163)
EXPECTED_SLCONS_PIER = 142
EXPECTED_SLCONS_WHARF = 22
EXPECTED_BERTH_POINTS = 296


def dms(degrees: int, minutes: int, seconds: float) -> float:
    return degrees + minutes / 60.0 + seconds / 3600.0


@pytest.fixture(scope="module")
def anchorages() -> AnchorageLayer:
    return AnchorageLayer.load(ANCHORAGES_PATH)


@pytest.fixture(scope="module")
def berths() -> BerthExclusionLayer:
    return BerthExclusionLayer.load(BERTHS_PATH)


# ---------------------------------------------------------------------------
# Repository guard (ADR-012 Decision 1.6)
# ---------------------------------------------------------------------------


class TestRepositoryGuard:
    def test_reference_directory_exists(self) -> None:
        assert REFERENCE_DIR.is_dir()

    def test_present_files_are_allowlisted(self) -> None:
        present = {
            p.relative_to(REFERENCE_DIR).as_posix() for p in REFERENCE_DIR.rglob("*") if p.is_file()
        }
        unexpected = sorted(present - ALLOWLIST)
        assert unexpected == [], (
            f"Files under data/reference/ not in the ADR-012 allowlist: {unexpected}"
        )

    def test_tracked_files_are_allowlisted(self) -> None:
        git = shutil.which("git")
        if git is None or not (REPO_ROOT / ".git").exists():
            pytest.skip("git repository not available")
        listed = subprocess.run(
            [git, "ls-files", "--", "data/reference"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.split()
        tracked = {Path(name).relative_to("data/reference").as_posix() for name in listed}
        assert sorted(tracked - ALLOWLIST) == []

    def test_file_sizes_within_limit(self) -> None:
        for path in REFERENCE_DIR.rglob("*"):
            if path.is_file():
                size = path.stat().st_size
                assert size <= MAX_FILE_BYTES, f"{path.name} is {size} bytes (> {MAX_FILE_BYTES})"

    def test_required_files_present(self) -> None:
        for path in (README_PATH, ANCHORAGES_PATH, BERTHS_PATH):
            assert path.is_file(), f"missing {path.relative_to(REPO_ROOT)}"

    def test_readme_documents_provenance_and_terms(
        self, anchorages: AnchorageLayer, berths: BerthExclusionLayer
    ) -> None:
        text = README_PATH.read_text(encoding="utf-8")
        for layer in (anchorages, berths):
            for source in layer.metadata["sources"]:
                assert source["raw_sha256"] in text, source["source_name"]
        for phrase in (
            "2025-01-01",
            "90 FR 43393",
            "Creative Commons 1.0 Universal",
            "For coastal and ocean planning",
            "not intended for navigation purpose",
            "NOT positional accuracy",
            "Decision 1.4",
            "uv run python scripts/build_w4_reference_geometry.py",
            "activated",
        ):
            assert phrase in text, phrase


# ---------------------------------------------------------------------------
# Artifact content (Decision 1.5 metadata, counts, ranks, provenance)
# ---------------------------------------------------------------------------


def _all_coordinates(value: Any) -> list[float]:
    if isinstance(value, list):
        return [c for item in value for c in _all_coordinates(item)]
    return [float(value)]


class TestAnchorageArtifact:
    def test_metadata_complete(self, anchorages: AnchorageLayer) -> None:
        missing = missing_metadata_fields(anchorages.metadata, REQUIRED_ANCHORAGE_METADATA_FIELDS)
        assert missing == ()
        assert anchorages.metadata["regulatory_or_effective_date"] == "2025-01-01"
        assert "90 FR 43393" in anchorages.metadata["regulatory_caveat"]
        assert "activated" in anchorages.metadata["explosives_activation_caveat"]
        assert anchorages.metadata["coordinate_precision"]["decimal_places"] == 7
        assert "NOT positional accuracy" in anchorages.metadata["coordinate_precision"]["note"]
        oracle = anchorages.metadata["verification_oracle"]
        assert oracle["ecfr_110_214_2025_01_01_sha256"].startswith("d16c72c9")
        assert oracle["ecfr_110_100_2025_01_01_sha256"].startswith("670bd02f")

    def test_counts_ranks_and_roles(self, anchorages: AnchorageLayer) -> None:
        assert len(anchorages.zones) == 22
        ranked = {z.zone_id: z.primary_rank for z in anchorages.zones if z.primary_rank is not None}
        assert ranked == EXPECTED_RANKS
        roles = {z.zone_id: z.layer_role for z in anchorages.zones}
        assert {k for k, v in roles.items() if v == "deep_draft_subzone"} == set(
            DEEP_DRAFT_SUBZONE_IDS
        )
        assert [k for k, v in roles.items() if v == "explosives_overlay_fallback"] == [
            EXPLOSIVES_ANCHORAGE_ID
        ]
        assert sum(1 for v in roles.values() if v == "primary") == 15
        groups = {z.zone_id: z.zone_group for z in anchorages.zones}
        assert groups["B"] == "commercial" and groups["Q"] == "general"
        assert groups["B-1"] == "special" and groups["Anaheim Bay East"] == "naval_explosives"
        assert anchorages.zone("F").cfr_section == "33 CFR 110.214(b)(6)"

    def test_feature_provenance_and_precision(self, anchorages: AnchorageLayer) -> None:
        source_hashes = {s["raw_sha256"] for s in anchorages.metadata["sources"]}
        for zone in anchorages.zones:
            for name in REQUIRED_FEATURE_PROVENANCE_FIELDS:
                assert zone.properties.get(name) not in (None, ""), (zone.zone_id, name)
            assert zone.properties["source_sha256"] in source_hashes
        for polygon in (p for z in anchorages.zones for p in z.geometry.polygons):
            for ring in polygon.rings:
                for value in (*ring.lons.tolist(), *ring.lats.tolist()):
                    assert round(value, 7) == value


class TestBerthArtifact:
    def test_metadata_complete(self, berths: BerthExclusionLayer) -> None:
        assert missing_metadata_fields(berths.metadata) == ()
        assert berths.metadata["berth_buffer_default_m"] == 75.0
        assert berths.metadata["berth_buffer_sensitivity_m"] == [25.0, 50.0, 75.0]
        assert "NOT positional accuracy" in berths.metadata["coordinate_precision"]["note"]
        names = " ".join(s["source_name"] for s in berths.metadata["sources"])
        assert "Port of Los Angeles" in names and "SLCONS" in names and "BERTHS" in names

    def test_counts(self, berths: BerthExclusionLayer) -> None:
        kinds: dict[str, int] = {}
        for feature in berths.features:
            kind = feature.properties["infrastructure_type"]
            kinds[kind] = kinds.get(kind, 0) + 1
        assert kinds == {
            "pola_berth_line": EXPECTED_POLA_LINES,
            "enc_slcons_pier": EXPECTED_SLCONS_PIER,
            "enc_slcons_wharf": EXPECTED_SLCONS_WHARF,
            "enc_berth_point": EXPECTED_BERTH_POINTS,
        }
        assert EXPECTED_SLCONS_PIER + EXPECTED_SLCONS_WHARF == EXPECTED_SLCONS_LINES
        summary = berths.metadata["selection_summary"]
        assert summary["enc_slcons_selected"] == EXPECTED_SLCONS_LINES
        assert summary["enc_slcons_pre_adr_utm11n_count"] == 163
        assert len(berths) == EXPECTED_POLA_LINES + EXPECTED_SLCONS_LINES + EXPECTED_BERTH_POINTS

    def test_slcons_rule_and_provenance(self, berths: BerthExclusionLayer) -> None:
        source_hashes = {s["raw_sha256"] for s in berths.metadata["sources"]}
        for feature in berths.features:
            props = feature.properties
            for name in REQUIRED_FEATURE_PROVENANCE_FIELDS:
                assert props.get(name) not in (None, ""), (feature.feature_id, name)
            assert props["source_sha256"] in source_hashes
            if props["infrastructure_type"].startswith("enc_slcons_"):
                assert props["catslc"] in ("pier", "wharf")
                assert props["nearest_enc_berth_point_distance_m"] <= 50.0
            for value in _all_coordinates(feature.geometry["coordinates"]):
                assert round(value, 7) == value


# ---------------------------------------------------------------------------
# Reference smoke assertions (pure geometry, eCFR 2025-01-01 oracle points)
# ---------------------------------------------------------------------------


class TestReferenceSmoke:
    def test_inside_commercial_b(
        self, berths: BerthExclusionLayer, anchorages: AnchorageLayer
    ) -> None:
        # 33-44'00" N, 118-13'30" W: between B's CFR west edge (118-13'50") and east edges.
        result = classify_point(dms(33, 44, 0), -dms(118, 13, 30), berths, anchorages)
        assert result.classification == "ANCHORED_DESIGNATED"
        assert result.primary_anchorage_zone == "B"
        assert result.all_matching_anchorages == ("B",)
        assert result.deep_draft_subzone is None and result.special_anchorage_overlay is None

    def test_deep_draft_b7_centre(
        self, berths: BerthExclusionLayer, anchorages: AnchorageLayer
    ) -> None:
        # 110.214(a)(2)(i)(A): B-7 centre 33-43'52.0" N, 118-12'47.9" W.
        result = classify_point(dms(33, 43, 52.0), -dms(118, 12, 47.9), berths, anchorages)
        assert result.primary_anchorage_zone == "B"
        assert result.deep_draft_subzone == "B-7"
        assert result.special_anchorage_overlay is None

    def test_inside_d_with_explosives_overlay(
        self, berths: BerthExclusionLayer, anchorages: AnchorageLayer
    ) -> None:
        # 110.214(b)(11): explosives circle centre 33-43'37.0" N, 118-09'05.3" W (inside D).
        result = classify_point(dms(33, 43, 37.0), -dms(118, 9, 5.3), berths, anchorages)
        assert result.primary_anchorage_zone == "D"
        assert result.special_anchorage_overlay == EXPLOSIVES_ANCHORAGE_ID
        # D-6 centre 33-43'40.5" N, 118-09'57.5" W: D + deep-draft flag + explosives overlay.
        d6 = classify_point(dms(33, 43, 40.5), -dms(118, 9, 57.5), berths, anchorages)
        assert (d6.primary_anchorage_zone, d6.deep_draft_subzone) == ("D", "D-6")
        assert d6.special_anchorage_overlay == EXPLOSIVES_ANCHORAGE_ID

    def test_q_x_d_cfr_wedge(self, berths: BerthExclusionLayer, anchorages: AnchorageLayer) -> None:
        # D east edge 118-08'12.6" W; Q west edge 118-08'12.9"/13.0" W => wedge between them.
        result = classify_point(dms(33, 44, 0), -dms(118, 8, 12.75), berths, anchorages)
        assert result.primary_anchorage_zone == "D"
        assert {"D", "Q"} <= set(result.all_matching_anchorages)

    def test_inside_commercial_f(
        self, berths: BerthExclusionLayer, anchorages: AnchorageLayer
    ) -> None:
        # Mean of the four 2025-01-01 CFR vertices of F (pre-90 FR 43393 boundary).
        result = classify_point(dms(33, 41, 12.7), -dms(118, 7, 54.6), berths, anchorages)
        assert result.primary_anchorage_zone == "F"
        assert result.all_matching_anchorages == ("F",)

    def test_explosives_outer_fallback(
        self, berths: BerthExclusionLayer, anchorages: AnchorageLayer
    ) -> None:
        # ~1.57 km E of the circle centre: east of D (118-08'12.6"), south of Q (33-43'38.4"),
        # north of F (33-43'05.1") => only the explosives circle.
        result = classify_point(dms(33, 43, 30), -dms(118, 8, 5), berths, anchorages)
        assert result.classification == "ANCHORED_DESIGNATED"
        assert result.primary_anchorage_zone == EXPLOSIVES_ANCHORAGE_ID
        assert result.special_anchorage_overlay == EXPLOSIVES_ANCHORAGE_ID
        assert result.all_matching_anchorages == (EXPLOSIVES_ANCHORAGE_ID,)

    def test_outside_everything(
        self, berths: BerthExclusionLayer, anchorages: AnchorageLayer
    ) -> None:
        result = classify_point(33.60, -118.30, berths, anchorages)
        assert result.classification == "STATIONARY_UNDESIGNATED"

    def test_on_pola_berth_line(
        self, berths: BerthExclusionLayer, anchorages: AnchorageLayer
    ) -> None:
        # First vertex of POLA "B 200G" as published in the artifact.
        lon, lat = -118.2451827, 33.7757689
        result = classify_point(lat, lon, berths, anchorages)
        assert result.classification == "BERTHED"
        assert result.min_berth_distance_m is not None and result.min_berth_distance_m < 1e-6
        assert result.nearest_berth_id is not None and result.nearest_berth_id.startswith("pola:")

    def test_berth_inside_n_is_berthed_with_overlap(
        self, berths: BerthExclusionLayer, anchorages: AnchorageLayer
    ) -> None:
        # ADR-012 Decision 2.2: POLA berth "B 29" lies entirely inside Anchorage N.
        feature = next(f for f in berths.features if f.properties.get("berth_name") == "B 29")
        lon, lat = feature.geometry["coordinates"][0][0]
        assert anchorages.zone("N").contains(lat, lon)
        result = classify_point(lat, lon, berths, anchorages)
        assert result.classification == "BERTHED"
        assert result.overlapping_anchorage_zone == "N"
        assert result.primary_anchorage_zone is None

    def test_commercial_vertices_clear_of_berth_buffer(
        self, berths: BerthExclusionLayer, anchorages: AnchorageLayer
    ) -> None:
        # Partial (vertex-only) check of ADR-012 Decision 2.2: commercial anchorages B-G and the
        # explosives circle are > 75 m from every berth feature (ADR minimum: E at 98.3 m).
        for zone_id in ("B", "C", "D", "E", "F", "G", EXPLOSIVES_ANCHORAGE_ID):
            ring = anchorages.zone(zone_id).geometry.polygons[0].exterior
            for lon, lat in zip(ring.lons.tolist(), ring.lats.tolist(), strict=True):
                nearest = berths.nearest(lat, lon)
                assert nearest is not None and nearest.distance_m > 75.0, (zone_id, lat, lon)
