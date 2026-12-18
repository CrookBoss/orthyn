"""Unit tests for Orthyn's deterministic Python AST analyzer.

Covers absolute and relative import resolution, package ``__init__.py`` handling,
multi-import evidence merging, external/stdlib filtering, resilience against
syntax errors, ignored directory skipping, and custom file/graph injection.
"""

from pathlib import Path

import pytest

from app.analyzers import PythonASTAnalyzer, path_to_module_name
from app.core import EvidenceSource, NodeType, RelationType, UnifiedGraph


def _write_file(base_dir: Path, relative_path: str, content: str) -> Path:
    """Create parent directories and write a UTF-8 Python source file.

    Args:
        base_dir (Path): Temporary project root directory.
        relative_path (str): POSIX-style path relative to ``base_dir``.
        content (str): Python source text to write into the file.

    Returns:
        Path: Full path to the created file.
    """
    target = base_dir / relative_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return target


def test_path_to_module_name_handles_modules_and_packages(tmp_path: Path) -> None:
    """Verify regular modules and __init__.py files map to expected dotted IDs."""
    module_file = _write_file(tmp_path, "services/payment.py", "")
    init_file = _write_file(tmp_path, "services/__init__.py", "")

    assert path_to_module_name(module_file, tmp_path) == ("services.payment", False)
    assert path_to_module_name(init_file, tmp_path) == ("services", True)


def test_absolute_imports_merge_multiple_evidences_with_line_numbers(
    tmp_path: Path,
) -> None:
    """Verify multiple imports between two modules collapse into one edge with proofs."""
    _write_file(
        tmp_path, "models/user.py", "class User:\n    pass\n\nclass Role:\n    pass\n"
    )
    _write_file(
        tmp_path,
        "frontend/checkout.py",
        "from models.user import User, Role\n\nimport models.user\n",
    )

    result = PythonASTAnalyzer().analyze(tmp_path, project_name="demo-shop")
    assert result.files_scanned == 2
    assert result.warnings == []

    edge = result.graph.get_edge(
        "frontend.checkout", "models.user", RelationType.IMPORTS
    )
    assert edge is not None
    # Two symbols from line 1 plus one direct module import on line 3 = 3 evidences
    assert len(edge.evidences) == 3
    assert all(ev.source_type == EvidenceSource.CODE for ev in edge.evidences)
    assert all(ev.file_path == "frontend/checkout.py" for ev in edge.evidences)
    assert {ev.line_number for ev in edge.evidences} == {1, 3}


def test_relative_imports_and_package_init_resolution(tmp_path: Path) -> None:
    """Verify single-dot and parent double-dot relative imports resolve internally."""
    _write_file(tmp_path, "pkg/__init__.py", "from .helper import run\n")
    _write_file(tmp_path, "pkg/helper.py", "def run() -> None:\n    pass\n")
    _write_file(tmp_path, "pkg/sub/__init__.py", "")
    _write_file(tmp_path, "pkg/sub/sibling.py", "VALUE = 1\n")
    _write_file(
        tmp_path,
        "pkg/sub/worker.py",
        "from . import sibling\nfrom ..helper import run\n",
    )

    result = PythonASTAnalyzer(include_external=False).analyze(tmp_path)
    assert result.warnings == []

    # Package __init__.py -> sibling module inside pkg
    assert result.graph.get_edge("pkg", "pkg.helper", RelationType.IMPORTS) is not None
    # Subpackage module -> same-level sibling and parent-level helper
    assert result.graph.get_edge(
        "pkg.sub.worker", "pkg.sub.sibling", RelationType.IMPORTS
    )
    assert result.graph.get_edge("pkg.sub.worker", "pkg.helper", RelationType.IMPORTS)


def test_external_and_stdlib_filtering(tmp_path: Path) -> None:
    """Verify stdlib is skipped by default while third-party packages are tracked."""
    _write_file(
        tmp_path,
        "api/routes.py",
        "import json\nfrom pathlib import Path\nimport fastapi\n",
    )

    # Default settings: include third-party external packages, exclude Python stdlib
    default_res = PythonASTAnalyzer().analyze(tmp_path)
    fastapi_node = default_res.graph.get_node("external:fastapi")
    assert fastapi_node is not None
    assert fastapi_node.node_type == NodeType.EXTERNAL
    assert default_res.graph.get_node("external:json") is None
    assert default_res.graph.get_node("external:pathlib") is None

    # Opt-in stdlib mode records standard-library imports with metadata flag
    stdlib_res = PythonASTAnalyzer(include_stdlib=True).analyze(tmp_path)
    json_node = stdlib_res.graph.get_node("external:json")
    assert json_node is not None
    assert json_node.metadata["is_stdlib"] is True

    # Opt-out external mode keeps only internal project modules
    internal_only = PythonASTAnalyzer(include_external=False).analyze(tmp_path)
    assert internal_only.graph.get_node("external:fastapi") is None


def test_syntax_error_records_warning_without_aborting_scan(tmp_path: Path) -> None:
    """Verify broken Python files emit warnings while valid files still get scanned."""
    _write_file(tmp_path, "app/broken.py", "def incomplete(:\n    pass\n")
    _write_file(tmp_path, "app/healthy.py", "import requests\n")

    result = PythonASTAnalyzer().analyze(tmp_path)
    assert result.files_scanned == 2
    assert len(result.warnings) == 1
    assert "app/broken.py" in result.warnings[0]

    # Healthy module and its dependency must still exist in the resulting graph
    assert result.graph.get_edge(
        "app.healthy", "external:requests", RelationType.IMPORTS
    )


def test_ignored_directories_and_explicit_file_list(tmp_path: Path) -> None:
    """Verify default discovery skips .venv/__pycache__ and supports explicit files."""
    valid_file = _write_file(tmp_path, "src/main.py", "import httpx\n")
    _write_file(tmp_path, ".venv/lib/site.py", "import secret_pkg\n")
    _write_file(tmp_path, "__pycache__/cached.py", "import cached_pkg\n")

    # Default discovery must skip ignored directories
    auto_res = PythonASTAnalyzer().analyze(tmp_path)
    assert auto_res.files_scanned == 1
    assert auto_res.graph.get_node("src.main") is not None
    assert auto_res.graph.get_node("external:secret_pkg") is None

    # Passing an existing graph and explicit files (for future file_scanner integration)
    existing_graph = UnifiedGraph(project_name="custom-run")
    injected_res = PythonASTAnalyzer().analyze(
        tmp_path,
        graph=existing_graph,
        files=[valid_file],
    )
    assert injected_res.graph is existing_graph
    assert injected_res.files_scanned == 1


def test_analyze_raises_on_missing_directory(tmp_path: Path) -> None:
    """Verify scanning a non-existent path fails fast with FileNotFoundError."""
    missing_dir = tmp_path / "does_not_exist"
    with pytest.raises(FileNotFoundError):
        PythonASTAnalyzer().analyze(missing_dir)
