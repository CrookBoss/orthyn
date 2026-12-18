"""Unit tests for Orthyn's architecture.yaml schemas and safe YAML loader.

Covers valid file and string parsing, field alias handling, cross-field layer
reference checks, duplicate ID detection, strict extra-field rejection,
malformed/empty YAML error handling, and missing-file failures.
"""

from pathlib import Path

import pytest

from app.core.models import Severity
from app.rules import (
    ArchitectureConfigError,
    RuleAction,
    load_architecture_config,
    load_architecture_config_from_str,
)


def _write_yaml(base_dir: Path, filename: str, content: str) -> Path:
    """Write UTF-8 YAML content into a temporary test file.

    Args:
        base_dir (Path): Temporary directory provided by pytest.
        filename (str): File name to create under ``base_dir``.
        content (str): Raw YAML text to write.

    Returns:
        Path: Full path to the created YAML file.
    """
    target = base_dir / filename
    target.write_text(content, encoding="utf-8")
    return target


def test_load_valid_architecture_config_from_file(tmp_path: Path) -> None:
    """Verify a complete architecture.yaml file loads into typed models."""
    yaml_file = _write_yaml(
        tmp_path,
        "architecture.yaml",
        """
version: "1"
project: sample-ecommerce
layers:
  - name: frontend
    paths:
      - "frontend/**"
    description: UI layer
  - name: models
    paths:
      - "models/**"
rules:
  - id: frontend-no-models
    from: frontend
    to: models
    action: deny
    severity: critical
    description: Frontend must not import database models directly.
cycles:
  id: no-circular-dependencies
  type: cycle_detection
  enabled: true
  severity: high
""",
    )

    cfg = load_architecture_config(yaml_file)
    assert cfg.version == "1"
    assert cfg.project == "sample-ecommerce"
    assert [layer.name for layer in cfg.layers] == ["frontend", "models"]
    assert len(cfg.rules) == 1

    rule = cfg.rules[0]
    assert rule.id == "frontend-no-models"
    assert rule.from_layer == "frontend"
    assert rule.to_layer == "models"
    assert rule.action == RuleAction.DENY
    assert rule.severity == Severity.CRITICAL

    cycles = cfg.cycles
    assert cycles is not None
    assert cycles.enabled is True
    assert cycles.severity == Severity.HIGH


def test_load_supports_pythonic_layer_aliases_and_defaults() -> None:
    """Verify from_layer/to_layer keys, allow action, and default optional fields."""
    raw = """
layers:
  - name: api
    paths: ["api/**"]
  - name: services
    paths: ["services/**"]
rules:
  - id: api-allows-services
    from_layer: api
    to_layer: services
    action: allow
"""
    cfg = load_architecture_config_from_str(raw)
    assert cfg.version == "1"
    assert cfg.project is None
    assert cfg.cycles is None
    assert cfg.rules[0].from_layer == "api"
    assert cfg.rules[0].to_layer == "services"
    assert cfg.rules[0].action == RuleAction.ALLOW
    assert cfg.rules[0].severity == Severity.HIGH


def test_rejects_undefined_layer_references() -> None:
    """Verify rules referencing unknown from/to layers fail validation."""
    missing_from = """
layers:
  - name: models
    paths: ["models/**"]
rules:
  - id: bad-from
    from: ghost_layer
    to: models
"""
    with pytest.raises(ArchitectureConfigError, match="ghost_layer"):
        load_architecture_config_from_str(missing_from)

    missing_to = """
layers:
  - name: frontend
    paths: ["frontend/**"]
rules:
  - id: bad-to
    from: frontend
    to: unknown_db
"""
    with pytest.raises(ArchitectureConfigError, match="unknown_db"):
        load_architecture_config_from_str(missing_to)


def test_rejects_duplicate_layer_names_and_rule_ids() -> None:
    """Verify duplicate layer names, rule IDs, and cycle ID collisions fail."""
    dup_layers = """
layers:
  - name: api
    paths: ["api/**"]
  - name: api
    paths: ["v2/api/**"]
"""
    with pytest.raises(ArchitectureConfigError, match="Duplicate layer name"):
        load_architecture_config_from_str(dup_layers)

    dup_rules = """
layers:
  - name: api
    paths: ["api/**"]
  - name: models
    paths: ["models/**"]
rules:
  - id: same-id
    from: api
    to: models
  - id: same-id
    from: models
    to: api
"""
    with pytest.raises(ArchitectureConfigError, match="Duplicate rule id"):
        load_architecture_config_from_str(dup_rules)

    cycle_collision = """
layers:
  - name: api
    paths: ["api/**"]
  - name: models
    paths: ["models/**"]
rules:
  - id: shared-id
    from: api
    to: models
cycles:
  id: shared-id
  enabled: true
"""
    with pytest.raises(
        ArchitectureConfigError, match="duplicates a dependency rule id"
    ):
        load_architecture_config_from_str(cycle_collision)


def test_rejects_invalid_severity_and_unknown_fields() -> None:
    """Verify unsupported severity values and extra typo keys are rejected."""
    bad_severity = """
layers:
  - name: api
    paths: ["api/**"]
  - name: models
    paths: ["models/**"]
rules:
  - id: bad-sev
    from: api
    to: models
    severity: urgent
"""
    with pytest.raises(ArchitectureConfigError, match="severity"):
        load_architecture_config_from_str(bad_severity)

    unknown_key = """
version: "1"
unexpected_section: true
"""
    with pytest.raises(ArchitectureConfigError, match="unexpected_section"):
        load_architecture_config_from_str(unknown_key)


def test_rejects_blank_layer_name_or_empty_path_pattern() -> None:
    """Verify whitespace-only layer names and glob patterns fail validation."""
    blank_layer = """
layers:
  - name: "   "
    paths: ["src/**"]
"""
    with pytest.raises(ArchitectureConfigError, match="blank"):
        load_architecture_config_from_str(blank_layer)

    blank_pattern = """
layers:
  - name: core
    paths: ["  "]
"""
    with pytest.raises(ArchitectureConfigError, match="empty path pattern"):
        load_architecture_config_from_str(blank_pattern)


def test_rejects_malformed_empty_and_non_mapping_yaml() -> None:
    """Verify syntax errors, empty documents, and YAML lists raise config errors."""
    with pytest.raises(ArchitectureConfigError, match="Failed to parse YAML"):
        load_architecture_config_from_str("layers:\n  - name: [unclosed\n")

    with pytest.raises(ArchitectureConfigError, match="empty"):
        load_architecture_config_from_str("   \n# comment only\n")

    with pytest.raises(ArchitectureConfigError, match="top-level YAML mapping"):
        load_architecture_config_from_str("- frontend\n- backend\n")


def test_load_missing_file_raises_file_not_found(tmp_path: Path) -> None:
    """Verify reading a non-existent YAML file raises FileNotFoundError."""
    missing = tmp_path / "does_not_exist.yaml"
    with pytest.raises(FileNotFoundError):
        load_architecture_config(missing)
