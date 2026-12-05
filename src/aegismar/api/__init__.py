"""Read-only, stateless FastAPI service over the W5-01 analytical store (W6-01)."""

from aegismar.api.main import (
    API_VERSION,
    DEFAULT_HOST,
    DEFAULT_PORT,
    ApiSettings,
    app,
    build_store,
    create_app,
    serve,
)

__all__ = [
    "API_VERSION",
    "DEFAULT_HOST",
    "DEFAULT_PORT",
    "ApiSettings",
    "app",
    "build_store",
    "create_app",
    "serve",
]
