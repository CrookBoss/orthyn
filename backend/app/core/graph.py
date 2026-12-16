"""In-memory Unified Architecture Graph backed by NetworkX.

This module manages architectural nodes, directed multi-evidence edges, and
violations in a single graph structure. It supports evidence merging across
different sources (static code, configs, runtime traces), downstream/upstream
impact analysis, circular dependency detection, and deterministic JSON exports.
"""

import networkx as nx

from app.core.models import (
    ArchitectureSnapshot,
    Edge,
    GraphSummary,
    Node,
    RelationType,
    Violation,
)


class UnifiedGraph:
    """In-memory architecture graph merging code, config, rule, and runtime evidence.

    Uses a NetworkX MultiDiGraph internally so two nodes can hold distinct
    relationship types (e.g., IMPORTS and CALLS) simultaneously, while repeated
    observations of the same relationship merge into a single Edge object."""

    def __init__(self, project_name: str) -> None:
        """Initialize an empty unified architecture graph for a project.

        Args:
            project_name (str): Non-empty name identifying the scanned project.

        Raises:
            ValueError: If project_name is empty or whitespace-only.
        """
        if not project_name.strip():
            raise ValueError("project_name must not be empty")
        self.project_name = project_name
        # MultiDiGraph keys edges by RelationType while allowing parallel relation kinds
        self._graph: nx.MultiDiGraph = nx.MultiDiGraph()
        self._violations: list[Violation] = []

    def add_node(self, node: Node) -> Node:
        """Add a node or enrich an existing node with non-null fields and metadata.

        If a node with the same ID already exists (e.g., discovered first in code
        and later enriched by a config analyzer), non-null attributes and metadata
        keys are merged without losing existing data.

        Args:
            node (Node): Architectural entity to insert or merge.

        Returns:
            Node: The stored Node instance inside the graph.
        """
        if self._graph.has_node(node.id):
            existing: Node = self._graph.nodes[node.id]["data"]
            merged = existing.model_copy(
                update={
                    "layer": node.layer or existing.layer,
                    "file_path": node.file_path or existing.file_path,
                    "metadata": {**existing.metadata, **node.metadata},
                }
            )
            self._graph.nodes[node.id]["data"] = merged
            return merged

        # Store a deep copy so external mutations cannot corrupt internal graph state
        stored = node.model_copy(deep=True)
        self._graph.add_node(stored.id, data=stored)
        return stored

    def get_node(self, node_id: str) -> Node | None:
        """Retrieve a node by its unique identifier.

        Args:
            node_id (str): Unique identifier of the node to look up.

        Returns:
            Node | None: Matching Node if present, otherwise None.
        """
        if not self._graph.has_node(node_id):
            return None
        return self._graph.nodes[node_id]["data"]

    def add_edge(self, edge: Edge) -> Edge:
        """Add a directed edge or merge evidences into an existing matching edge.

        Both endpoints must already exist in the graph to prevent NetworkX from
        silently creating empty placeholder nodes without Node metadata.

        Args:
            edge (Edge): Directed relationship carrying zero or more evidences.

        Returns:
            Edge: The stored or updated Edge instance in the graph.

        Raises:
            ValueError: If either source_id or target_id does not exist in the graph.
        """
        if not self._graph.has_node(edge.source_id):
            raise ValueError(f"Source node '{edge.source_id}' does not exist in graph.")
        if not self._graph.has_node(edge.target_id):
            raise ValueError(f"Target node '{edge.target_id}' does not exist in graph.")

        # Use relation_type as the multigraph key to merge same-type observations
        edge_key = str(edge.relation_type)
        if self._graph.has_edge(edge.source_id, edge.target_id, key=edge_key):
            existing: Edge = self._graph.edges[
                edge.source_id, edge.target_id, edge_key
            ]["data"]
            for evidence in edge.evidences:
                existing.add_evidence(evidence)
            return existing

        # Construct a clean copy and deduplicate any repeated incoming evidences
        stored = Edge(
            source_id=edge.source_id,
            target_id=edge.target_id,
            relation_type=edge.relation_type,
        )
        for evidence in edge.evidences:
            stored.add_evidence(evidence)

        self._graph.add_edge(
            stored.source_id, stored.target_id, key=edge_key, data=stored
        )
        return stored

    def get_edge(
        self,
        source_id: str,
        target_id: str,
        relation_type: RelationType,
    ) -> Edge | None:
        """Retrieve a specific edge by endpoints and relation type.

        Args:
            source_id (str): Identifier of the origin node.
            target_id (str): Identifier of the destination node.
            relation_type (RelationType): Semantic relationship key to match.

        Returns:
            Edge | None: Matching Edge if present, otherwise None.
        """
        edge_key = str(relation_type)
        if not self._graph.has_edge(source_id, target_id, key=edge_key):
            return None
        return self._graph.edges[source_id, target_id, edge_key]["data"]

    def add_violation(self, violation: Violation) -> None:
        """Record an architectural rule or drift violation in the graph.

        Args:
            violation (Violation): Violation finding with supporting evidences.
        """
        self._violations.append(violation.model_copy(deep=True))

    def get_direct_dependencies(self, node_id: str) -> list[str]:
        """Return sorted IDs of nodes that the given node directly depends on.

        Args:
            node_id (str): Identifier of the node whose outgoing links are queried.

        Returns:
            list[str]: Alphabetically sorted unique target node IDs.

        Raises:
            ValueError: If node_id does not exist in the graph.
        """
        self._require_node(node_id)
        return sorted(set(self._graph.successors(node_id)))

    def get_impact_scope(self, node_id: str) -> list[str]:
        """Compute the upstream blast radius if the given node changes.

        Because edges point from dependent to dependency (A -> B means A depends
        on B), graph ancestors of B represent every direct and transitive caller
        affected when B is modified.

        Args:
            node_id (str): Identifier of the node being modified.

        Returns:
            list[str]: Alphabetically sorted IDs of all affected upstream nodes.

        Raises:
            ValueError: If node_id does not exist in the graph.
        """
        self._require_node(node_id)
        return sorted(nx.ancestors(self._graph, node_id))

    def detect_cycles(self) -> list[list[str]]:
        """Detect unique circular dependency chains across the graph.

        Returns:
            list[list[str]]: Cycles ordered by length and then lexicographically,
                where each inner list contains the node IDs forming one cycle.
        """
        # Collapse parallel relation edges into a simple DiGraph to avoid duplicate cycles
        simple_digraph = nx.DiGraph(self._graph)
        raw_cycles = nx.simple_cycles(simple_digraph)
        return sorted(raw_cycles, key=lambda cycle: (len(cycle), cycle))

    def to_snapshot(self) -> ArchitectureSnapshot:
        """Export the full graph state as a serializable ArchitectureSnapshot.

        Nodes and edges are sorted deterministically so snapshots can be compared
        cleanly across commits, tests, and architecture diffs.

        Returns:
            ArchitectureSnapshot: Complete point-in-time representation of the graph.
        """
        nodes = sorted(
            (data["data"] for _, data in self._graph.nodes(data=True)),
            key=lambda n: n.id,
        )
        edges = sorted(
            (data["data"] for _, _, data in self._graph.edges(data=True)),
            key=lambda e: (e.source_id, e.target_id, str(e.relation_type)),
        )
        cycles = self.detect_cycles()
        summary = GraphSummary(
            node_count=len(nodes),
            edge_count=len(edges),
            violation_count=len(self._violations),
            cycle_count=len(cycles),
        )
        return ArchitectureSnapshot(
            project_name=self.project_name,
            nodes=nodes,
            edges=edges,
            violations=list(self._violations),
            cycles=cycles,
            summary=summary,
        )

    def _require_node(self, node_id: str) -> None:
        """Validate that a node exists before running graph traversal queries.

        Args:
            node_id (str): Identifier of the required node.

        Raises:
            ValueError: If the node is not present in the graph.
        """
        if not self._graph.has_node(node_id):
            raise ValueError(f"Node '{node_id}' does not exist in graph")
