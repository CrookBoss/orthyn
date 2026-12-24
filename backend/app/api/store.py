"""In-memory scan store with a clean class interface for future SQL/PostgreSQL migration.

All route code depends only on the :class:`ScanStore` interface, so swapping in a
database-backed implementation later requires no changes to ``routes.py``.
"""

from datetime import UTC, datetime
from uuid import uuid4

from app.core.graph import UnifiedGraph
from app.core.models import ArchitectureSnapshot, GraphSummary, Violation

from .schemas import ImpactResponse, new_scan_id, utc_now


class StoredScan:
    """A single stored scan result."""

    def __init__(
        self,
        *,
        scan_id: str,
        project_name: str,
        graph: UnifiedGraph,
        snapshot: ArchitectureSnapshot,
        created_at: datetime | None = None,
    ) -> None:
        self.scan_id = scan_id
        self.project_name = project_name
        self.graph = graph
        self.snapshot = snapshot
        self.created_at = created_at or utc_now()


class ScanStore:
    """Thread-unsafe in-memory scan repository.

    Attributes:
        scans: Mapping of ``scan_id`` -> :class:`StoredScan`.
    """

    def __init__(self) -> None:
        self._scans: dict[str, StoredScan] = {}

    # -- creation ---------------------------------------------------------

    def create(
        self,
        *,
        project_name: str,
        graph: UnifiedGraph,
        snapshot: ArchitectureSnapshot,
        scan_id: str | None = None,
    ) -> StoredScan:
        """Store a completed scan and return the stored record."""
        sid = scan_id or new_scan_id()
        stored = StoredScan(
            scan_id=sid,
            project_name=project_name,
            graph=graph,
            snapshot=snapshot,
        )
        self._scans[sid] = stored
        return stored

    # -- retrieval --------------------------------------------------------

    def get(self, scan_id: str) -> StoredScan | None:
        """Return a stored scan by id, or ``None`` when not found."""
        return self._scans.get(scan_id)

    def list_all(self) -> list[StoredScan]:
        """Return all stored scans, most recent first."""
        return sorted(self._scans.values(), key=lambda s: s.created_at, reverse=True)

    # -- domain queries ---------------------------------------------------

    def get_violations(
        self,
        scan_id: str,
        *,
        severity: str | None = None,
    ) -> list[Violation]:
        """Return violations for a scan, optionally filtered by severity.

        The severity filter is case-insensitive (e.g. ``critical`` and ``CRITICAL``
        both match ``Severity.CRITICAL``).
        """
        stored = self.get(scan_id)
        if stored is None:
            return []

        violations = list(stored.snapshot.violations)
        if severity is not None:
            target = severity.strip().lower()
            violations = [
                v
                for v in violations
                if v.severity.value.lower() == target
            ]
        return violations

    def get_impact(self, scan_id: str, node_id: str) -> ImpactResponse | None:
        """Return direct dependencies and upstream blast radius for a node.

        Returns ``None`` when the scan or the node is not found.
        """
        stored = self.get(scan_id)
        if stored is None:
            return None

        graph = stored.graph
        try:
            direct_deps = graph.get_direct_dependencies(node_id)
        except ValueError:
            return None

        try:
            impacted = graph.get_impact_scope(node_id)
        except ValueError:
            return None

        return ImpactResponse(
            node_id=node_id,
            direct_dependencies=direct_deps,
            impacted_nodes=impacted,
            impact_count=len(impacted),
        )

    # -- convenience ------------------------------------------------------

    def __len__(self) -> int:
        return len(self._scans)

    def __contains__(self, scan_id: str) -> bool:
        return scan_id in self._scans
