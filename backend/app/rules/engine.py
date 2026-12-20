"""Architectural rule evaluation engine for Orthyn.

Evaluates a layer-enriched ``UnifiedGraph`` against a validated
``ArchitectureConfig`` to detect inter-layer dependency violations and
circular dependencies, recording evidence-backed ``Violation`` entries.
"""

from pydantic import BaseModel, Field

from app.core.graph import UnifiedGraph
from app.core.models import (
    Edge,
    Evidence,
    EvidenceSource,
    NodeType,
    Severity,
    Violation,
)
from app.rules.schema import ArchitectureConfig, DependencyRule, RuleAction

_SEVERITY_RANK: dict[Severity, int] = {
    Severity.CRITICAL: 0,
    Severity.HIGH: 1,
    Severity.MEDIUM: 2,
    Severity.LOW: 3,
}


class RuleEvaluationResult(BaseModel):
    """Structured summary returned after evaluating architectural rules.

    Attributes:
        violations (list[Violation]): Deterministically sorted violations
            detected during evaluation.
        edges_evaluated (int): Number of internal, layer-assigned edges checked
            against dependency rules.
        edges_skipped (int): Number of edges skipped because an endpoint was
            external or unassigned to a layer.
    """

    violations: list[Violation] = Field(default_factory=list)
    edges_evaluated: int = 0
    edges_skipped: int = 0


def _sort_violations(violations: list[Violation]) -> list[Violation]:
    """Return violations in deterministic severity-first order."""
    return sorted(
        violations,
        key=lambda v: (
            _SEVERITY_RANK[v.severity],
            v.rule_id,
            v.source_id or "",
            v.target_id or "",
        ),
    )


def _collect_edge_evidences(
    edge: Edge,
    *,
    rule_id: str,
    rule_observation: str,
) -> list[Evidence]:
    """Combine code evidences from an edge with a rule-layer evidence entry."""
    evidences = [ev.model_copy(deep=True) for ev in edge.evidences]
    evidences.append(
        Evidence(
            source_type=EvidenceSource.RULE,
            observed_value=rule_observation,
            rule_id=rule_id,
            confidence=1.0,
        )
    )
    return evidences


def _highest_severity(rules: list[DependencyRule]) -> Severity:
    """Return the most severe level among a non-empty list of rules."""
    return min((rule.severity for rule in rules), key=lambda s: _SEVERITY_RANK[s])


def evaluate_dependency_rules(
    graph: UnifiedGraph,
    config: ArchitectureConfig,
    *,
    strict_allow: bool = True,
    record_on_graph: bool = True,
) -> RuleEvaluationResult:
    """Evaluate inter-layer allow/deny dependency rules against a UnifiedGraph.

    Rule precedence for each internal, layer-assigned edge ``(source -> target)``:
    1. Explicit ``deny`` rule matching ``(source.layer, target.layer)``.
    2. Same-layer edges (``source.layer == target.layer``) are allowed unless
       explicitly denied in step 1.
    3. When ``strict_allow=True`` and ``source.layer`` declares at least one
       ``allow`` rule, any target layer outside that allowlist raises an
       allowlist violation.

    Args:
        graph (UnifiedGraph): Layer-enriched architecture graph to evaluate.
        config (ArchitectureConfig): Validated architecture rules.
        strict_allow (bool): Treat declared ``allow`` rules for a source layer
            as an exclusive allowlist for cross-layer dependencies. Defaults
            to True.
        record_on_graph (bool): If True, record detected violations directly on
            ``graph`` via ``graph.add_violation()``. Defaults to True.

    Returns:
        RuleEvaluationResult: Detected violations and edge inspection counters.
    """
    deny_rules: dict[tuple[str, str], DependencyRule] = {}
    allow_rules_by_source: dict[str, list[DependencyRule]] = {}

    for rule in config.rules:
        if rule.action == RuleAction.DENY:
            deny_rules.setdefault((rule.from_layer, rule.to_layer), rule)
        elif rule.action == RuleAction.ALLOW:
            allow_rules_by_source.setdefault(rule.from_layer, []).append(rule)

    snapshot = graph.to_snapshot()
    nodes_by_id = {node.id: node for node in snapshot.nodes}

    violations: list[Violation] = []
    edges_evaluated = 0
    edges_skipped = 0

    for edge in snapshot.edges:
        source_node = nodes_by_id.get(edge.source_id)
        target_node = nodes_by_id.get(edge.target_id)
        if (
            source_node is None
            or target_node is None
            or source_node.node_type == NodeType.EXTERNAL
            or target_node.node_type == NodeType.EXTERNAL
            or source_node.layer is None
            or target_node.layer is None
        ):
            edges_skipped += 1
            continue

        edges_evaluated += 1
        source_layer = source_node.layer
        target_layer = target_node.layer

        # 1. Explicit deny rules always take precedence (including same-layer denies)
        deny_rule = deny_rules.get((source_layer, target_layer))
        if deny_rule is not None:
            reason = (
                deny_rule.description
                or f"Layer '{source_layer}' is not allowed to depend on '{target_layer}'."
            )
            message = (
                f"Forbidden dependency '{edge.source_id}' ({source_layer}) ->"
                f"'{edge.target_id}' ({target_layer}): {reason}"
            )
            violations.append(
                Violation(
                    rule_id=deny_rule.id,
                    severity=deny_rule.severity,
                    message=message,
                    source_id=edge.source_id,
                    target_id=edge.target_id,
                    evidences=_collect_edge_evidences(
                        edge,
                        rule_id=deny_rule.id,
                        rule_observation=(
                            f"Rule '{deny_rule.id}': deny {source_layer} -> {target_layer}"
                        ),
                    ),
                )
            )
            continue

        # 2. Intra-layer dependencies are permitted unless explicitly denied above
        if source_layer == target_layer:
            continue

        # 3. Exclusive allowlist check when the source layer declares allow rules
        source_allow_rules = allow_rules_by_source.get(source_layer)
        if strict_allow and source_allow_rules:
            allowed_targets = {rule.to_layer for rule in source_allow_rules}
            if target_layer not in allowed_targets:
                allowed_list = ", ".join(sorted(allowed_targets))
                rule_id = f"allowlist:{source_layer}"
                governing_ids = ", ".join(rule.id for rule in source_allow_rules)
                message = (
                    f"Disallow cross-layer dependency '{edge.source_id}' "
                    f"({source_layer}) -> '{edge.target_id}' ({target_layer})."
                    f"layer '{source_layer}' may only depend on: {allowed_list}."
                )
                violations.append(
                    Violation(
                        rule_id=rule_id,
                        severity=_highest_severity(source_allow_rules),
                        message=message,
                        source_id=edge.source_id,
                        target_id=edge.target_id,
                        evidences=_collect_edge_evidences(
                            edge,
                            rule_id=rule_id,
                            rule_observation=(
                                f"Allowlist for '{source_layer}' "
                                f"(rules: {governing_ids}): allowed -> [{allowed_list}]"
                            ),
                        ),
                    )
                )
    sorted_violations = _sort_violations(violations)
    if record_on_graph:
        for violation in sorted_violations:
            graph.add_violation(violation)

    return RuleEvaluationResult(
        violations=sorted_violations,
        edges_evaluated=edges_evaluated,
        edges_skipped=edges_skipped,
    )
