"""Deterministic Python AST import extractor for Orthyn's static code analyzer.

This module parses Python source files using the standard-library ``ast`` module
to extract absolute and relative import statements with exact 1-based line
numbers. By relying on syntax trees rather than LLMs, Orthyn produces
reproducible, verifiable static code evidence for the Unified Architecture Graph.
"""

import ast
import sys
from dataclasses import dataclass, field
from pathlib import Path

from app.core import (
    Edge,
    Evidence,
    EvidenceSource,
    Node,
    NodeType,
    RelationType,
    UnifiedGraph,
)

# Default directories skipped when the caller does not pass an explicit file list
DEFAULT_IGNORED_DIRS: frozenset[str] = frozenset(
    {
        ".git",
        ".venv",
        "venv",
        "__pycache__",
        "node_modules",
        "dist",
        "build",
        ".pytest_cache",
        ".ruff_cache",
        ".mypy_cache",
    }
)


@dataclass(frozen=True)
class ParsedImport:
    """Single import observation extracted from a Python source file.

    Attributes:
        source_module (str): Dotted module path of the file containing the import.
        file_path (str): Repository-relative POSIX path to the source file.
        line_number (int): 1-based line number where the import statement appears.
        raw_statement (str): Reconstructed human-readable import statement.
        candidate_targets (tuple[str, ...]): Ordered dotted module names to probe
            against known internal project modules (most specific first).
        is_relative (bool): True when the import uses leading dots (e.g., ``from .``).
    """

    source_module: str
    file_path: str
    line_number: int
    raw_statement: str
    candidate_targets: tuple[str, ...]
    is_relative: bool = False


def path_to_module_name(file_path: Path, root_path: Path) -> tuple[str, bool]:
    """Convert a Python file path into its dotted module name.

    For package initializer files (``__init__.py``), the trailing segment is
    stripped so ``backend/models/__init__.py`` maps to ``backend.models``.

    Args:
        file_path (Path): Path to a ``.py`` file inside ``root_path``.
        root_path (Path): Repository or source root directory.

    Returns:
        tuple[str, bool]: A ``(module_name, is_package)`` pair where
            ``is_package`` is True when the file is an ``__init__.py`` file.

    Raises:
        ValueError: If ``file_path`` is not located under ``root_path``.
    """
    relative = file_path.resolve().relative_to(root_path.resolve())
    parts = list(relative.with_suffix("").parts)
    if parts and parts[-1] == "__init__":
        # Package init files represent the enclosing package itself
        return ".".join(parts[:-1]) or "__init__", True
    return ".".join(parts), False


def _resolve_relative_base(
    source_module: str,
    is_package: bool,
    level: int,
) -> list[str] | None:
    """Resolve the package prefix for a relative import statement.

    Args:
        source_module (str): Dotted module name of the importing file.
        is_package (bool): Whether the importing file is an ``__init__.py`` file.
        level (int): Number of leading dots in the relative import (must be >= 1).

    Returns:
        list[str] | None: Base package path segments, or None if the relative
            import climbs above the repository root.
    """
    parts = (
        source_module.split(".")
        if source_module and source_module != "__init__"
        else []
    )
    # Regular modules resolve relative imports against their enclosing package
    package_parts = parts if is_package else parts[:-1]
    ascend = level - 1
    if ascend > len(package_parts):
        # Out-of-root relative import cannot be resolved within this repository
        return None
    if ascend == 0:
        return package_parts
    return package_parts[:-ascend]


def _build_candidates(
    module: str | None,
    imported_name: str,
    base_parts: list[str] | None = None,
) -> tuple[str, ...]:
    """Generate ordered candidate module paths from most specific to least specific.

    In ``from a.b import c``, ``c`` might be a submodule (``a.b.c``) or a symbol
    defined inside ``a.b``. Returning both lets the graph builder match the most
    specific existing project module first.

    Args:
        module (str | None): Module portion of the import statement, if present.
        imported_name (str): Imported alias name (or ``"*"`` for wildcard imports).
        base_parts (list[str] | None): Resolved package prefix for relative imports.

    Returns:
        tuple[str, ...]: Ordered unique candidate dotted module names.
    """
    prefix_parts = list(base_parts) if base_parts is not None else []
    if module:
        prefix_parts.extend(module.split("."))

    candidates: list[str] = []
    if imported_name != "*":
        specific = ".".join([*prefix_parts, imported_name])
        if specific:
            candidates.append(specific)

    if prefix_parts:
        parent = ".".join(prefix_parts)
        if parent and parent not in candidates:
            candidates.append(parent)

    return tuple(candidates)


