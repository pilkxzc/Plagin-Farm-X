#!/usr/bin/env python3
"""
🚀 Portable Build Script for Plagin-Farm-X
==========================================

Creates a fully portable package with:
- All project files
- Embedded Python (no installation needed)
- All dependencies (pip packages)
- AdsPower cache (profiles, cookies, data) - COMPRESSED
- One-click launcher

Usage:
    python build_portable.py

Output:
    Plagin-Farm-X-Portable.zip - ready to transfer to any Windows PC
"""

import os
import sys
import shutil
import zipfile
import subprocess
import urllib.request
import json
import threading
import time
from pathlib import Path
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor

# ==================== CONFIGURATION ====================

# Python embedded version to download
PYTHON_VERSION = "3.11.9"
PYTHON_EMBED_URL = f"https://www.python.org/ftp/python/{PYTHON_VERSION}/python-{PYTHON_VERSION}-embed-amd64.zip"

# Project paths
SCRIPT_DIR = Path(__file__).parent.resolve()
PROJECT_DIR = SCRIPT_DIR
PYTHON_MANAGER_DIR = PROJECT_DIR / "python-manager"

# Output
BUILD_DIR = PROJECT_DIR / "_build"
PORTABLE_DIR = BUILD_DIR / "Plagin-Farm-X-Portable"
OUTPUT_ZIP = PROJECT_DIR / f"Plagin-Farm-X-Portable_{datetime.now().strftime('%Y%m%d_%H%M%S')}.zip"

# AdsPower default paths
ADSPOWER_PATHS = [
    Path(os.environ.get("LOCALAPPDATA", "")) / "AdsPower Global",
    Path(os.environ.get("APPDATA", "")) / "AdsPower Global", 
    Path("C:/AdsPower Global"),
    Path(os.environ.get("USERPROFILE", "")) / "AdsPower Global",
]

# Files/folders to exclude from project copy
EXCLUDE_PATTERNS = [
    "__pycache__",
    "*.pyc",
    "*.pyo",
    ".git",
    ".gitignore",
    ".vscode",
    "_build",
    "*.zip",
    "venv",
    ".env",
    "node_modules",
    "build_portable.py",  # Don't include this script
]

# Required pip packages (from requirements.txt + extras)
REQUIRED_PACKAGES = [
    "fastapi",
    "uvicorn[standard]",
    "python-telegram-bot",
    "aiohttp",
    "websockets",
    "requests",
    "selenium",
    "pydantic",
    "python-multipart",
]


def print_header(text: str):
    """Print formatted header"""
    print("\n" + "=" * 60)
    print(f"  {text}")
    print("=" * 60)


def print_step(text: str):
    """Print step info"""
    print(f"\n▶ {text}")


def print_ok(text: str):
    """Print success message"""
    print(f"  ✅ {text}")


def print_warn(text: str):
    """Print warning"""
    print(f"  ⚠️ {text}")


def print_error(text: str):
    """Print error"""
    print(f"  ❌ {text}")


class ProgressBar:
    """Animated progress bar for console"""
    
    def __init__(self, total: int, prefix: str = "", width: int = 40):
        self.total = total
        self.current = 0
        self.prefix = prefix
        self.width = width
        self.start_time = time.time()
        self._lock = threading.Lock()
    
    def update(self, amount: int = 1):
        """Update progress by amount"""
        with self._lock:
            self.current += amount
            self._render()
    
    def set(self, value: int):
        """Set progress to specific value"""
        with self._lock:
            self.current = value
            self._render()
    
    def _render(self):
        """Render progress bar"""
        if self.total == 0:
            pct = 100
        else:
            pct = min(100, int((self.current / self.total) * 100))
        
        filled = int(self.width * pct / 100)
        bar = "█" * filled + "░" * (self.width - filled)
        
        # Calculate speed and ETA
        elapsed = time.time() - self.start_time
        if elapsed > 0 and self.current > 0:
            speed = self.current / elapsed
            remaining = self.total - self.current
            eta = remaining / speed if speed > 0 else 0
            eta_str = f" ETA: {int(eta)}s" if eta < 3600 else f" ETA: {int(eta/60)}m"
        else:
            eta_str = ""
        
        # Format size
        size_str = self._format_size(self.current)
        total_str = self._format_size(self.total)
        
        print(f"\r  {self.prefix} [{bar}] {pct}% ({size_str}/{total_str}){eta_str}    ", end="", flush=True)
    
    def _format_size(self, size: int) -> str:
        """Format bytes to human readable"""
        for unit in ['B', 'KB', 'MB', 'GB']:
            if size < 1024:
                return f"{size:.1f}{unit}"
            size /= 1024
        return f"{size:.1f}TB"
    
    def finish(self):
        """Complete progress bar"""
        self.current = self.total
        self._render()
        print()  # New line


