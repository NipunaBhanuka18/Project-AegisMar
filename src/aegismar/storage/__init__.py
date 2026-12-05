"""Analytical storage layer: in-process DuckDB over Parquet and validated GeoJSON layers (W5-01)."""

from aegismar.storage.duckdb_engine import (
    ANOMALY_FACTOR_NAMES,
    ANOMALY_FACTOR_SCORE_KEYS,
    ANOMALY_METADATA_KEYS,
    ANOMALY_OBSERVED_KEYS,
    ANOMALY_PROPERTY_KEYS,
    ANOMALY_QUALITY_KEYS,
    ANOMALY_SCHEMA_VERSION,
    METRICS_ROLE_FLAG_ONLY,
    METRICS_ROLE_PRIMARY,
    AegisMarDuckDB,
    load_strict_json,
    validate_vessel_anomaly_v1,
    write_geojson,
)

__all__ = [
    "ANOMALY_FACTOR_NAMES",
    "ANOMALY_FACTOR_SCORE_KEYS",
    "ANOMALY_METADATA_KEYS",
    "ANOMALY_OBSERVED_KEYS",
    "ANOMALY_PROPERTY_KEYS",
    "ANOMALY_QUALITY_KEYS",
    "ANOMALY_SCHEMA_VERSION",
    "METRICS_ROLE_FLAG_ONLY",
    "METRICS_ROLE_PRIMARY",
    "AegisMarDuckDB",
    "load_strict_json",
    "validate_vessel_anomaly_v1",
    "write_geojson",
]
