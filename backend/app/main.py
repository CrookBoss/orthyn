"""Orthyn Engine application entry point.

Re-exports the FastAPI application from :mod:`app.api.main` so that both
``uvicorn app.api.main:app`` and ``uvicorn app.main:app`` serve the full
``/api/v1`` surface with CORS enabled.
"""

from app.api.main import app

__all__ = ["app"]
