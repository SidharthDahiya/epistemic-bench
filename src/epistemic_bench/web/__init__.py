"""FastAPI web server for the Interactive Explorer and local blind human-audit workspace."""

from epistemic_bench.web.app import app, create_app

__all__ = ["app", "create_app"]