def get_dir_size(path: Path) -> int:
    """Get total size of directory"""
    total = 0
    try:
        for item in path.rglob("*"):
            if item.is_file():
                try:
                    total += item.stat().st_size
                except:
                    pass
    except:
        pass
    return total


def copy_with_progress(src: Path, dst: Path, progress: ProgressBar):
    """Copy file with progress update"""
    try:
        shutil.copy2(src, dst)
        progress.update(src.stat().st_size)
    except Exception as e:
        pass  # Skip errors silently


def clean_build_dir():
    """Clean previous build"""
    print_step("Cleaning previous build...")
    if BUILD_DIR.exists():
        shutil.rmtree(BUILD_DIR)
    BUILD_DIR.mkdir(parents=True)
    PORTABLE_DIR.mkdir(parents=True)
    print_ok("Build directory cleaned")


def download_python_embedded():
    """Download Python embedded"""
    print_step(f"Downloading Python {PYTHON_VERSION} embedded...")
    
    python_dir = PORTABLE_DIR / "python"
    python_dir.mkdir(parents=True, exist_ok=True)
    
    zip_path = BUILD_DIR / "python_embed.zip"
    
    # Download
    print(f"  Downloading from {PYTHON_EMBED_URL}...")
    try:
        urllib.request.urlretrieve(PYTHON_EMBED_URL, zip_path)
    except Exception as e:
        print_error(f"Failed to download: {e}")
        print_warn("Trying alternative method...")
        subprocess.run([
            "curl", "-L", "-o", str(zip_path), PYTHON_EMBED_URL
        ], check=True)
    
    # Extract
    print("  Extracting...")
    with zipfile.ZipFile(zip_path, 'r') as zf:
        zf.extractall(python_dir)
    
    # Enable pip in embedded Python
    # Modify pythonXX._pth to allow pip
    pth_files = list(python_dir.glob("python*._pth"))
    for pth_file in pth_files:
        content = pth_file.read_text()
        # Uncomment import site
        content = content.replace("#import site", "import site")
        # Add Lib\site-packages
        if "Lib\\site-packages" not in content:
            content += "\nLib\\site-packages\n"
        pth_file.write_text(content)
    
    print_ok(f"Python {PYTHON_VERSION} embedded downloaded")
    return python_dir


def install_pip(python_dir: Path):
    """Install pip in embedded Python"""
    print_step("Installing pip...")
    
    python_exe = python_dir / "python.exe"
    
    # Download get-pip.py
    getpip_path = BUILD_DIR / "get-pip.py"
    urllib.request.urlretrieve(
        "https://bootstrap.pypa.io/get-pip.py",
        getpip_path
    )
    
    # Install pip
    subprocess.run([
        str(python_exe), str(getpip_path),
        "--no-warn-script-location"
    ], check=True, cwd=str(python_dir))
    
    print_ok("pip installed")


def install_packages(python_dir: Path):
    """Install required packages"""
    print_step("Installing required packages...")
    
    python_exe = python_dir / "python.exe"
    
    for package in REQUIRED_PACKAGES:
        print(f"  Installing {package}...")
        try:
            subprocess.run([
                str(python_exe), "-m", "pip", "install",
                package,
                "--no-warn-script-location",
                "--disable-pip-version-check",
                "-q"
            ], check=True)
            print_ok(f"{package} installed")
        except subprocess.CalledProcessError as e:
            print_warn(f"Failed to install {package}: {e}")
    
    print_ok("All packages installed")


