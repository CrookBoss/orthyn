"""Pydantic v2 schema definitions for Orthyn's architecture.yaml rule files.

This module defines the Intent layer contract: architectural layers mapped via
glob patterns, allowed or denied inter-layer dependency rules, and circular
dependency checks. Cross-field validators fail fast when a rule references an
undefined layer or duplicates an identifier.
"""

from enum import StrEnum
from typing import Literal, Self

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, model_validator

from app.core.models import Severity


class RuleAction(StrEnum):
    """Enforcement behavior for a layer-to-layer dependency rule."""

    DENY = "deny"
    ALLOW = "allow"


class LayerRule(BaseModel):
    """Named architectural layer matched against repository file glob patterns.

    Attributes:
        name (str): Unique layer identifier (e.g., ``frontend``, ``api``).
        paths (list[str]): One or more POSIX glob patterns assigned to this layer.
        description (str | None): Optional human-readable purpose of the layer.
    """

    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=1)
    paths: list[str] = Field(..., min_length=1)
    description: str | None = None

    @model_validator(mode="after")
    def validate_non_blank_fields(self) -> Self:
        """Ensure layer names and glob patterns are not whitespace-only.

        Returns:
            Self: Validated ``LayerRule`` instance with trimmed values.

        Raises:
            ValueError: If ``name`` or any entry in ``paths`` is blank.
        """
        self.name = self.name.strip()
        if not self.name:
            raise ValueError("Layer name must not be blank.")

        cleaned_paths: list[str] = []
        for pattern in self.paths:
            stripped = pattern.strip()
            if not stripped:
                raise ValueError(f"Layer '{self.name}' contains an empty path pattern.")
            cleaned_paths.append(stripped)
        self.paths = cleaned_paths
        return self


class DependencyRule(BaseModel):
    """Directed architectural constraint between two declared layers.

    YAML files may use ``from``/``to`` (human-friendly) or ``from_layer``/``to_layer``
    (Python-friendly) interchangeably via ``AliasChoices``.

    Attributes:
        id (str): Unique rule identifier reported in violations and evidences.
        from_layer (str): Name of the originating architectural layer.
        to_layer (str): Name of the target architectural layer.
        action (RuleAction): Whether matching edges are denied or explicitly allowed.
        severity (Severity): Impact level when this rule is violated.
        description (str | None): Optional explanation shown in violation reports.
    """

    model_config = ConfigDict(extra="forbid")

    id: str = Field(..., min_length=1)
    from_layer: str = Field(
        ...,
        validation_alias=AliasChoices("from", "from_layer"),
        min_length=1,
    )
    to_layer: str = Field(
        ...,
        validation_alias=AliasChoices("to", "to_layer"),
        min_length=1,
    )
    action: RuleAction = RuleAction.DENY
    severity: Severity = Severity.HIGH
    description: str | None = None


class CycleRule(BaseModel):
    """Configuration governing circular dependency detection across the graph.

    Attributes:
        id (str): Unique rule identifier recorded on cycle violations.
        type (Literal["cycle_detection"]): Explicit detector discriminator.
        enabled (bool): Toggle to enable or disable cycle checks without deleting config.
        severity (Severity): Impact level assigned to detected dependency cycles.
        description (str | None): Optional human-readable note for reports.
    """

    model_config = ConfigDict(extra="forbid")

    id: str = Field(default="no-circular-dependencies", min_length=1)
    type: Literal["cycle_detection"] = "cycle_detection"
    enabled: bool = True
    severity: Severity = Severity.HIGH
    description: str | None = None


class ArchitectureConfig(BaseModel):
    """Top-level validated representation of an ``architecture.yaml`` file.

    Attributes:
        version (str): Schema version identifier for forward compatibility.
        project (str | None): Optional project display name overriding directory name.
        layers (list[LayerRule]): Architectural layers and their path globs.
        rules (list[DependencyRule]): Inter-layer dependency constraints.
        cycles (CycleRule | None): Optional circular dependency rule configuration.
    """

    model_config = ConfigDict(extra="forbid")

    version: str = Field(default="1", min_length=1)
    project: str | None = None
    layers: list[LayerRule] = Field(default_factory=list)
    rules: list[DependencyRule] = Field(default_factory=list)
    cycles: CycleRule | None = None

    @model_validator(mode="after")
    def validate_references(self) -> Self:
        """Verify unique identifiers and ensure all rule layers are declared.

        Catches configuration typos early (before scanning a codebase) by
        rejecting duplicate layer/rule IDs and references to unknown layers.

        Returns:
            Self: Validated ``ArchitectureConfig`` instance.

        Raises:
            ValueError: If layer names or rule IDs repeat, or if a dependency
                rule references a layer not present in ``layers``.
        """
        defined_layers: set[str] = set()
        for layer in self.layers:
            if layer.name in defined_layers:
                raise ValueError(
                    f"Duplicate layer name '{layer.name}' in architecture config."
                )
            defined_layers.add(layer.name)

        seen_rule_ids: set[str] = set()
        for rule in self.rules:
            if rule.id in seen_rule_ids:
                raise ValueError(
                    f"Duplicate rule id '{rule.id}' in architecture config."
                )
            seen_rule_ids.add(rule.id)

            # Fail fast when a rule points to a layer missing from the layers list
            if rule.from_layer not in defined_layers:
                raise ValueError(
                    f"Rule '{rule.id}' references undefined from_layer '{rule.from_layer}'."
                )
            if rule.to_layer not in defined_layers:
                raise ValueError(
                    f"Rule '{rule.id}' references undefined to_layer '{rule.to_layer}'."
                )

        if self.cycles is not None and self.cycles.id in seen_rule_ids:
            raise ValueError(
                f"Cycle rule id '{self.cycles.id}' duplicates a dependency rule id."
            )

        return self