def extract_imports_from_file(
    file_path: Path,
    root_path: Path,
) -> tuple[list[ParsedImport], str | None]:
    """Parse a single Python file and extract all import statements via AST.

    Syntax or encoding errors are caught and returned as a warning message rather
    than crashing the entire repository scan.

    Args:
        file_path (Path): Path to the Python file to inspect.
        root_path (Path): Repository root used to compute relative paths and
            dotted module identifiers.

    Returns:
        tuple[list[ParsedImport], str | None]: Extracted import records and an
            optional error description if the file could not be parsed.
    """
    resolved_file = file_path.resolve()
    resolved_root = root_path.resolve()
    # Always store POSIX paths so downstream glob rules behave identically on Windows/Linux
    posix_path = resolved_file.relative_to(resolved_root).as_posix()
    source_module, is_package = path_to_module_name(resolved_file, resolved_root)

    try:
        source_code = resolved_file.read_text(encoding="utf-8")
        tree = ast.parse(source_code, filename=posix_path)
    except (SyntaxError, UnicodeDecodeError, OSError) as exc:
        return [], f"Failed to parse '{posix_path}: {exc}'"

    records: list[ParsedImport] = []
    # ast.walk also catches lazy imports hidden inside functions or conditional blocks
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                records.append(
                    ParsedImport(
                        source_module=source_module,
                        file_path=posix_path,
                        line_number=node.lineno,
                        raw_statement=f"import {alias.name}",
                        candidate_targets=(alias.name,),
                        is_relative=False,
                    )
                )
        elif isinstance(node, ast.ImportFrom):
            is_relative = node.level > 0
            base_parts: list[str] | None = None
            if is_relative:
                base_parts = _resolve_relative_base(
                    source_module, is_package, node.level
                )
                if base_parts is None:
                    continue

            dots = "." * node.level
            module_label = node.module or ""
            for alias in node.names:
                candidates = _build_candidates(
                    module=node.module,
                    imported_name=alias.name,
                    base_parts=base_parts,
                )
                if not candidates:
                    continue
                records.append(
                    ParsedImport(
                        source_module=source_module,
                        file_path=posix_path,
                        line_number=node.lineno,
                        raw_statement=f"from {dots}{module_label} import {alias.name}",
                        candidate_targets=candidates,
                        is_relative=is_relative,
                    )
                )
    # Sort deterministically by line number and statement for reproducible diffs
    records.sort(key=lambda item: (item.line_number, item.raw_statement))
    return records, None


@dataclass
class PythonAnalysisResult:
    """Output bundle returned after scanning a Python project with AST analysis.

    Attributes:
        graph (UnifiedGraph): Populated unified architecture graph.
        files_scanned (int): Total number of Python files processed.
        warnings (list[str]): Non-fatal parse warnings collected during the scan.
    """

    graph: UnifiedGraph
    files_scanned: int = 0
    warnings: list[str] = field(default_factory=list)


