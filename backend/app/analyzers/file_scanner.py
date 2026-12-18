"""
Güvenli Dosya Tarayıcı - Orthyn Proje

Bu modül, verilen bir klasör yolundaki tüm .py dosyalarını
özyinelemeli olarak tarar ve güvenlik politikası gereği
gizli veya gereksiz dosyaları baştan filtreler.

Orthyn'in "Güvenli Dosya Tarayıcı" (3. adım) gerekliliklerini karşılar.
"""

from pathlib import Path

# Varsayılan olarak hariç tutulan dizin ve dosya kalıpları.
# Bu listedeki herhangi bir parçayı içeren yol atlanır.
DEFAULT_IGNORED_DIRS: frozenset[str] = frozenset({
    ".git",
    ".venv",
    "venv",
    "__pycache__",
    "node_modules",
    "dist",
    "build",
})
# .env dosyasını ve .env* gibi dosyaları farklı bir if icine kontrol ediliyor.

def _is_ignored(path: Path) -> bool:
    """
    Verilen yoldaki herhangi bir bölüm ignored listedeyse True döner.
    .env ve .env.* dosyaları da burada yakalanır.
    """
    parts = path.parts

    # Dizin isimlerini kontrol et
    for part in parts:
        if part in DEFAULT_IGNORED_DIRS:
            return True

    # Dosya ismini kontrol et (.env, .env.development, .env.production vb.)
    file_name = path.name
    if file_name == ".env" or file_name.startswith(".env."):
        return True

    return False

def discover_python_files(root_path: Path) -> list[Path]:
    """
    Verilen klasör yolundaki tüm .py dosyalarını özyinelemeli olarak tarar
    ve alfabetik sıralı bir liste olarak döndürür.

    Args:
        root_path: Taranacak kök klasör yolu.

    Returns:
        Alfabetik sıralı .py dosya yollarının listesi.

    Raises:
        FileNotFoundError: root_path mevcut değilse.
    """
    if not root_path.exists():
        raise FileNotFoundError(f"klasör bulunamadı: {root_path}")

    if not root_path.is_dir():
        raise FileNotFoundError(f"belirtilen yol bir klasör değil: {root_path}")

    python_files: list[Path] = []

    for file_path in root_path.rglob("*.py"):
        try:
            if not _is_ignored(file_path):
                python_files.append(file_path)
        except PermissionError:
            continue

    # Deterministik (alfabetik) sıralama
    python_files.sort()

    return python_files
