"""
Secure File Scanner - Orthyn Project

This module recursively scans all .py files in a given folder path and
filters out hidden or unnecessary files at the beginning according to
security policy.

Orthyn's "Secure File Scanner" (step 3) requirements.
"""

from pathlib import Path

# Default directory and file patterns to exclude.
# Any path containing one of these parts will be skipped.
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


def _is_ignored(path: Path, root_path: Path) -> bool:
    """
    Returns True if any part of the given path is in the ignored list.
    Uses relative path from root_path to avoid false positives when a
    parent directory happens to share an ignored name (e.g. C:\\...\\build\\my_project).
    .env and .env.* files are also caught here.
    """
    try:
        relative_parts = path.relative_to(root_path).parts
    except ValueError:
        # path is not under root_path, treat as not ignored
        return False

    for part in relative_parts:
        if part in DEFAULT_IGNORED_DIRS:
            return True

    # Check file name (.env, .env.development, .env.production, etc.)
    file_name = path.name
    return file_name == ".env" or file_name.startswith(".env.")


def discover_python_files(root_path: Path) -> list[Path]:
    """
    Recursively scans all .py files in the given folder path and
    returns them as an alphabetically sorted list.

    Args:
        root_path: The root folder path to scan.

    Returns:
        Alphabetically sorted list of .py file paths.

    Raises:
        FileNotFoundError: If root_path does not exist or is not a directory.
    """
    if not root_path.resolve().is_dir():
        raise FileNotFoundError(f"folder not found or is not a directory: {root_path}")

    python_files: list[Path] = []

    for file_path in root_path.rglob("*.py"):
        if not file_path.is_file() or file_path.is_symlink():
            continue
        if not _is_ignored(file_path, root_path):
            python_files.append(file_path)

    # Deterministic (alphabetical) sorting
    python_files.sort()

    return python_files