def should_exclude(path: Path, base: Path) -> bool:
    """Check if path should be excluded"""
    rel_path = str(path.relative_to(base))
    name = path.name
    
    for pattern in EXCLUDE_PATTERNS:
        if pattern.startswith("*"):
            if name.endswith(pattern[1:]):
                return True
        elif pattern in rel_path or name == pattern:
            return True
    
    return False


def copy_project_files():
    """Copy project files"""
    print_step("Copying project files...")
    
    project_dest = PORTABLE_DIR / "project"
    project_dest.mkdir(parents=True, exist_ok=True)
    
    copied = 0
    for item in PROJECT_DIR.iterdir():
        if should_exclude(item, PROJECT_DIR):
            continue
        
        dest = project_dest / item.name
        
        if item.is_dir():
            shutil.copytree(
                item, dest,
                ignore=shutil.ignore_patterns(*EXCLUDE_PATTERNS)
            )
            copied += 1
        else:
            shutil.copy2(item, dest)
            copied += 1
    
    print_ok(f"Copied {copied} items")
    return project_dest


def find_adspower_dir() -> Path:
    """Find AdsPower data directory"""
    print_step("Looking for AdsPower data...")
    
    for path in ADSPOWER_PATHS:
        if path.exists():
            print_ok(f"Found AdsPower at: {path}")
            return path
    
    # Try to find from running process or registry
    try:
        import winreg
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\AdsPower Global"
        )
        install_path = winreg.QueryValueEx(key, "InstallPath")[0]
        winreg.CloseKey(key)
        path = Path(install_path)
        if path.exists():
            print_ok(f"Found AdsPower from registry: {path}")
            return path
    except:
        pass
    
    # Manual input
    print_warn("AdsPower directory not found automatically")
    user_path = input("  Enter AdsPower data path (or press Enter to skip): ").strip()
    if user_path and Path(user_path).exists():
        return Path(user_path)
    
    return None


