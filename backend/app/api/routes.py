"""REST API routes for Orthyn's architecture scan and impact analysis."""

from fastapi import APIRouter, HTTPException, Query, status

from app.rules import ArchitectureConfigError
from app.services import run_architecture_analysis

from .schemas import (
    ErrorResponse,
    ImpactResponse,
    ScanListItem,
    ScanRequest,
    ScanResponse,
    new_scan_id,
)
from .store import ScanStore

router = APIRouter(prefix="/api/v1")

# Module-level store instance shared by all route handlers.
# In production this would be replaced by a dependency-injected, database-backed store.
store = ScanStore()


# ---------------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------------

@router.get(
    "/health",
    response_model=dict[str, str],
    summary="Health check",
    tags=["health"],
)
def health_check() -> dict[str, str]:
    """Return service status and version."""
    return {"status": "ok", "version": "0.1.0"}


# ---------------------------------------------------------------------------
# Scans
# ---------------------------------------------------------------------------

@router.post(
    "/scans",
    response_model=ScanResponse,
    status_code=status.HTTP_201_CREATED,
    responses={400: {"model": ErrorResponse}, 422: {"model": ErrorResponse}},
    summary="Start a new architecture scan",
    tags=["scans"],
)
def create_scan(request: ScanRequest) -> ScanResponse:
    """Scan a Python project, build its architecture graph and store the result.

    The pipeline runs ``PythonASTAnalyzer`` + ``assign_layers_to_graph`` +
    rule evaluation via :func:`run_architecture_analysis`.
    """
    try:
        result = run_architecture_analysis(
            project_path=request.project_path,
            config_path=request.config_path,
        )
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Project path not found: '{request.project_path}'",
        ) from exc
    except NotADirectoryError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Project path must be a directory: '{request.project_path}'",
        ) from exc
    except IsADirectoryError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except ArchitectureConfigError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    scan_id = new_scan_id()
    stored = store.create(
        scan_id=scan_id,
        project_name=result.snapshot.project_name,
        graph=result.graph,
        snapshot=result.snapshot,
    )
    return ScanResponse(scan_id=stored.scan_id, snapshot=stored.snapshot)


@router.get(
    "/scans",
    response_model=list[ScanListItem],
    summary="List all scans",
    tags=["scans"],
)
def list_scans() -> list[ScanListItem]:
    """Return a summary list of all previously executed scans."""
    items: list[ScanListItem] = []
    for stored in store.list_all():
        items.append(
            ScanListItem(
                scan_id=stored.scan_id,
                project_name=stored.project_name,
                created_at=stored.created_at,
                summary=stored.snapshot.summary,
            )
        )
    return items


@router.get(
    "/scans/{scan_id}",
    response_model=dict,
    responses={404: {"model": ErrorResponse}},
    summary="Get full scan snapshot",
    tags=["scans"],
)
def get_scan(scan_id: str) -> dict:
    """Return the full :class:`ArchitectureSnapshot` for a scan."""
    stored = store.get(scan_id)
    if stored is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Scan '{scan_id}' not found",
        )
    return stored.snapshot.model_dump()


@router.get(
    "/scans/{scan_id}/violations",
    response_model=list[dict],
    responses={404: {"model": ErrorResponse}},
    summary="Get violations for a scan",
    tags=["violations"],
)
def get_violations(
    scan_id: str,
    severity: str | None = Query(
        default=None,
        description="Filter by severity (case-insensitive): critical, high, medium, low.",
    ),
) -> list[dict]:
    """Return violations for a scan, optionally filtered by severity."""
    stored = store.get(scan_id)
    if stored is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Scan '{scan_id}' not found",
        )
    violations = store.get_violations(scan_id, severity=severity)
    return [v.model_dump() for v in violations]


@router.get(
    "/scans/{scan_id}/impact",
    response_model=ImpactResponse,
    responses={404: {"model": ErrorResponse}},
    summary="Get impact analysis for a node",
    tags=["impact"],
)
def get_impact(
    scan_id: str,
    node_id: str = Query(
        ...,
        description="Node id to analyze (e.g. 'models.db_models').",
    ),
) -> ImpactResponse:
    """Return direct dependencies and upstream impacted nodes for ``node_id``."""
    stored = store.get(scan_id)
    if stored is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Scan '{scan_id}' not found",
        )

    impact = store.get_impact(scan_id, node_id)
    if impact is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Node '{node_id}' not found in scan '{scan_id}'",
        )
    return impact
