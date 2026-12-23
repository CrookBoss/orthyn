"""Unit tests for Orthyn's architectural rule evaluation engine (T6)."""

from app.core.graph import UnifiedGraph
from app.core.models import (
    Edge,
    Evidence,
    EvidenceSource,
    Node,
    NodeType,
    RelationType,
    Severity,
)
from app.rules import (
    ArchitectureConfig,
    CycleRule,
    DependencyRule,
    LayerRule,
    RuleAction,
    evaluate_architecture_rules,
    evaluate_cycle_rules,
    evaluate_dependency_rules,
)


def _add_module(
    graph: UnifiedGraph,
    node_id: str,
    *,
    layer: str | None = None,
    file_path: str | None = None,
) -> None:
    graph.add_node(
        Node(
            id=node_id,
            name=node_id,
            node_type=NodeType.MODULE,
            layer=layer,
            file_path=file_path or f"{node_id.replace('.', '/')}.py",
        )
    )


def _add_import(
    graph: UnifiedGraph,
    source_id: str,
    target_id: str,
    *,
    line_number: int = 1,
) -> None:
    graph.add_edge(
        Edge(
            source_id=source_id,
            target_id=target_id,
            relation_type=RelationType.IMPORTS,
            evidences=[
                Evidence(
                    source_type=EvidenceSource.CODE,
                    observed_value=f"import {target_id}",
                    file_path=f"{source_id.replace('.', '/')}.py",
                    line_number=line_number,
                )
            ],
        )
    )


class TestEvaluateDependencyRules:
    """Tests for allow/deny inter-layer rule evaluation."""

    def test_explicit_deny_produces_code_and_rule_evidences(self) -> None:
        graph = UnifiedGraph("demo")
        _add_module(graph, "frontend.checkout", layer="frontend")
        _add_module(graph, "models.user", layer="models")
        _add_import(graph, "frontend.checkout", "models.user", line_number=12)

        config = ArchitectureConfig(
            project="demo",
            layers=[
                LayerRule(name="frontend", paths=["frontend/**"]),
                LayerRule(name="models", paths=["models/**"]),
            ],
            rules=[
                DependencyRule(
                    id="frontend-no-models",
                    from_layer="frontend",
                    to_layer="models",
                    action=RuleAction.DENY,
                    severity=Severity.CRITICAL,
                    description="Frontend must not access models directly.",
                )
            ],
        )

        result = evaluate_dependency_rules(graph, config)

        assert result.edges_evaluated == 1
        assert result.edges_skipped == 0
        assert len(result.violations) == 1

        violation = result.violations[0]
        assert violation.rule_id == "frontend-no-models"
        assert violation.severity == Severity.CRITICAL
        assert violation.source_id == "frontend.checkout"
        assert violation.target_id == "models.user"

        sources = {ev.source_type for ev in violation.evidences}
        assert sources == {EvidenceSource.CODE, EvidenceSource.RULE}
        assert graph.to_snapshot().summary.violation_count == 1

    def test_strict_allow_flags_unlisted_cross_layer_dependency(self) -> None:
        graph = UnifiedGraph("demo")
        _add_module(graph, "frontend.page", layer="frontend")
        _add_module(graph, "api.routes", layer="api")
        _add_module(graph, "services.orders", layer="services")
        _add_import(graph, "frontend.page", "api.routes", line_number=3)
        _add_import(graph, "frontend.page", "services.orders", line_number=4)

        config = ArchitectureConfig(
            project="demo",
            layers=[
                LayerRule(name="frontend", paths=["frontend/**"]),
                LayerRule(name="api", paths=["api/**"]),
                LayerRule(name="services", paths=["services/**"]),
            ],
            rules=[
                DependencyRule(
                    id="frontend-to-api",
                    from_layer="frontend",
                    to_layer="api",
                    action=RuleAction.ALLOW,
                    severity=Severity.HIGH,
                )
            ],
        )

        strict_result = evaluate_dependency_rules(
            graph, config, strict_allow=True, record_on_graph=False
        )
        assert strict_result.edges_evaluated == 2
        assert len(strict_result.violations) == 1
        assert strict_result.violations[0].rule_id == "allowlist:frontend"
        assert strict_result.violations[0].severity == Severity.HIGH
        assert strict_result.violations[0].target_id == "services.orders"

        relaxed_result = evaluate_dependency_rules(
            graph, config, strict_allow=False, record_on_graph=False
        )
        assert relaxed_result.violations == []

    def test_explicit_deny_takes_precedence_over_strict_allow(self) -> None:
        graph = UnifiedGraph("demo")
        _add_module(graph, "frontend.page", layer="frontend")
        _add_module(graph, "models.db", layer="models")
        _add_import(graph, "frontend.page", "models.db")

        config = ArchitectureConfig(
            project="demo",
            layers=[
                LayerRule(name="frontend", paths=["frontend/**"]),
                LayerRule(name="api", paths=["api/**"]),
                LayerRule(name="models", paths=["models/**"]),
            ],
            rules=[
                DependencyRule(
                    id="frontend-to-api",
                    from_layer="frontend",
                    to_layer="api",
                    action=RuleAction.ALLOW,
                    severity=Severity.MEDIUM,
                ),
                DependencyRule(
                    id="frontend-no-models",
                    from_layer="frontend",
                    to_layer="models",
                    action=RuleAction.DENY,
                    severity=Severity.CRITICAL,
                ),
            ],
        )

        result = evaluate_dependency_rules(graph, config, strict_allow=True)
        assert len(result.violations) == 1
        assert result.violations[0].rule_id == "frontend-no-models"
        assert result.violations[0].severity == Severity.CRITICAL

    def test_same_layer_edges_allowed_unless_explicitly_denied(self) -> None:
        graph = UnifiedGraph("demo")
        _add_module(graph, "services.a", layer="services")
        _add_module(graph, "services.b", layer="services")
        _add_import(graph, "services.a", "services.b")

        allow_only_config = ArchitectureConfig(
            project="demo",
            layers=[
                LayerRule(name="services", paths=["services/**"]),
                LayerRule(name="repositories", paths=["repositories/**"]),
            ],
            rules=[
                DependencyRule(
                    id="services-to-repos",
                    from_layer="services",
                    to_layer="repositories",
                    action=RuleAction.ALLOW,
                )
            ],
        )
        assert (
            evaluate_dependency_rules(graph, allow_only_config, record_on_graph=False).violations
            == []
        )

        same_layer_deny_config = ArchitectureConfig(
            project="demo",
            layers=[LayerRule(name="services", paths=["services/**"])],
            rules=[
                DependencyRule(
                    id="no-peer-services",
                    from_layer="services",
                    to_layer="services",
                    action=RuleAction.DENY,
                    severity=Severity.MEDIUM,
                )
            ],
        )
        res = evaluate_dependency_rules(graph, same_layer_deny_config, record_on_graph=False)
        assert len(res.violations) == 1
        assert res.violations[0].rule_id == "no-peer-services"

    def test_skips_external_and_unassigned_nodes(self) -> None:
        graph = UnifiedGraph("demo")
        _add_module(graph, "api.routes", layer="api")
        _add_module(graph, "utils.helper", layer=None)
        graph.add_node(
            Node(
                id="external:pydantic",
                name="pydantic",
                node_type=NodeType.EXTERNAL,
            )
        )
        _add_import(graph, "api.routes", "utils.helper")
        _add_import(graph, "api.routes", "external:pydantic")

        config = ArchitectureConfig(
            project="demo",
            layers=[LayerRule(name="api", paths=["api/**"])],
        )

        result = evaluate_dependency_rules(graph, config)
        assert result.edges_evaluated == 0
        assert result.edges_skipped == 2
        assert result.violations == []