def copy_adspower_data(adspower_dir: Path):
    """Copy AdsPower cache and profiles with progress bar and compression"""
    print_step("Processing AdsPower data...")
    
    if not adspower_dir:
        print_warn("Skipping AdsPower data (not found)")
        return
    
    # Create compressed archive for AdsPower data
    ads_archive = PORTABLE_DIR / "adspower_data.zip"
    
    # Important folders to copy (prioritized)
    important_folders = [
        "cache",           # Browser cache
        "caches",          # More cache  
        "compresscache",   # Compressed cache
        "user_data",       # User profiles data
        "profiles",        # Profile data
        "data",            # General data
        "Local Storage",   # Local storage
        "IndexedDB",       # IndexedDB
        "Cookies",         # Cookies
        "databases",       # Databases
        "sync_data",       # Sync data
        "extensions",      # Extensions
    ]
    
    # First, calculate total size for progress bar
    print("  Calculating size...")
    total_size = 0
    files_to_copy = []
    
    for folder_name in important_folders:
        src = adspower_dir / folder_name
        if src.exists() and src.is_dir():
            for file_path in src.rglob("*"):
                if file_path.is_file():
                    try:
                        size = file_path.stat().st_size
                        total_size += size
                        files_to_copy.append((file_path, folder_name))
                    except:
                        pass
    
    # Add JSON config files
    for json_file in adspower_dir.glob("*.json"):
        if json_file.is_file():
            try:
                total_size += json_file.stat().st_size
                files_to_copy.append((json_file, ""))
            except:
                pass
    
    if total_size == 0:
        print_warn("No AdsPower data found to copy")
        return
    
    total_mb = total_size / (1024 * 1024)
    total_gb = total_size / (1024 * 1024 * 1024)
    
    if total_gb >= 1:
        print(f"  Total size: {total_gb:.2f} GB ({len(files_to_copy)} files)")
    else:
        print(f"  Total size: {total_mb:.1f} MB ({len(files_to_copy)} files)")
    
    print("  Creating compressed archive (this will take a while)...")
    print("  Using maximum compression to reduce size...")
    
    # Create progress bar
    progress = ProgressBar(total_size, prefix="📦 Compressing")
    
    # Create ZIP with maximum compression
    try:
        import lzma
        compression = zipfile.ZIP_LZMA  # Best compression
        comp_name = "LZMA"
    except:
        compression = zipfile.ZIP_DEFLATED  # Fallback
        comp_name = "DEFLATE"
    
    print(f"  Compression: {comp_name}")
    
    processed_size = 0
    skipped = 0
    
    with zipfile.ZipFile(ads_archive, 'w', compression, compresslevel=9) as zf:
        for file_path, base_folder in files_to_copy:
            try:
                # Calculate relative path
                if base_folder:
                    rel_path = base_folder + "/" + str(file_path.relative_to(adspower_dir / base_folder))
                else:
                    rel_path = file_path.name
                
                # Add to archive
                zf.write(file_path, rel_path)
                
                # Update progress
                file_size = file_path.stat().st_size
                processed_size += file_size
                progress.set(processed_size)
                
            except Exception as e:
                skipped += 1
                continue
    
    progress.finish()
    
    # Save original path for restore
    meta_file = PORTABLE_DIR / "adspower_meta.json"
    meta_file.write_text(json.dumps({
        "original_path": str(adspower_dir),
        "total_files": len(files_to_copy),
        "skipped_files": skipped,
        "original_size": total_size,
        "compressed_size": ads_archive.stat().st_size,
        "compression": comp_name
    }, indent=2))
    
    # Calculate compression ratio
    compressed_size = ads_archive.stat().st_size
    compressed_mb = compressed_size / (1024 * 1024)
    ratio = (1 - compressed_size / total_size) * 100 if total_size > 0 else 0
    
    print_ok(f"AdsPower data compressed!")
    print(f"     Original: {total_mb:.1f} MB")
    print(f"     Compressed: {compressed_mb:.1f} MB")
    print(f"     Saved: {ratio:.1f}%")
    if skipped > 0:
        print_warn(f"Skipped {skipped} files (in use or inaccessible)")


