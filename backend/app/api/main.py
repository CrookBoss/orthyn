"""FastAPI application factory for Orthyn's REST API.

Can be run directly::

    uvicorn app.api.main:app --reload

The same ``app`` instance is re-exported from ``app.main`` so that
``uvicorn app.main:app`` also serves all /api/v1 endpoints with CORS enabled.
"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .routes import router

app = FastAPI(
    title="Orthyn Engine API",
    version="0.1.0",
    description="Local-first Architecture Intelligence Platform REST API",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(router)
