"""Pydantic v2 request/response models for the Orthyn REST API."""

from datetime import UTC, datetime
from uuid import uuid4

from pydantic import BaseModel, Field

from app.core.models import ArchitectureSnapshot, GraphSummary


class ScanRequest(BaseModel):
    """Request body for starting a new architecture scan."""

    project_path: str = Field(
        ..., min_length=1, description="Root directory of the Python project to scan."
    )
    config_path: str | None = Field(
        default=None, description="Optional explicit path to architecture.yaml."
    )


class ScanResponse(BaseModel):
    """Response body returned after a successful scan creation."""

    scan_id: str = Field(..., description="Unique identifier for the created scan.")
    snapshot: ArchitectureSnapshot = Field(
        ..., description="Full architecture snapshot for the scanned project."
    )


class ScanListItem(BaseModel):
    """Summary entry for a previously executed scan."""

    scan_id: str
    project_name: str
    created_at: datetime
    summary: GraphSummary


class ImpactResponse(BaseModel):
    """Impact analysis result for a single graph node."""

    node_id: str
    direct_dependencies: list[str] = Field(default_factory=list)
    impacted_nodes: list[str] = Field(default_factory=list)
    impact_count: int = Field(default=0, ge=0)


class ErrorResponse(BaseModel):
    """Standard error response body."""

    detail: str = Field(..., min_length=1)


def new_scan_id() -> str:
    """Generate a new UUID-based scan identifier."""
    return str(uuid4())


def utc_now() -> datetime:
    """Return the current UTC timestamp."""
    return datetime.now(UTC)
