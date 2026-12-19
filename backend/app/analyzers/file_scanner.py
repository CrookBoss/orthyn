"""
Secure File Scanner - Orthyn Project

This module recursively scans all .py files in a given folder path and
filters out hidden or unnecessary files at the beginning according to
security policy.

Orthyn's "Secure File Scanner" (step 3) requirements.
"""

import os
import stat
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
        ".env",
    }
)

# Pre-compute casefolded set for fast case-insensitive matching.
_IGNORED_CF: frozenset[str] = frozenset(n.casefold() for n in DEFAULT_IGNORED_DIRS)


def _should_skip_dir(name: str) -> bool:
    """Return True if a directory name should be ignored."""
    n = name.casefold()
    return n in _IGNORED_CF or n.startswith(".env.")


def _is_junction(path: Path) -> bool:
    """Detect directory junctions using the API available in this Python version."""
    isjunction = getattr(os.path, "isjunction", None)

    if isjunction is not None:
        return isjunction(path)

    if os.name != "nt":
        return False

    return getattr(path.lstat(), "st_reparse_tag", None) == stat.IO_REPARSE_TAG_MOUNT_POINT


def discover_python_files(root_path: str | Path) -> list[Path]:
    """
    Recursively scan all .py files under root_path.

    Ignored directories (.git, .venv, node_modules, dist, build, .env, etc.)
    are pruned *before* descent so their contents are never visited.
    Symbolic links and Windows junctions pointing outside the tree are skipped.
    Only regular files ending in .py (case-insensitive) are returned.
    Files named .env.* are excluded.

    Args:
        root_path: Path to the root folder to scan.

    Returns:
        Alphabetically sorted list of .py file Paths (casefold key).

    Raises:
        TypeError: If root_path is not a path-like object.
        FileNotFoundError: If root_path does not exist.
        NotADirectoryError: If root_path is not a directory.
        RuntimeError: If a symlink loop is detected during resolution.
    """
    if not isinstance(root_path, (str, Path)):
        raise TypeError("root_path must be a str or pathlib.Path")

    root_path = Path(root_path)

    try:
        resolved_root = root_path.resolve()
    except RuntimeError as exc:
        raise RuntimeError(f"symlink loop detected while resolving {root_path}") from exc

    if not resolved_root.exists():
        raise FileNotFoundError(f"folder not found: {root_path}")

    if not resolved_root.is_dir():
        raise NotADirectoryError(f"specified path is not a directory: {root_path}")

    found: list[Path] = []

    for dirpath, dirnames, filenames in os.walk(root_path, followlinks=False):
        current = Path(dirpath)

        # Prune ignored directories in-place so os.walk never descends into them.
        # Also prune symlinks and junctions.
        kept_dirs = []
        for d in dirnames:
            d_path = current / d
            try:
                is_link = d_path.is_symlink()
                is_junc = _is_junction(d_path)
            except (OSError, PermissionError):
                # Cannot stat this directory; skip it safely.
                continue

            if _should_skip_dir(d) or is_link or is_junc:
                continue
            kept_dirs.append(d)

        dirnames[:] = kept_dirs

        for name in filenames:
            # Case-insensitive .py extension check
            if not name.lower().endswith(".py"):
                continue
            # Exclude .env and .env.* files
            n = name.casefold()
            if n == ".env" or n.startswith(".env."):
                continue

            file_path = current / name

            try:
                if file_path.is_symlink():
                    continue
            except (OSError, PermissionError):
                continue

            found.append(file_path)

    # Deterministic sort: normalize separators first, then casefold.
    # Tie-break with raw relative path so Linux (A.py/a.py) stays stable.
    def sort_key(p: Path) -> tuple[str, str]:
        rel = p.relative_to(root_path).as_posix()
        return (rel.casefold(), rel)

    found.sort(key=sort_key)

    return found