def create_launcher_scripts():
    """Create launcher scripts"""
    print_step("Creating launcher scripts...")
    
    # Main launcher batch file
    launcher_bat = PORTABLE_DIR / "START.bat"
    launcher_bat.write_text('''@echo off
title Plagin-Farm-X Portable
cd /d "%~dp0"

echo ========================================
echo   Plagin-Farm-X Portable Launcher
echo ========================================
echo.

REM Check if first run (need to restore AdsPower data)
if exist "adspower_data.zip" (
    if not exist "_adspower_restored" (
        echo [!] First run detected - AdsPower data archive found
        echo.
        python\\python.exe restore_adspower.py
        echo. > _adspower_restored
    )
)

echo [*] Starting Plagin-Farm-X...
echo.

cd project\\python-manager
..\\..\\python\\python.exe main.py

echo.
echo [*] Program closed.
pause
''', encoding='utf-8')
    
    # AdsPower restore script - handles ZIP archive extraction
    restore_script = PORTABLE_DIR / "restore_adspower.py"
    restore_script.write_text('''#!/usr/bin/env python3
"""Restore AdsPower data from portable package (ZIP archive)"""
import os
import sys
import json
import zipfile
import time
from pathlib import Path

SCRIPT_DIR = Path(__file__).parent.resolve()
ADS_ARCHIVE = SCRIPT_DIR / "adspower_data.zip"
ADS_META = SCRIPT_DIR / "adspower_meta.json"


class ProgressBar:
    """Progress bar for extraction"""
    def __init__(self, total, prefix='Progress'):
        self.total = total
        self.current = 0
        self.prefix = prefix
        self.start_time = time.time()
        
    def update(self, current=None):
        if current is not None:
            self.current = current
        else:
            self.current += 1
            
        elapsed = time.time() - self.start_time
        if elapsed > 0:
            speed = self.current / elapsed
            speed_str = f"{speed:.0f} files/s"
        else:
            speed_str = "..."
            
        pct = min(100, (self.current / self.total * 100)) if self.total > 0 else 0
        filled = int(pct // 5)
        bar = "█" * filled + "░" * (20 - filled)
        
        print(f"\\r  [{bar}] {pct:5.1f}% ({self.current}/{self.total}) - {speed_str}   ", end='', flush=True)
        
    def finish(self):
        self.update(self.total)
        print()


def main():
    print()
    print("=" * 50)
    print("  AdsPower Data Restore")
    print("=" * 50)
    print()
    
    if not ADS_ARCHIVE.exists():
        print("[!] No AdsPower archive found (adspower_data.zip)")
        print("    This package was built without AdsPower data.")
        return
    
    # Read metadata
    original_path = None
    if ADS_META.exists():
        try:
            meta = json.loads(ADS_META.read_text())
            original_path = Path(meta.get("original_path", ""))
            total_files = meta.get("total_files", 0)
            original_size = meta.get("original_size", 0) / (1024 * 1024)
            compressed_size = meta.get("compressed_size", 0) / (1024 * 1024)
            
            print(f"[*] Archive info:")
            print(f"    Files: {total_files}")
            print(f"    Original size: {original_size:.1f} MB")
            print(f"    Compressed: {compressed_size:.1f} MB")
            print()
        except:
            pass
    
    # Determine restore path
    if not original_path or not original_path.parts:
        original_path = Path(os.environ.get("LOCALAPPDATA", "")) / "AdsPower Global"
    
    print(f"[*] Restore location: {original_path}")
    print()
    
    # Ask for confirmation
    response = input("    Restore AdsPower data? [Y/n]: ").strip().lower()
    if response and response != 'y' and response != 'yes':
        print("    Cancelled.")
        return
    
    print()
    print("[*] Extracting archive...")
    
    # Create target directory
    original_path.mkdir(parents=True, exist_ok=True)
    
    # Extract with progress
    try:
        with zipfile.ZipFile(ADS_ARCHIVE, 'r') as zf:
            members = zf.namelist()
            progress = ProgressBar(len(members), "Extracting")
            
            for member in members:
                try:
                    # Extract to original path
                    zf.extract(member, original_path)
                except Exception as e:
                    pass  # Skip locked files
                progress.update()
            
            progress.finish()
        
        print()
        print("[OK] AdsPower data restored successfully!")
        print()
        print("    IMPORTANT: Restart AdsPower for changes to take effect.")
        print()
        
    except Exception as e:
        print(f"\\n[ERROR] Failed to extract: {e}")
        return

if __name__ == "__main__":
    main()
    input("Press Enter to continue...")
''', encoding='utf-8')
    
    # Manual restore batch file
    restore_bat = PORTABLE_DIR / "RESTORE_ADSPOWER.bat"
    restore_bat.write_text('''@echo off
title Restore AdsPower Data
cd /d "%~dp0"

echo ========================================
echo   AdsPower Data Restore Tool
echo ========================================
echo.

if not exist "adspower_data.zip" (
    echo [!] No AdsPower archive found.
    echo     File "adspower_data.zip" not present.
    pause
    exit /b
)

python\\python.exe restore_adspower.py
pause
''', encoding='utf-8')
    
    # Quick start without AdsPower restore
    quick_start = PORTABLE_DIR / "START_NO_RESTORE.bat"
    quick_start.write_text('''@echo off
title Plagin-Farm-X Portable
cd /d "%~dp0"

echo [*] Starting Plagin-Farm-X (without AdsPower restore)...
cd project\\python-manager
..\\..\\python\\python.exe main.py
pause
''', encoding='utf-8')
    
    # Create README
    readme = PORTABLE_DIR / "README.txt"
    readme.write_text('''
╔════════════════════════════════════════════════════════════╗
║           PLAGIN-FARM-X PORTABLE                           ║
╠════════════════════════════════════════════════════════════╣
║                                                            ║
║  Це повністю портабельна версія Plagin-Farm-X.             ║
║  Не потребує встановлення Python чи інших програм!         ║
║                                                            ║
╠════════════════════════════════════════════════════════════╣
║  ЯК ВИКОРИСТОВУВАТИ:                                       ║
║                                                            ║
║  1. Розпакуйте архів в будь-яку папку                      ║
║                                                            ║
║  2. Запустіть START.bat                                    ║
║     - При першому запуску автоматично відновить            ║
║       дані AdsPower (профілі, куки, тощо)                  ║
║                                                            ║
║  3. Готово! Програма працює.                               ║
║                                                            ║
╠════════════════════════════════════════════════════════════╣
║  ФАЙЛИ:                                                    ║
║                                                            ║
║  START.bat          - Головний запуск (з відновленням)     ║
║  START_NO_RESTORE   - Запуск без відновлення AdsPower      ║
║  restore_adspower   - Ручне відновлення даних AdsPower     ║
║                                                            ║
║  /python            - Вбудований Python (не чіпати!)       ║
║  /project           - Код проекту                          ║
║  /adspower_data     - Кеш та профілі AdsPower              ║
║                                                            ║
╠════════════════════════════════════════════════════════════╣
║  ВИМОГИ:                                                   ║
║                                                            ║
║  - Windows 10/11 (64-bit)                                  ║
║  - AdsPower має бути встановлений                          ║
║  - Достатньо місця на диску                                ║
║                                                            ║
╚════════════════════════════════════════════════════════════╝
''', encoding='utf-8')
    
    print_ok("Launcher scripts created")