class PythonASTAnalyzer:
    """Static Python analyzer that populates a UnifiedGraph with code evidence.

    Scans Python source files using the standard-library AST parser, registers
    every internal module as a graph node, and connects dependencies via
    ``RelationType.IMPORTS`` edges backed by line-accurate ``Evidence`` records.
    """

    def __init__(
        self,
        include_external: bool = True,
        include_stdlib: bool = False,
        ignored_dirs: frozenset[str] = DEFAULT_IGNORED_DIRS,
    ) -> None:
        """Configure filtering behavior for external and standard-library imports.

        Args:
            include_external (bool): If True, third-party packages are added as
                ``NodeType.EXTERNAL`` nodes (e.g., ``external:networkx``).
            include_stdlib (bool): If True, Python standard-library imports are
                also recorded as external nodes. Disabled by default to avoid
                cluttering architectural diagrams.
            ignored_dirs (frozenset[str]): Directory names skipped during default
                filesystem traversal.
        """
        self.include_external = include_external
        self.include_stdlib = include_stdlib
        self.ignored_dirs = ignored_dirs

    def analyze(
        self,
        root_path: Path,
        project_name: str | None = None,
        graph: UnifiedGraph | None = None,
        files: list[Path] | None = None,
    ) -> PythonAnalysisResult:
        """Analyze a Python repository and populate a UnifiedGraph.

        Args:
            root_path (Path): Root directory of the target Python project.
            project_name (str | None): Name for a newly created graph when
                ``graph`` is None. Defaults to ``root_path.name``.
            graph (UnifiedGraph | None): Existing graph to enrich, or None to
                instantiate a new ``UnifiedGraph``.
            files (list[Path] | None): Explicit list of Python files to scan.
                When None, discovers ``.py`` files under ``root_path`` while
                skipping ``ignored_dirs``.

        Returns:
            PythonAnalysisResult: Populated graph, scanned file count, and any
                non-fatal parse warnings.

        Raises:
            FileNotFoundError: If ``root_path`` does not exist or is not a directory.
        """
        resolved_root = root_path.resolve()
        if not resolved_root.is_dir():
            raise FileNotFoundError(f"Project directory not found: '{root_path}'")

        target_graph = graph or UnifiedGraph(
            project_name=project_name or resolved_root.name
        )
        python_files = (
            sorted(file_path.resolve() for file_path in files)
            if files is not None
            else self._discover_files(resolved_root)
        )

        # Pass 1: register every internal module node before creating any edges
        internal_modules: dict[str, Path] = {}
        for file_path in python_files:
            module_name, is_package = path_to_module_name(file_path, resolved_root)
            posix_path = file_path.relative_to(resolved_root).as_posix()
            internal_modules[module_name] = file_path
            target_graph.add_node(
                Node(
                    id=module_name,
                    name=module_name,
                    node_type=NodeType.MODULE,
                    file_path=posix_path,
                    metadata={"is_package": is_package},
                )
            )

        # Pass 2: parse imports and wire internal/external dependency edges
        warnings: list[str] = []
        for file_path in python_files:
            records, error = extract_imports_from_file(file_path, resolved_root)
            if error is not None:
                warnings.append(error)
                continue

            for record in records:
                target_id = self._resolve_target(record, internal_modules, target_graph)
                # Ignore unresolved targets and self-imports to keep graph clean
                if target_id is None or target_id == record.source_module:
                    continue

                evidence = Evidence(
                    source_type=EvidenceSource.CODE,
                    observed_value=record.raw_statement,
                    file_path=record.file_path,
                    line_number=record.line_number,
                    confidence=1.0,
                )
                target_graph.add_edge(
                    Edge(
                        source_id=record.source_module,
                        target_id=target_id,
                        relation_type=RelationType.IMPORTS,
                        evidences=[evidence],
                    )
                )

        return PythonAnalysisResult(
            graph=target_graph,
            files_scanned=len(python_files),
            warnings=warnings,
        )

    def _discover_files(self, root_path: Path) -> list[Path]:
        """Find all Python files under root_path while skipping ignored folders.

        Args:
            root_path (Path): Resolved project root directory.

        Returns:
            list[Path]: Deterministically sorted list of discovered ``.py`` files.
        """
        discovered: list[Path] = []
        for path in root_path.rglob("*.py"):
            relative_parts = path.relative_to(root_path).parts
            if any(part in self.ignored_dirs for part in relative_parts[:-1]):
                continue
            discovered.append(path)
        return sorted(discovered)

    def _resolve_target(
        self,
        record: ParsedImport,
        internal_modules: dict[str, Path],
        graph: UnifiedGraph,
    ) -> str | None:
        """Match an extracted import against internal modules or external packages.

        Args:
            record (ParsedImport): Single parsed import statement.
            internal_modules (dict[str, Path]): Map of known repository module IDs.
            graph (UnifiedGraph): Graph where external package nodes are added on demand.

        Returns:
            str | None: Target node ID to connect, or None if filtered out.
        """
        for candidate in record.candidate_targets:
            if candidate in internal_modules:
                return candidate

        # Unresolved relative imports point inside the project, never to external packages
        if record.is_relative or not self.include_external:
            return None

        top_level = record.candidate_targets[0].split(".")[0]
        if top_level in sys.stdlib_module_names and not self.include_stdlib:
            return None

        external_id = f"external:{top_level}"
        graph.add_node(
            Node(
                id=external_id,
                name=top_level,
                node_type=NodeType.EXTERNAL,
                metadata={"is_stdlib": top_level in sys.stdlib_module_names},
            )
        )
        return external_id
