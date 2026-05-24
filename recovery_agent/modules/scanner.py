"""File scanner module — find deleted/recoverable files across filesystem locations."""

import os
import platform
import stat
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional

from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn

console = Console()


@dataclass
class FileInfo:
    path: str
    name: str
    size: int  # bytes
    modified: float  # timestamp
    created: float  # timestamp
    file_type: str  # extension or "unknown"
    source: str  # "trash", "temp", "filesystem", "recent"
    is_partial: bool = False


@dataclass
class ScanResult:
    scan_path: str
    files: List[FileInfo] = field(default_factory=list)
    total_found: int = 0
    total_size: int = 0  # bytes
    scan_time: float = 0.0


def _get_trash_paths() -> List[str]:
    """Get platform-specific trash/recycle bin paths."""
    system = platform.system()
    paths = []
    home = str(Path.home())

    if system == "Darwin":  # macOS
        paths.append(os.path.join(home, ".Trash"))
        # Also check volume trashes
        volumes_dir = "/Volumes"
        if os.path.isdir(volumes_dir):
            for vol in os.listdir(volumes_dir):
                trash = os.path.join(volumes_dir, vol, ".Trashes")
                if os.path.isdir(trash):
                    paths.append(trash)
    elif system == "Linux":
        xdg_data = os.environ.get("XDG_DATA_HOME", os.path.join(home, ".local", "share"))
        trash_dir = os.path.join(xdg_data, "Trash")
        if os.path.isdir(trash_dir):
            paths.append(os.path.join(trash_dir, "files"))
            paths.append(os.path.join(trash_dir, "info"))
    elif system == "Windows":
        # Windows Recycle Bin is per-drive at $Recycle.Bin
        for drive_letter in "CDEFGHIJ":
            rb = f"{drive_letter}:\\$Recycle.Bin"
            if os.path.isdir(rb):
                paths.append(rb)

    return [p for p in paths if os.path.isdir(p)]


def _get_temp_paths() -> List[str]:
    """Get common temporary file directories."""
    import tempfile

    paths = [tempfile.gettempdir()]
    home = str(Path.home())

    system = platform.system()
    if system == "Darwin":
        paths.extend([
            os.path.join(home, "Library", "Caches"),
            "/private/var/folders",
        ])
    elif system == "Linux":
        paths.extend(["/tmp", "/var/tmp"])

    return [p for p in paths if os.path.isdir(p)]


def _file_info(path: str, source: str) -> Optional[FileInfo]:
    """Build a FileInfo from a filesystem path."""
    try:
        st = os.stat(path)
        if not stat.S_ISREG(st.st_mode):
            return None
        name = os.path.basename(path)
        ext = os.path.splitext(name)[1].lower() or "unknown"
        return FileInfo(
            path=path,
            name=name,
            size=st.st_size,
            modified=st.st_mtime,
            created=getattr(st, "st_birthtime", st.st_ctime),
            file_type=ext,
            source=source,
        )
    except (OSError, PermissionError):
        return None


def scan_trash() -> List[FileInfo]:
    """Scan trash/recycle bin directories for recoverable files."""
    console.print("[dim]Scanning trash directories...[/dim]")
    results = []
    for trash_path in _get_trash_paths():
        try:
            for root, _dirs, files in os.walk(trash_path):
                for fname in files:
                    fpath = os.path.join(root, fname)
                    info = _file_info(fpath, "trash")
                    if info:
                        results.append(info)
        except PermissionError:
            pass
    console.print(f"  [green]Found {len(results)} files in trash[/green]")
    return results


def scan_temp() -> List[FileInfo]:
    """Scan temp directories for recoverable files."""
    console.print("[dim]Scanning temporary directories...[/dim]")
    results = []
    for temp_path in _get_temp_paths():
        try:
            for root, _dirs, files in os.walk(temp_path):
                for fname in files:
                    fpath = os.path.join(root, fname)
                    info = _file_info(fpath, "temp")
                    if info:
                        results.append(info)
        except PermissionError:
            pass
    console.print(f"  [green]Found {len(results)} files in temp directories[/green]")
    return results


def scan_recent(directory: str, hours: int = 24) -> List[FileInfo]:
    """Find recently deleted or modified files within a time window."""
    console.print(f"[dim]Scanning for recently modified files (last {hours}h)...[/dim]")
    cutoff = time.time() - (hours * 3600)
    results = []
    try:
        for root, _dirs, files in os.walk(directory):
            for fname in files:
                fpath = os.path.join(root, fname)
                info = _file_info(fpath, "recent")
                if info and info.modified >= cutoff:
                    results.append(info)
    except PermissionError:
        pass
    console.print(f"  [green]Found {len(results)} recently modified files[/green]")
    return results


def scan_by_type(directory: str, extensions: List[str], max_depth: int = 10) -> List[FileInfo]:
    """Scan for specific file types in a directory tree."""
    console.print(f"[dim]Scanning for file types: {', '.join(extensions)}...[/dim]")
    results = []
    ext_set = {e.lower().lstrip(".") for e in extensions}

    def _walk_limited(path: str, depth: int) -> None:
        if depth > max_depth:
            return
        try:
            for entry in os.scandir(path):
                if entry.is_file(follow_symlinks=False):
                    ext = os.path.splitext(entry.name)[1].lower().lstrip(".")
                    if ext in ext_set:
                        info = _file_info(entry.path, "filesystem")
                        if info:
                            results.append(info)
                elif entry.is_dir(follow_symlinks=False):
                    _walk_limited(entry.path, depth + 1)
        except PermissionError:
            pass

    _walk_limited(directory, 0)
    console.print(f"  [green]Found {len(results)} matching files[/green]")
    return results


def scan(
    path: str = ".",
    do_trash: bool = True,
    do_temp: bool = True,
    do_recent: bool = True,
    recent_hours: int = 24,
    extensions: Optional[List[str]] = None,
) -> ScanResult:
    """Run a comprehensive file scan."""
    console.print(f"[cyan]Scanning for recoverable files...[/cyan]")
    start = time.time()
    all_files: List[FileInfo] = []

    if do_trash:
        all_files.extend(scan_trash())

    if do_temp:
        all_files.extend(scan_temp())

    if do_recent:
        all_files.extend(scan_recent(path, recent_hours))

    if extensions:
        all_files.extend(scan_by_type(path, extensions))

    elapsed = time.time() - start
    total_size = sum(f.size for f in all_files)

    result = ScanResult(
        scan_path=path,
        files=all_files,
        total_found=len(all_files),
        total_size=total_size,
        scan_time=elapsed,
    )
    return result