def create_zip_archive():
    """Create final ZIP archive"""
    print_step(f"Creating ZIP archive: {OUTPUT_ZIP.name}...")
    
    with zipfile.ZipFile(OUTPUT_ZIP, 'w', zipfile.ZIP_DEFLATED) as zf:
        for file_path in PORTABLE_DIR.rglob("*"):
            if file_path.is_file():
                arc_name = file_path.relative_to(PORTABLE_DIR)
                zf.write(file_path, arc_name)
                
    size_mb = OUTPUT_ZIP.stat().st_size / (1024 * 1024)
    print_ok(f"Archive created: {OUTPUT_ZIP.name} ({size_mb:.1f} MB)")


def cleanup():
    """Clean up build directory"""
    print_step("Cleaning up...")
    try:
        shutil.rmtree(BUILD_DIR)
        print_ok("Build directory cleaned")
    except:
        print_warn("Could not clean build directory")


def main():
    print_header("PLAGIN-FARM-X PORTABLE BUILDER")
    print(f"  Project: {PROJECT_DIR}")
    print(f"  Output:  {OUTPUT_ZIP}")
    
    try:
        # Step 1: Clean
        clean_build_dir()
        
        # Step 2: Download Python
        python_dir = download_python_embedded()
        
        # Step 3: Install pip
        install_pip(python_dir)
        
        # Step 4: Install packages
        install_packages(python_dir)
        
        # Step 5: Copy project
        copy_project_files()
        
        # Step 6: Find and copy AdsPower
        adspower_dir = find_adspower_dir()
        copy_adspower_data(adspower_dir)
        
        # Step 7: Create launchers
        create_launcher_scripts()
        
        # Step 8: Create ZIP
        create_zip_archive()
        
        # Step 9: Cleanup
        cleanup()
        
        print_header("BUILD COMPLETE!")
        print(f"\n  📦 Output: {OUTPUT_ZIP}")
        print(f"  📊 Size: {OUTPUT_ZIP.stat().st_size / (1024*1024):.1f} MB")
        print("\n  Тепер можна перенести архів на інший ПК!")
        print("  Розпакувати і запустити START.bat")
        
    except KeyboardInterrupt:
        print("\n\nBuild cancelled.")
        sys.exit(1)
    except Exception as e:
        print_error(f"Build failed: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
