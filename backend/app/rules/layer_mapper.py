"""Cross-platform path-to-layer glob matcher for Orthyn's Intent layer.

This module normalizes Windows and POSIX file paths and maps repository files
to architectural layers defined in ``architecture.yaml``. It implements a
deterministic POSIX glob matcher supporting ``**`` (recursive directories),
``*`` (single segment), and ``?`` (single character) without relying on
Python 3.13-only APIs.
"""

import re
from collections.abc import Sequence
from functools import lru_cache
from pathlib import PurePath

from app.rules.schema import LayerRule


def normalize_posix_path(path: str | PurePath) -> str:
    """Normalize a Windows or POSIX relative path into canonical POSIX form.

    Converts backslashes to forward slashes, strips leading ``./`` or ``/``
    prefixes, and collapses repeated separators so glob rules behave
    identically across Windows, macOS, and Linux.

    Args:
        path (str | PurePath): Raw file path or glob pattern.

    Returns:
        str: Canonical POSIX-style relative path.
    """
    normalized = str(path).strip().replace("\\", "/")
    while normalized.startswith("./"):
        normalized = normalized[2:]
    normalized = normalized.lstrip("/")
    return re.sub(r"/+", "/", normalized)


@lru_cache(maxsize=256)
def _compile_glob(normalize_pattern: str) -> re.Pattern[str]:
    """Translate a normalized POSIX glob pattern into an anchored regex.

    Args:
        normalized_pattern (str): Canonical POSIX glob pattern.

    Returns:
        re.Pattern[str]: Compiled full-string regular expression.
    """
    regex_parts: list[str] = [r"\A"]
    index = 0
    length = len(normalize_pattern)

    while index < length:
        if normalize_pattern[index : index + 3] == "**/":
            # Matches zero or more nested directory prefixes
            regex_parts.append("(?:.*/)?")
            index += 3
        elif normalize_pattern[index : index + 2] == "**":
            # Matches across any number of path segments
            regex_parts.append(".*")
            index += 2
        elif normalize_pattern[index] == "*":
            # Matches within a single path segment only
            regex_parts.append("[^/]*")
            index += 1
        elif normalize_pattern[index] == "?":
            regex_parts.append("[^/]")
            index += 1
        else:
            regex_parts.append(re.escape(normalize_pattern[index]))
            index += 1

    regex_parts.append(r"\Z")
    return re.compile("".join(regex_parts))


def matches_glob_pattern(file_path: str | PurePath, pattern: str) -> bool:
    """Check whether a repository-relative file path matches a glob pattern.

    Args:
        file_path (str | PurePath): Relative path to a file (Windows or POSIX).
        pattern (str): Glob pattern from a ``LayerRule`` (e.g., ``frontend/**``).

    Returns:
        bool: True if ``file_path`` satisfies ``pattern``, False otherwise.
    """
    norm_path = normalize_posix_path(file_path)
    norm_pattern = normalize_posix_path(pattern)
    if not norm_path or not norm_pattern:
        return False
    return _compile_glob(norm_pattern).match(norm_path) is not None


def resolve_layer_for_path(
    file_path: str | PurePath,
    layers: Sequence[LayerRule],
) -> str | None:
    """Determine which declared architectural layer owns a given file path.

    Layers are evaluated in declaration order so the first matching rule wins
    deterministically when patterns overlap.

    Args:
        file_path (str | PurePath): Repository-relative path to inspect.
        layers (Sequence[LayerRule]): Ordered layer definitions from
            ``ArchitectureConfig.layers``.

    Returns:
        str | None: Name of the first matching layer, or None if unassigned.
    """
    normalized = normalize_posix_path(file_path)
    if not normalized:
        return None

    for layer in layers:
        for pattern in layer.paths:
            if matches_glob_pattern(normalized, pattern):
                return layer.name

    return None
