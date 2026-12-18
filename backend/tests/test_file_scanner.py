"""
Orthyn'in güvenli dosya tarayıcısı için birim testleri (3. adım).

Covers:
- Basic .py file discovery
- .env / .env.* filtering
- .venv / venv directory filtering
- Deterministic (alphabetical) sorting
- FileNotFoundError on missing directory
"""

import pytest
from pathlib import Path

from app.analyzers.file_scanner import discover_python_files

def test_discover_python_files_basic(tmp_path: Path) -> None:
    """
    Geçici klasördeki tüm .py dosyalarının bulunup döndürülmesi.
    """
    (tmp_path / "main.py").write_text("print('hello World :)')")
    (tmp_path / "utils.py").write_text("def helper():pass")
    (tmp_path / "models.py").write_text("class User: pass")

    result = discover_python_files(tmp_path)

    assert len(result) == 3
    assert all(p.suffix == ".py" for p in result)

def test_discover_python_files_ignors_env_and_venv(tmp_path:Path) -> None:
    """
    .env, .env.development, .venv/ ve venv/ içindeki dosyaların atlanması.
    """
    #.env dosyaları(kök dizinde)
    (tmp_path / ".env").write_text("SECRET=123")
    (tmp_path / ".env.development").write_text("DEBUG=true")

    #venv klasörü icinde .py dosyaları
    venv_dir2 = tmp_path / "venv" / "lib"
    venv_dir2.mkdir(parents=True)
    (venv_dir2 / "internal_pkg.py").write_text("# internal")

    #normal .py
    (tmp_path / "app.py").write_text("print('app')")

    # Sadece app.py dönebilir; .env, .env.development, .venv, venv yoksay
    result = discover_python_files(tmp_path) 
    assert len(result) == 1
    assert result[0].name == "app.py"

    # .env dosyalarının result'ta olmadığının kanıtı
    env_files = [p for p in result if p.name == ".env" or p.name == ".env.development"]
    assert len(env_files) == 0


def test_discover_python_files_ignores_other_dirs(tmp_path: Path) -> None:
    """
    .git, __pycache__, node_modules, dist, build klasörlerinin atlanması.
    """
    # .git
    git_dir = tmp_path / ".git"
    git_dir.mkdir()
    (git_dir / "config.py").write_text("# git config")

    # __pycache__
    pycache_dir = tmp_path / "__pycache__"
    pycache_dir.mkdir()
    (pycache_dir / "cached.pyc").write_text("# cached")

    # node_modules
    node_dir = tmp_path / "node_modules"
    node_dir.mkdir()
    (node_dir / "some_lib.py").write_text("# lib")

    # dist
    dist_dir = tmp_path / "dist"
    dist_dir.mkdir()
    (dist_dir / "bundle.py").write_text("# bundle")

    # build
    build_dir = tmp_path / "build"
    build_dir.mkdir()
    (build_dir / "output.py").write_text("# output")

    # Normal dosya
    (tmp_path / "main.py").write_text("print('main')")

    result = discover_python_files(tmp_path)

    assert len(result) == 1
    assert result[0].name == "main.py"


def test_discover_python_files_returns_sorted(tmp_path: Path) -> None:
    """
    Dönüş listesinin alfabetik (deterministik) sıralı olması.
    """
    (tmp_path / "zebra.py").write_text("# z")
    (tmp_path / "alpha.py").write_text("# a")
    (tmp_path / "mid.py").write_text("# m")

    result = discover_python_files(tmp_path)

    names = [p.name for p in result]
    assert names == ["alpha.py", "mid.py", "zebra.py"]
    assert names == sorted(names)


def test_discover_python_files_raises_on_missing_dir(tmp_path: Path) -> None:
    """
    Mevcut olmayan klasör için FileNotFoundError fırlatılması.
    """
    missing = tmp_path / "does_not_exist"

    with pytest.raises(FileNotFoundError):
        discover_python_files(missing)

def test_discover_python_files_empty_directory(tmp_path:Path) ->None:
    """
    Boş klasörde boş liste dönmeli.
    """
    result= discover_python_files(tmp_path)
    assert result == []

def test_discover_python_files_symlink_not_followed(tmp_path: Path) -> None:
    """
    Sembolik linkten gelen .py dosyası taranmamalı veya dolaşma yapılmamalı.
    Bu test, link izlenip dışarıya sızdıysa yakalar.
    """
    import os

    # Dışarıda bir .py dosyası oluştur
    external = tmp_path / "external.py"
    external.write_text("print('external')")

    # tmp_path içine bir sembolik link oluştur (Windows'ta developer modu gerekir)
    link_path = tmp_path / "link_to_external.py"
    try:
        os.symlink(external, link_path)
    except (OSError, NotImplementedError):
        pytest.skip("Sembolik link oluşturulamadı (Windows kısıtlaması)")

    result = discover_python_files(tmp_path)

    # Link dosyası result'ta olmamalı (veya içeriği external olmamalı)
    link_names = [p.name for p in result]
    assert "external.py" not in link_names or link_path not in result

def test_discover_python_files_turkish_characters(tmp_path: Path) -> None:
    """
    Türkçe karakterli dosya isimleriyle çalışabilirlik.
    """
    (tmp_path / "veri.py").write_text("print('merhaba')")
    (tmp_path / "müşteri.py").write_text("printf('Ü ü o ö')")
    (tmp_path / "şifre.py").write_text("print('şifre')")

    result = discover_python_files(tmp_path)

    assert len(result) == 3
    names = [p.name for p in result]
    assert "veri.py" in names
    assert "müşteri.py" in names
    assert "şifre.py" in names

def test_discover_python_files_non_python_content_with_py_extension(tmp_path: Path) -> None:
    """
    .py uzantılı ama içerik Python olmayan dosyalar.
    Bu test, dosya uzantısına sadece bakıldığını gösterir (içerik doğrulaması yok).
    """
    fake_py = tmp_path / "not_really_python.py"
    fake_py.write_text("bu python kodu degil, sadece metin")

    result = discover_python_files(tmp_path)

    # Şu anki implementasyon sadece uzantıya bakar, bu yüzden bu dosya dahil olur
    # Eğer ileride içerik doğrulaması eklenirse bu test değişecek
    assert len(result) == 1
    assert result[0].name == "not_really_python.py"

def test_discover_python_files_deeply_nested(tmp_path: Path) -> None:
    """
    Çok derin iç içe klasör yapısı.
    """
    deep = tmp_path / "a" / "b" / "c" / "d" / "e"
    deep.mkdir(parents=True)
    (deep / "deep_file.py").write_text("print('deep')")

    result = discover_python_files(tmp_path)
    
    assert len(result) == 1
    assert result[0].name == "deep_file.py"
    assert "a" in str(result[0])
    assert "e" in str(result[0])