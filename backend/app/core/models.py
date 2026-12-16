"""Core Pydantic v2 data models for Orthyn's Unified Architecture Graph.

This module defines the shared data contract used across all analyzers, the rule
engine, the REST API, and the frontend visualization layer. Every architectural
claim is represented as a node, a directed edge, or a violation backed by
verifiable multi-source Evidence entries (Code, Config, Rule, Runtime, ADR).
"""

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class EvidenceSource(StrEnum):
    """Origin layer of an architectural observation or constraint."""

    CODE = "code"
    CONFIG = "config"
    RULE = "rule"
    RUNTIME = "runtime"
    ADR = "adr"


class NodeType(StrEnum):
    """Architectural entity category represented in the graph."""

    FILE = "file"
    MODULE = "module"
    SERVICE = "service"
    DATABASE = "database"
    LAYER = "layer"
    EXTERNAL = "external"


class RelationType(StrEnum):
    """Semantic relationship between two architectural nodes."""

    IMPORTS = "imports"
    CALLS = "calls"
    READS_WRITES = "reads_writes"
    DEPENDS_ON = "depends_on"


class Severity(StrEnum):
    """Impact level of a detected architectural violation."""

    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class Evidence(BaseModel):
    """Verifiable proof backing a dependency edge or violation.

    Attributes:
        source_type (EvidenceSource): Layer that produced this observation.
        observed_value (str): Raw snippet, import statement, or trace label.
        file_path (str | None): Repository-relative path where evidence was found.
        line_number (int | None): 1-based source line number, if applicable.
        rule_id (str | None): Associated rule identifier from architecture.yaml.
        confidence (float): Reliability score between 0.0 and 1.0.
        timestamp (datetime): UTC timestamp recording when evidence was captured.
    """

    source_type: EvidenceSource
    observed_value: str = Field(..., min_length=1)
    file_path: str | None = None
    line_number: int | None = Field(default=None, ge=1)  # Source files are 1-indexed
    rule_id: str | None = None
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    # Use a factory so each instance receives its own capture timestamp
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))

    def fingerprint(
        self,
    ) -> tuple[EvidenceSource, str, str | None, int | None, str | None]:
        """Build a stable identity tuple for deduplicating repeated observations.

        Excludes timestamp and confidence so re-scanning the same line or trace
        does not create duplicate evidence entries on an edge.

        Returns:
            tuple[EvidenceSource, str, str | None, int | None, str | None]:
                Composite key uniquely identifying the observation.
        """
        return (
            self.source_type,
            self.observed_value,
            self.file_path,
            self.line_number,
            self.rule_id,
        )


class Node(BaseModel):
    """Single architectural unit such as a module, service, or database.

    Attributes:
        id (str): Stable unique identifier within the project graph.
        name (str): Human-readable display label for UI and reports.
        node_type (NodeType): Structural classification of the entity.
        layer (str | None): Architectural layer name assigned via rules or discovery.
        file_path (str | None): Repository-relative file path, if code-backed.
        metadata (dict[str, Any]): Extensible key-value properties (owner, framework).
    """

    id: str = Field(..., min_length=1)
    name: str = Field(..., min_length=1)
    node_type: NodeType
    layer: str | None = None
    file_path: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class Edge(BaseModel):
    """Directed relationship between two nodes backed by one or more evidences.

    Attributes:
        source_id (str): Identifier of the origin node.
        target_id (str): Identifier of the destination node.
        relation_type (RelationType): Nature of the dependency between endpoints.
        evidences (list[Evidence]): Supporting proofs from one or more sources.
    """

    source_id: str = Field(..., min_length=1)
    target_id: str = Field(..., min_length=1)
    relation_type: RelationType
    evidences: list[Evidence] = Field(default_factory=list)

    @property
    def confidence(self) -> float:
        """Compute the overall confidence score for this edge.

        Returns:
            float: Highest confidence value among recorded evidences, or 0.0
                when no evidence has been attached yet.
        """
        if not self.evidences:
            return 0.0
        return max(ev.confidence for ev in self.evidences)

    @property
    def sources(self) -> list[EvidenceSource]:
        """Collect all distinct evidence sources supporting this edge.

        Returns:
            list[EvidenceSource]: Alphabetically sorted unique source layers.
        """
        return sorted({ev.source_type for ev in self.evidences})

    def add_evidence(self, evidence: Evidence) -> bool:
        """Attach a new evidence entry if an identical observation is not present.

        Args:
            evidence (Evidence): Observation to record on this edge.

        Returns:
            bool: True if the evidence was added; False if a matching fingerprint
                already existed.
        """
        existing_fingerprints = {ev.fingerprint() for ev in self.evidences}
        if evidence.fingerprint() in existing_fingerprints:
            return False
        self.evidences.append(evidence)
        return True


class Violation(BaseModel):
    """Detected contradiction between intent, declared config, and observed reality.

    Attributes:
        rule_id (str): Identifier of the violated rule or drift detector.
        severity (Severity): Urgency level of the architectural violation.
        message (str): Clear explanation describing why the finding was raised.
        source_id (str | None): Origin node involved in the violation, if any.
        target_id (str | None): Target node involved in the violation, if any.
        evidences (list[Evidence]): Concrete proofs justifying this violation.
    """

    rule_id: str = Field(..., min_length=1)
    severity: Severity
    message: str = Field(..., min_length=1)
    source_id: str | None = None
    target_id: str | None = None
    evidences: list[Evidence] = Field(default_factory=list)


class GraphSummary(BaseModel):
    """High-level aggregate counts for a single architecture snapshot."""

    node_count: int = 0
    edge_count: int = 0
    violation_count: int = 0
    cycle_count: int = 0


class ArchitectureSnapshot(BaseModel):
    """Serializable point-in-time view of the unified architecture graph.

    Used as the primary JSON payload exchanged between the backend engine,
    local storage snapshots, and the React Flow map interface.
    """

    project_name: str = Field(..., min_length=1)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    nodes: list[Node] = Field(default_factory=list)
    edges: list[Edge] = Field(default_factory=list)
    violations: list[Violation] = Field(default_factory=list)
    cycles: list[list[str]] = Field(default_factory=list)
    summary: GraphSummary
