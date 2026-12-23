"""Unified architecture analysis pipeline for Orthyn.

Orchestrates secure file discovery, Python AST extraction, optional
``architecture.yaml`` loading, path-to-layer mapping, and architectural
rule evaluation behind a single entry point shared by the CLI and REST API.
"""

from dataclasses import dataclass, field
from pathlib import Path

from app.analyzers import PythonASTAnalyzer, discover_python_files
from app.core.graph import UnifiedGraph
from app.core.models import ArchitectureSnapshot
from app.rules import (
    ArchitectureConfig,
    LayerMappingResult,
    RuleEvaluationResult,
    assign_layers_to_graph,
    evaluate_architecture_rules,
    load_architecture_config,
)

DEFAULT_CONFIG_FILENAME = "architecture.yaml"


@dataclass
class AnalysisResult:
    """Complete output of an end-to-end Orthyn architecture scan.

    Attributes:
        graph (UnifiedGraph): Live in-memory architecture graph for follow-up
            queries such as upstream impact analysis.
        snapshot (ArchitectureSnapshot): Deterministic, JSON-serializable point-in-time
            snapshot ready for CLI export or API responses.
        project_path (Path): Resolved root directory of the scanned project.
        config_path (Path | None): Resolved path to the applied ``architecture.yaml``,
            or None if no rule file was found/provided.
        config (ArchitectureConfig | None): Validated architecture rules, if loaded.
        files_scanned (int): Total number of Python files discovered and analyzed.
        warnings (list[str]): Non-fatal parse warnings collected during AST analysis.
        layer_mapping (LayerMappingResult | None): Layer assignment summary when
            a rule config is present.
        rule_evaluation (RuleEvaluationResult | None): Rule and cycle evaluation
            summary when a rule config is present.
    """

    graph: UnifiedGraph
    snapshot: ArchitectureSnapshot
    project_path: Path
    config_path: Path | None = None
    config: ArchitectureConfig | None = None
    files_scanned: int = 0
    warnings: list[str] = field(default_factory=list)
    layer_mapping: LayerMappingResult | None = None
    rule_evaluation: RuleEvaluationResult | None = None


def _resolve_config_path(
    project_root: Path,
    config_path: str | Path | None,
) -> Path | None:
    """Resolve an explicit config path or auto-discover ``architecture.yaml``."""
    if config_path is not None:
        resolved = Path(config_path).resolve()
        if not resolved.exists():
            raise FileNotFoundError(f"Architecture config file not found: '{config_path}'")
        if not resolved.is_file():
            raise IsADirectoryError(f"Architecture config path is not a file: '{config_path}'")
        return resolved

    candidate = project_root / DEFAULT_CONFIG_FILENAME
    if candidate.is_file():
        return candidate.resolve()
    return None


def run_architecture_analysis(
    project_path: str | Path,
    *,
    config_path: str | Path | None = None,
    project_name: str | None = None,
    include_external: bool = True,
    include_stdlib: bool = False,
    strict_allow: bool = True,
) -> AnalysisResult:
    """Run the full static analysis and architectural rule evaluation pipeline.

    Pipeline stages:
    1. Validate ``project_path`` and discover Python files via ``discover_python_files``.
    2. Load ``config_path`` (or ``<project_path>/architecture.yaml`` if present).
    3. Build the ``UnifiedGraph`` using ``PythonASTAnalyzer``.
    4. Assign layers via ``assign_layers_to_graph`` when rules are configured.
    5. Evaluate dependency and cycle rules via ``evaluate_architecture_rules``.
    6. Export a deterministic ``ArchitectureSnapshot``.

    Args:
        project_path (str | Path): Root directory of the target Python project.
        config_path (str | Path | None): Optional explicit path to an
            ``architecture.yaml`` file. If omitted, looks for ``architecture.yaml``
            inside ``project_path``.
        project_name (str | None): Optional project display name overriding both
            ``architecture.yaml`` and the directory name.
        include_external (bool): Include third-party imports as ``EXTERNAL`` nodes.
            Defaults to True.
        include_stdlib (bool): Include Python standard-library imports as
            ``EXTERNAL`` nodes. Defaults to False.
        strict_allow (bool): Enforce declared ``allow`` rules as exclusive
            allowlists for cross-layer dependencies. Defaults to True.

    Returns:
        AnalysisResult: Enriched graph, serializable snapshot, and stage summaries.

    Raises:
        FileNotFoundError: If ``project_path`` or an explicit ``config_path``
            does not exist.
        NotADirectoryError: If ``project_path`` points to a file instead of a
            directory.
        IsADirectoryError: If an explicit ``config_path`` points to a directory.
        ArchitectureConfigError: If ``architecture.yaml`` is unreadable or fails
            schema validation.
    """
    resolved_root = Path(project_path).resolve()
    if not resolved_root.exists():
        raise FileNotFoundError(f"Project directory not found: '{project_path}'")
    if not resolved_root.is_dir():
        raise NotADirectoryError(f"Project path must be a directory: '{project_path}'")

    resolved_config_path = _resolve_config_path(resolved_root, config_path)
    config = (
        load_architecture_config(resolved_config_path) if resolved_config_path is not None else None
    )

    cleaned_name = project_name.strip() if project_name else ""
    effective_project_name = (
        cleaned_name
        or (config.project.strip() if config and config.project else "")
        or resolved_root.name
    )

    python_files = discover_python_files(resolved_root)
    analyzer = PythonASTAnalyzer(
        include_external=include_external,
        include_stdlib=include_stdlib,
    )
    ast_result = analyzer.analyze(
        root_path=resolved_root,
        project_name=effective_project_name,
        files=python_files,
    )

    layer_mapping: LayerMappingResult | None = None
    rule_evaluation: RuleEvaluationResult | None = None
    if config is not None:
        layer_mapping = assign_layers_to_graph(ast_result.graph, config)
        rule_evaluation = evaluate_architecture_rules(
            ast_result.graph,
            config,
            strict_allow=strict_allow,
        )

    snapshot = ast_result.graph.to_snapshot()
    return AnalysisResult(
        graph=ast_result.graph,
        snapshot=snapshot,
        project_path=resolved_root,
        config_path=resolved_config_path,
        config=config,
        files_scanned=ast_result.files_scanned,
        warnings=ast_result.warnings,
        layer_mapping=layer_mapping,
        rule_evaluation=rule_evaluation,
    )