class TestEvaluateCycleAndCombinedRules:
    """Tests for circular dependency reporting and combined rule ordering."""

    def test_cycle_detection_collects_evidences_and_respects_enabled_flag(self) -> None:
        graph = UnifiedGraph("demo")
        _add_module(graph, "services.order", layer="services")
        _add_module(graph, "services.payment", layer="services")
        _add_import(graph, "services.order", "services.payment", line_number=5)
        _add_import(graph, "services.payment", "services.order", line_number=9)

        disabled_cfg = ArchitectureConfig(
            project="demo",
            layers=[LayerRule(name="services", paths=["services/**"])],
            cycles=CycleRule(enabled=False),
        )
        assert evaluate_cycle_rules(graph, disabled_cfg, record_on_graph=False) == []

        enabled_cfg = ArchitectureConfig(
            project="demo",
            layers=[LayerRule(name="services", paths=["services/**"])],
            cycles=CycleRule(
                id="no-cycles",
                enabled=True,
                severity=Severity.HIGH,
            ),
        )
        violations = evaluate_cycle_rules(graph, enabled_cfg, record_on_graph=False)
        assert len(violations) == 1

        violation = violations[0]
        assert violation.rule_id == "no-cycles"
        assert violation.severity == Severity.HIGH
        assert {violation.source_id, violation.target_id} == {
            "services.order",
            "services.payment",
        }
        code_evidences = [ev for ev in violation.evidences if ev.source_type == EvidenceSource.CODE]
        rule_evidences = [ev for ev in violation.evidences if ev.source_type == EvidenceSource.RULE]
        assert len(code_evidences) == 2
        assert len(rule_evidences) == 1

    def test_evaluate_architecture_rules_sorts_by_severity_and_records_once(
        self,
    ) -> None:
        graph = UnifiedGraph("demo")
        _add_module(graph, "frontend.ui", layer="frontend")
        _add_module(graph, "models.db", layer="models")
        _add_module(graph, "services.a", layer="services")
        _add_module(graph, "services.b", layer="services")

        _add_import(graph, "frontend.ui", "models.db", line_number=2)
        _add_import(graph, "services.a", "services.b", line_number=4)
        _add_import(graph, "services.b", "services.a", line_number=6)

        config = ArchitectureConfig(
            project="demo",
            layers=[
                LayerRule(name="frontend", paths=["frontend/**"]),
                LayerRule(name="services", paths=["services/**"]),
                LayerRule(name="models", paths=["models/**"]),
            ],
            rules=[
                DependencyRule(
                    id="frontend-no-models",
                    from_layer="frontend",
                    to_layer="models",
                    action=RuleAction.DENY,
                    severity=Severity.CRITICAL,
                )
            ],
            cycles=CycleRule(id="no-cycles", enabled=True, severity=Severity.HIGH),
        )

        result = evaluate_architecture_rules(graph, config)

        assert result.cycles_detected == 1
        assert [v.rule_id for v in result.violations] == [
            "frontend-no-models",
            "no-cycles",
        ]
        snapshot = graph.to_snapshot()
        assert snapshot.summary.violation_count == 2
        assert [v.rule_id for v in snapshot.violations] == [
            "frontend-no-models",
            "no-cycles",
        ]
