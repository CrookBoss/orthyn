"""Safe YAML loader and validation wrapper for Orthyn architecture rule files.

This module reads ``architecture.yaml`` files from disk (or raw YAML strings),
parses them using ``yaml.safe_load`` to prevent arbitrary object execution, and
validates the resulting structure against ``ArchitectureConfig``. All syntax
and schema issues are normalized into ``ArchitectureConfigError`` with concise,
user-actionable messages for the CLI and REST API layers.
"""

from pathlib import Path

import yaml
from pydantic import ValidationError

from app.rules.schema import ArchitectureConfig


class ArchitectureConfigError(ValueError):
    """Raised when an architecture.yaml file cannot be parsed or fails validation."""


def _format_validation_error(exc: ValidationError, source_name: str) -> str:
    """Convert a Pydantic ValidationError into a concise, readable summary.

    Args:
        exc (ValidationError): Validation failure raised by Pydantic v2.
        source_name (str): File path or label identifying the YAML source.

    Returns:
        str: Multi-line error message listing each failing field path and reason.
    """
    lines = [f"Invalid architecture config in '{source_name}':"]
    for error in exc.errors():
        loc_parts = [str(part) for part in error["loc"]]
        location = ".".join(loc_parts) if loc_parts else "<root>"
        lines.append(f"  - {location}: {error['msg']}")
    return "\n".join(lines)


def load_architecture_config_from_str(
    raw_yaml: str,
    source_name: str = "<string>",
) -> ArchitectureConfig:
    """Parse and validate raw YAML text into an ArchitectureConfig model.

    Separated from filesystem I/O so unit tests, future API endpoints, and the
    interactive UI editor can validate YAML content directly in memory.

    Args:
        raw_yaml (str): UTF-8 YAML content describing layers and rules.
        source_name (str): Human-readable source label used in error messages.

    Returns:
        ArchitectureConfig: Validated architecture configuration object.

    Raises:
        ArchitectureConfigError: If the YAML syntax is malformed, the document
            is empty or not a top-level mapping, or schema validation fails.
    """
    try:
        # Always use safe_load to avoid executing arbitrary YAML tags
        parsed = yaml.safe_load(raw_yaml)
    except yaml.YAMLError as exc:
        raise ArchitectureConfigError(
            f"Failed to parse YAML syntax in '{source_name}': {exc}"
        ) from exc

    if parsed is None:
        raise ArchitectureConfigError(f"Architecture config '{source_name}' is empty.")

    if not isinstance(parsed, dict):
        raise ArchitectureConfigError(
            f"Architecture config '{source_name}' must be a top-level YAML mapping."
        )

    try:
        return ArchitectureConfig.model_validate(parsed)
    except ValidationError as exc:
        raise ArchitectureConfigError(
            _format_validation_error(exc, source_name)
        ) from exc


def load_architecture_config(yaml_path: Path) -> ArchitectureConfig:
    """Read, parse, and validate an ``architecture.yaml`` file from disk.

    Args:
        yaml_path (Path): Path to the architecture rules YAML file.

    Returns:
        ArchitectureConfig: Validated architecture configuration object.

    Raises:
        FileNotFoundError: If ``yaml_path`` does not exist or is not a regular file.
        ArchitectureConfigError: If the file cannot be decoded as UTF-8, has
            invalid YAML syntax, or violates ``ArchitectureConfig`` rules.
    """
    resolved_path = yaml_path.resolve()
    if not resolved_path.is_file():
        raise FileNotFoundError(f"Architecture config file not found: '{yaml_path}'")
    
    try:
        raw_yaml = resolved_path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError) as exc:
        raise ArchitectureConfigError(
            f"Could not read architecture config '{yaml_path}': {exc}"
        ) from exc
        
    return load_architecture_config_from_str(raw_yaml,  source_name=str(yaml_path))