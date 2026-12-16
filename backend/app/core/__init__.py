"""Public API exports for Orthyn's core graph models and graph engine.

Re-exports all primary schema classes and UnifiedGraph so downstream modules
(analyzers, rules engine, API routers) can import directly from `app.core`.
"""

from app.core.graph import UnifiedGraph
from app.core.models import (
    ArchitectureSnapshot,
    Edge,
    Evidence,
    EvidenceSource,
    GraphSummary,
    Node,
    NodeType,
    RelationType,
    Severity,
    Violation,
)

# Explicitly declare the public surface exported when importing from app.core
__all__ = [
    "ArchitectureSnapshot",
    "Edge",
    "Evidence",
    "EvidenceSource",
    "GraphSummary",
    "Node",
    "NodeType",
    "RelationType",
    "Severity",
    "UnifiedGraph",
    "Violation",
]
