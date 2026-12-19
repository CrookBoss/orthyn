"""
Unit tests for Orthyn's secure file scanner (step 3).

Covers:
- Basic .py file discovery
- .env / .env.* filtering
- .venv / venv directory filtering
- Deterministic (alphabetical) sorting
- FileNotFoundError on missing directory
"""

from pathlib import Path

import pytest

from app.analyzers.file_scanner import discover_python_files


def test_discover_python_files_basic(tmp_path: Path) -> None:
    """
    All .py files in the temporary folder are found and returned.
    """
    (tmp_path / "main.py").write_text("print('hello World :)')", encoding="utf-8")
    (tmp_path / "utils.py").write_text("def helper(): pass", encoding="utf-8")
    (tmp_path / "models.py").write_text("class User: pass", encoding="utf-8")

    result = discover_python_files(tmp_path)

    assert len(result) == 3
    assert all(p.suffix == ".py" for p in result)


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


def test_discover_python_files_ignores_other_dirs(tmp_path: Path) -> None:
    """
    .git, __pycache__, node_modules, dist, build folders are skipped.
    """
    # .git
    git_dir = tmp_path / ".git"
    git_dir.mkdir()
    (git_dir / "config.py").write_text("# git config")

    # __pycache__ with .py file (not .pyc, since rglob("*.py") already excludes .pyc)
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


def test_discover_python_files_returns_sorted(tmp_path: Path) -> None:
    """
    Returned list is alphabetically (deterministically) sorted.
    """
    (tmp_path / "zebra.py").write_text("# z", encoding="utf-8")
    (tmp_path / "alpha.py").write_text("# a", encoding="utf-8")
    (tmp_path / "mid.py").write_text("# m", encoding="utf-8")

    result = discover_python_files(tmp_path)

    names = [p.name for p in result]
    assert names == ["alpha.py", "mid.py", "zebra.py"]
    assert names == sorted(names)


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
    import os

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
    (tmp_path / "musteri.py").write_text("printf('U u o o')", encoding="utf-8")
    (tmp_path / "sifre.py").write_text("print('sifre')", encoding="utf-8")

    result = discover_python_files(tmp_path)

    assert len(result) == 3
    names = [p.name for p in result]
    assert "veri.py" in names
    assert "musteri.py" in names
    assert "sifre.py" in names


def test_discover_python_files_deeply_nested(tmp_path: Path) -> None:
    """
    Deeply nested folder structure.
    """
    deep = tmp_path / "a" / "b" / "c" / "d" / "e"
    deep.mkdir(parents=True)
    (deep / "deep_file.py").write_text("print('deep')", encoding="utf-8")

    result = discover_python_files(tmp_path)

    assert len(result) == 1
    assert result[0].name == "deep_file.py"
    assert "a" in str(result[0])
    assert "e" in str(result[0])
