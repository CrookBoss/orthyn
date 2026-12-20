"""
Unit tests for Orthyn's secure file scanner (step 3).

Covers:
- Basic .py file discovery
- .env / .env.* filtering
- .venv / venv directory filtering
- Deterministic (alphabetical) sorting
- FileNotFoundError on missing directory
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from app.analyzers.file_scanner import _is_junction, discover_python_files


def test_discover_python_files_basic(tmp_path: Path) -> None:
    """
    All .py files in the temporary folder are found and returned with correct names.
    """
    (tmp_path / "main.py").write_text("print('hello World :)')", encoding="utf-8")
    (tmp_path / "utils.py").write_text("def helper(): pass", encoding="utf-8")
    (tmp_path / "models.py").write_text("class User: pass", encoding="utf-8")

    result = discover_python_files(tmp_path)

    assert len(result) == 3
    assert all(p.suffix == ".py" for p in result)
    names = sorted(p.name for p in result)
    assert names == ["main.py", "models.py", "utils.py"]


def test_discover_python_files_ignores_env_and_venv(tmp_path: Path) -> None:
    """
    Files inside .env, .env.development, .venv/, and venv/ are skipped.
    """
    # .env files in root directory
    (tmp_path / ".env").write_text("SECRET=123", encoding="utf-8")
    (tmp_path / ".env.development").write_text("DEBUG=true", encoding="utf-8")
    # .env.py file to test .env.* filter
    (tmp_path / ".env.py").write_text("SECRET_KEY = 'abc'", encoding="utf-8")

    # .py files inside .venv folder
    venv_dir = tmp_path / ".venv" / "lib"
    venv_dir.mkdir(parents=True)
    (venv_dir / "internal_pkg.py").write_text("# internal", encoding="utf-8")

    # .py files inside venv folder (non-dot version)
    venv_dir2 = tmp_path / "venv" / "lib"
    venv_dir2.mkdir(parents=True)
    (venv_dir2 / "internal_pkg.py").write_text("# internal", encoding="utf-8")

    # normal .py file
    (tmp_path / "app.py").write_text("print('app')", encoding="utf-8")

    # Only app.py should be returned; .env, .env.development, .env.py, .venv, venv are skipped
    result = discover_python_files(tmp_path)
    assert len(result) == 1
    assert result[0].name == "app.py"

    # Proof that .env files are not in result
    env_files = [p for p in result if p.name == ".env" or p.name.startswith(".env.")]
    assert len(env_files) == 0


def test_discover_python_files_ignores_env_directory(tmp_path: Path) -> None:
    """
    .env directory (virtual env) is skipped entirely; .py inside it not scanned.
    """
    env_dir = tmp_path / ".env"
    env_dir.mkdir()
    (env_dir / "lib" / "site-packages").mkdir(parents=True)
    (env_dir / "lib" / "site-packages" / "secret.py").write_text("SECRET=123", encoding="utf-8")

    (tmp_path / "app.py").write_text("print('app')", encoding="utf-8")

    result = discover_python_files(tmp_path)
    assert len(result) == 1
    assert result[0].name == "app.py"


def test_discover_python_files_ignores_other_dirs(tmp_path: Path) -> None:
    """
    .git, __pycache__, node_modules, dist, build folders are skipped.
    """
    # .git
    git_dir = tmp_path / ".git"
    git_dir.mkdir()
    (git_dir / "config.py").write_text("# git config", encoding="utf-8")

    # __pycache__ with .py file to actively verify directory filtering
    pycache_dir = tmp_path / "__pycache__"
    pycache_dir.mkdir()
    (pycache_dir / "cached.py").write_text("# cached", encoding="utf-8")

    # node_modules
    node_dir = tmp_path / "node_modules"
    node_dir.mkdir()
    (node_dir / "some_lib.py").write_text("# lib", encoding="utf-8")

    # dist
    dist_dir = tmp_path / "dist"
    dist_dir.mkdir()
    (dist_dir / "bundle.py").write_text("# bundle", encoding="utf-8")

    # build
    build_dir = tmp_path / "build"
    build_dir.mkdir()
    (build_dir / "output.py").write_text("# output", encoding="utf-8")

    # Normal file
    (tmp_path / "main.py").write_text("print('main')", encoding="utf-8")

    result = discover_python_files(tmp_path)

    assert len(result) == 1
    assert result[0].name == "main.py"


def test_discover_python_files_case_insensitive(tmp_path: Path) -> None:
    """
    Windows-style case variations are ignored (.ENV.py, Venv, Node_Modules).
    """
    # .ENV.py should be excluded
    (tmp_path / ".ENV.py").write_text("SECRET=123", encoding="utf-8")

    # Venv/ (capital V) should be excluded
    venv_dir = tmp_path / "Venv"
    venv_dir.mkdir()
    (venv_dir / "lib.py").write_text("# lib", encoding="utf-8")

    # node_modules/ (capital N,M) should be excluded
    node_dir = tmp_path / "Node_Modules"
    node_dir.mkdir()
    (node_dir / "pkg.py").write_text("# pkg", encoding="utf-8")

    (tmp_path / "app.py").write_text("print('app')", encoding="utf-8")

    result = discover_python_files(tmp_path)
    assert len(result) == 1
    assert result[0].name == "app.py"


def test_discover_python_files_build_root_folder(tmp_path: Path) -> None:
    """
    Root folder named 'build' still allows scanning of real .py files inside.
    Only nested ignored dirs are filtered, not the root itself.
    """
    build_dir = tmp_path / "build"
    build_dir.mkdir()
    (build_dir / "app.py").write_text("print('app')", encoding="utf-8")
    (build_dir / "utils.py").write_text("def helper(): pass", encoding="utf-8")

    result = discover_python_files(build_dir)

    assert len(result) == 2
    names = sorted(p.name for p in result)
    assert names == ["app.py", "utils.py"]


def test_discover_python_files_nested_node_modules(tmp_path: Path) -> None:
    """
    Deeply nested node_modules/x/y.py is skipped.
    """
    node_modules = tmp_path / "a" / "b" / "node_modules" / "x" / "y"
    node_modules.mkdir(parents=True)
    (node_modules / "deep.py").write_text("print('deep')", encoding="utf-8")

    (tmp_path / "app.py").write_text("print('app')", encoding="utf-8")

    result = discover_python_files(tmp_path)
    assert len(result) == 1
    assert result[0].name == "app.py"


def test_discover_python_files_returns_sorted(tmp_path: Path) -> None:
    """
    Returned list is alphabetically (deterministically) sorted across subfolders.
    """
    sub = tmp_path / "subfolder"
    sub.mkdir()
    (sub / "zebra.py").write_text("# z", encoding="utf-8")
    (tmp_path / "alpha.py").write_text("# a", encoding="utf-8")
    (sub / "mid.py").write_text("# m", encoding="utf-8")

    result = discover_python_files(tmp_path)

    paths = [str(p) for p in result]
    assert paths == sorted(paths, key=lambda s: s.casefold())


def test_discover_python_files_raises_on_missing_dir(tmp_path: Path) -> None:
    """
    FileNotFoundError is raised for a non-existent folder.
    """
    missing = tmp_path / "does_not_exist"

    with pytest.raises(FileNotFoundError):
        discover_python_files(missing)


def test_discover_python_files_empty_directory(tmp_path: Path) -> None:
    """
    Empty folder should return an empty list.
    """
    result = discover_python_files(tmp_path)
    assert result == []


def test_discover_python_files_symlink_not_followed(tmp_path: Path) -> None:
    """
    .py files from symbolic links should not be scanned or followed.
    This test catches if the link is followed and leaks outside.
    """

    # Create a project directory inside tmp_path
    project = tmp_path / "project"
    project.mkdir()

    # Create an external .py file OUTSIDE the scanned directory
    external = tmp_path / "external.py"
    external.write_text("print('external')", encoding="utf-8")

    # Create a .py file inside project
    (project / "internal.py").write_text("print('internal')", encoding="utf-8")

    # Create a symbolic link inside project pointing outside
    link_path = project / "link_to_external.py"
    try:
        os.symlink(external, link_path)
    except (OSError, NotImplementedError):
        pytest.skip("Symbolic link could not be created (Windows limitation)")

    result = discover_python_files(project)

    # Only internal.py should be found; symlink to external.py should be skipped
    names = [p.name for p in result]
    assert "internal.py" in names
    assert "external.py" not in names
    assert "link_to_external.py" not in names


def test_discover_python_files_turkish_characters(tmp_path: Path) -> None:
    """
    Compatibility with Turkish character file names.
    """
    (tmp_path / "veri.py").write_text("print('merhaba')", encoding="utf-8")
    (tmp_path / "müşteri.py").write_text("print('müşteri')", encoding="utf-8")
    (tmp_path / "şifre.py").write_text("print('şifre')", encoding="utf-8")

    result = discover_python_files(tmp_path)

    assert len(result) == 3
    names = [p.name for p in result]
    assert "veri.py" in names
    assert "müşteri.py" in names
    assert "şifre.py" in names


def test_discover_python_files_deeply_nested(tmp_path: Path) -> None:
    """
    Deeply nested folder structure returns exact expected path.
    """
    deep = tmp_path / "a" / "b" / "c" / "d" / "e"
    deep.mkdir(parents=True)
    (deep / "deep_file.py").write_text("print('deep')", encoding="utf-8")

    expected = deep / "deep_file.py"
    result = discover_python_files(tmp_path)

    assert result == [expected]


def test_discover_python_files_raises_on_file_path(tmp_path: Path) -> None:
    """
    NotADirectoryError is raised when root_path is a file, not a directory.
    """
    file_path = tmp_path / "some_file.txt"
    file_path.write_text("not a directory", encoding="utf-8")

    with pytest.raises(NotADirectoryError):
        discover_python_files(file_path)


def test_discover_python_files_empty_py_file(tmp_path: Path) -> None:
    """
    Empty (0-byte) .py files should be discovered without error.
    """
    empty_py = tmp_path / "empty.py"
    empty_py.write_text("", encoding="utf-8")

    result = discover_python_files(tmp_path)

    assert len(result) == 1
    assert result[0].name == "empty.py"


def test_discover_python_files_uppercase_extension(tmp_path: Path) -> None:
    """
    Uppercase .PY extensions should also be discovered.
    """
    (tmp_path / "test.PY").write_text("print('hello')", encoding="utf-8")
    (tmp_path / "normal.py").write_text("print('normal')", encoding="utf-8")

    result = discover_python_files(tmp_path)

    assert len(result) == 2
    names = sorted(p.name for p in result)
    assert names == ["normal.py", "test.PY"]


def test_discover_python_files_broken_symlink(tmp_path: Path) -> None:
    """
    Broken symbolic links (missing target) should be skipped without error.
    Skip if a symbolic link cannot be created on Windows.
    """

    # Broken symlink pointing to a non-existent target
    broken_link = tmp_path / "broken_link.py"
    try:
        os.symlink("/nonexistent/target.py", broken_link)
    except (OSError, NotImplementedError):
        pytest.skip("Symbolic link could not be created (Windows limitation)")

    (tmp_path / "real.py").write_text("print('real')", encoding="utf-8")

    result = discover_python_files(tmp_path)

    assert len(result) == 1
    assert result[0].name == "real.py"
    names = [p.name for p in result]
    assert "broken_link.py" not in names


def test_discover_python_files_skips_junction_on_python_311(tmp_path: Path) -> None:
    """Python 3.11 must skip Windows junctions using the compatibility fallback."""

    if sys.version_info >= (3, 12):
        pytest.skip("Python 3.12+ provides os.path.isjunction")
    if sys.platform != "win32":
        pytest.skip("Windows junctions are only available on Windows")

    project = tmp_path / "project"
    outside = tmp_path / "outside"
    project.mkdir()
    outside.mkdir()

    (project / "internal.py").write_text("print('internal')", encoding="utf-8")
    (outside / "external.py").write_text("print('external')", encoding="utf-8")

    junction = project / "linked_directory"
    result = subprocess.run(
        ["cmd", "/c", "mklink", "/J", str(junction), str(outside)],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        pytest.skip(f"Could not create a Windows junction: {result.stderr.strip()}")

    assert _is_junction(junction)
    assert discover_python_files(project) == [project / "internal.py"]
