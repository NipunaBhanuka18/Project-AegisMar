"""Automated benchmark harnesses that span more than one pipeline stage (W8-01)."""

from aegismar.benchmarking.w8_01 import (
    BENCHMARK_NAME,
    BENCHMARK_SCHEMA_VERSION,
    DEFAULT_API_ENDPOINTS,
    ApiEndpoint,
    StageSpec,
    W801BenchmarkConfig,
    add_h1_significance,
    holm_adjust,
    paired_sign_flip_p_value,
    run_api_benchmark,
    run_stage_trials,
    run_w8_01_benchmark,
    summarize_latency,
)

__all__ = [
    "BENCHMARK_NAME",
    "BENCHMARK_SCHEMA_VERSION",
    "DEFAULT_API_ENDPOINTS",
    "ApiEndpoint",
    "StageSpec",
    "W801BenchmarkConfig",
    "add_h1_significance",
    "holm_adjust",
    "paired_sign_flip_p_value",
    "run_api_benchmark",
    "run_stage_trials",
    "run_w8_01_benchmark",
    "summarize_latency",
]
