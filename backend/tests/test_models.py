"""Unit tests for Orthyn's core Pydantic models and UnifiedGraph engine.

Covers field validation bounds, multi-source evidence merging and deduplication,
strict endpoint existence checks, upstream impact analysis, circular dependency
detection, and JSON snapshot round-trip serialization.
"""

import pytest
from pydantic import ValidationError

from app.core import (
    ArchitectureSnapshot,
    Edge,
    Evidence,
    EvidenceSource,
    Node,
    NodeType,
    RelationType,
    Severity,
    UnifiedGraph,
    Violation,
)


def test_evidence_validation_bounds() -> None:
    """Verify Pydantic rejects out-of-range confidence scores and line numbers."""
    with pytest.raises(ValidationError):
        Evidence(
            source_type=EvidenceSource.CODE,
            observed_value="import db",
            confidence=1.5,  # Confidence must stay within [0.0, 1.0]
        )

    with pytest.raises(ValidationError):
        Evidence(
            source_type=EvidenceSource.CODE,
            observed_value="import db",
            line_number=0,  # Source line numbers are 1-based
        )


def test_multi_source_evidence_merges_into_single_edge() -> None:
    """Verify code and runtime proofs merge onto one edge without duplicate entries."""
    graph = UnifiedGraph(project_name="demo-ecommerce")
    graph.add_node(
        Node(id="service.payment", name="Payment Service", node_type=NodeType.SERVICE)
    )
    graph.add_node(
        Node(id="db.payment", name="Payment DB", node_type=NodeType.DATABASE)
    )

    code_evidence = Evidence(
        source_type=EvidenceSource.CODE,
        observed_value="sqlalchemy.create_engine(PAYMENT_DB_URL)",
        file_path="backend/services/payment.py",
        line_number=42,
        confidence=0.9,
    )
    runtime_evidence = Evidence(
        source_type=EvidenceSource.RUNTIME,
        observed_value="otel.trace: service.payment -> db.payment",
        confidence=1.0,
    )

    graph.add_edge(
        Edge(
            source_id="service.payment",
            target_id="db.payment",
            relation_type=RelationType.READS_WRITES,
            evidences=[code_evidence],
        )
    )
    # Re-adding the same relation with runtime + duplicate code proof should deduplicate
    graph.add_edge(
        Edge(
            source_id="service.payment",
            target_id="db.payment",
            relation_type=RelationType.READS_WRITES,
            evidences=[runtime_evidence, code_evidence],
        )
    )

    snapshot = graph.to_snapshot()
    assert snapshot.summary.edge_count == 1

    edge = graph.get_edge("service.payment", "db.payment", RelationType.READS_WRITES)
    assert edge is not None
    assert len(edge.evidences) == 2
    assert edge.confidence == 1.0
    assert edge.sources == [EvidenceSource.CODE, EvidenceSource.RUNTIME]


def test_add_edge_rejects_missing_nodes() -> None:
    """Verify adding an edge fails fast when either endpoint node is missing."""
    graph = UnifiedGraph(project_name="demo")
    graph.add_node(Node(id="a", name="A", node_type=NodeType.MODULE))

    with pytest.raises(ValueError, match="Target node 'b' does not exist"):
        graph.add_edge(
            Edge(
                source_id="a",
                target_id="b",
                relation_type=RelationType.IMPORTS,
            )
        )


def test_impact_scope_and_direct_dependencies() -> None:
    """Verify direct outgoing dependencies and transitive upstream blast radius."""
    graph = UnifiedGraph(project_name="layered_app")
    for node_id in ("frontend", "api", "service", "database"):
        graph.add_node(Node(id=node_id, name=node_id.title(), node_type=NodeType.LAYER))

    # Build a 4-tier dependency chain: frontend -> api -> service -> database
    graph.add_edge(
        Edge(source_id="frontend", target_id="api", relation_type=RelationType.CALLS)
    )
    graph.add_edge(
        Edge(source_id="api", target_id="service", relation_type=RelationType.IMPORTS)
    )
    graph.add_edge(
        Edge(
            source_id="service",
            target_id="database",
            relation_type=RelationType.READS_WRITES,
        )
    )

    assert graph.get_direct_dependencies("api") == ["service"]
    # Changing the database impacts every upstream layer in the chain
    assert graph.get_impact_scope("database") == ["api", "frontend", "service"]
    assert graph.get_impact_scope("frontend") == []


def test_cycle_detection() -> None:
    """Verify simple circular dependency chains are detected accurately."""
    graph = UnifiedGraph(project_name="cycling-app")
    for node_id in ("mod.a", "mod.b", "mod.c"):
        graph.add_node(Node(id=node_id, name=node_id, node_type=NodeType.MODULE))

    graph.add_edge(
        Edge(source_id="mod.a", target_id="mod.b", relation_type=RelationType.IMPORTS)
    )
    graph.add_edge(
        Edge(source_id="mod.b", target_id="mod.c", relation_type=RelationType.IMPORTS)
    )
    graph.add_edge(
        Edge(source_id="mod.c", target_id="mod.a", relation_type=RelationType.IMPORTS)
    )

    cycles = graph.detect_cycles()
    assert len(cycles) == 1
    assert set(cycles[0]) == {"mod.a", "mod.b", "mod.c"}


def test_snapshot_json_round_trip() -> None:
    """Verify an exported ArchitectureSnapshot survives JSON serialization intact."""
    graph = UnifiedGraph(project_name="orthyn-demo")
    graph.add_node(
        Node(id="frontend", name="Frontend", node_type=NodeType.LAYER, layer="frontend")
    )
    graph.add_node(
        Node(id="db", name="Database", node_type=NodeType.DATABASE, layer="database")
    )

    violation_evidence = Evidence(
        source_type=EvidenceSource.CODE,
        observed_value="from backend.models import User",
        file_path="frontend/checkout.py",
        line_number=12,
        rule_id="frontend-no-database",
    )
    graph.add_edge(
        Edge(
            source_id="frontend",
            target_id="db",
            relation_type=RelationType.IMPORTS,
            evidences=[violation_evidence],
        )
    )
    graph.add_violation(
        Violation(
            rule_id="frontend-no-database",
            severity=Severity.CRITICAL,
            message="Frontend must not directly import database layer.",
            source_id="frontend",
            target_id="db",
            evidences=[violation_evidence],
        )
    )

    snapshot = graph.to_snapshot()
    raw_json = snapshot.model_dump_json()
    restored = ArchitectureSnapshot.model_validate_json(raw_json)

    assert restored.project_name == "orthyn-demo"
    assert restored.summary.node_count == 2
    assert restored.summary.edge_count == 1
    assert restored.summary.violation_count == 1
    assert restored.violations[0].severity == Severity.CRITICAL
