"""Backup manager module — create and restore backups with checksums and versioning."""

import json
import os
import shutil
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

from rich.console import Console
from rich.progress import BarColumn, Progress, TextColumn, TimeRemainingColumn

from recovery_agent.modules.integrity import _hash_file, DEFAULT_ALGO

console = Console()

MANIFEST_NAME = "backup_manifest.json"


@dataclass
class BackupEntry:
    source_path: str
    backup_path: str
    size: int
    checksum: str


@dataclass
class BackupResult:
    backup_dir: str
    source_dir: str
    timestamp: str
    entries: List[BackupEntry] = field(default_factory=list)
    total_files: int = 0
    total_size: int = 0
    backup_time: float = 0.0


@dataclass
class RestoreResult:
    backup_dir: str
    restore_dir: str
    restored: int = 0
    skipped: int = 0
    failed: int = 0
    errors: List[str] = field(default_factory=list)
    restore_time: float = 0.0


def create_backup(
    source_dir: str,
    backup_dir: str,
    extensions: Optional[List[str]] = None,
    exclude_dirs: Optional[List[str]] = None,
) -> BackupResult:
    """Create a versioned backup of a directory.

    Backups are stored in timestamped subdirectories with a manifest file
    containing checksums for each file.
    """
    console.print(f"[cyan]Creating backup of: {source_dir}[/cyan]")
    start = time.time()

    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")
    versioned_dir = os.path.join(backup_dir, f"backup_{timestamp}")
    files_dir = os.path.join(versioned_dir, "files")
    os.makedirs(files_dir, exist_ok=True)

    ext_filter = None
    if extensions:
        ext_filter = {e.lower().lstrip(".") for e in extensions}

    exclude = set(exclude_dirs or [])

    result = BackupResult(
        backup_dir=versioned_dir,
        source_dir=source_dir,
        timestamp=timestamp,
    )

    # Collect files to back up
    files_to_backup = []
    for root, dirs, files in os.walk(source_dir):
        # Filter excluded directories
        dirs[:] = [d for d in dirs if d not in exclude]
        for fname in files:
            if ext_filter:
                ext = os.path.splitext(fname)[1].lower().lstrip(".")
                if ext not in ext_filter:
                    continue
            files_to_backup.append(os.path.join(root, fname))

    console.print(f"[dim]Backing up {len(files_to_backup)} files...[/dim]")

    with Progress(
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TextColumn("{task.percentage:>3.0f}%"),
        TimeRemainingColumn(),
        console=console,
    ) as progress:
        task = progress.add_task("Copying files...", total=len(files_to_backup))
        for src_path in files_to_backup:
            try:
                # Preserve directory structure
                rel_path = os.path.relpath(src_path, source_dir)
                dst_path = os.path.join(files_dir, rel_path)
                os.makedirs(os.path.dirname(dst_path), exist_ok=True)

                shutil.copy2(src_path, dst_path)

                checksum = _hash_file(dst_path) or ""
                size = os.path.getsize(dst_path)

                result.entries.append(BackupEntry(
                    source_path=src_path,
                    backup_path=dst_path,
                    size=size,
                    checksum=checksum,
                ))
                result.total_size += size
            except (OSError, PermissionError) as e:
                console.print(f"[yellow]Skipped: {src_path} ({e})[/yellow]")

            progress.advance(task)

    result.total_files = len(result.entries)
    result.backup_time = time.time() - start

    # Write manifest
    _write_manifest(result)

    console.print(f"  [green]Backed up {result.total_files} files "
                  f"({_human_size(result.total_size)}) to {versioned_dir}[/green]")
    return result


def _write_manifest(result: BackupResult) -> None:
    """Write a backup manifest JSON file."""
    manifest = {
        "source_dir": result.source_dir,
        "backup_dir": result.backup_dir,
        "timestamp": result.timestamp,
        "total_files": result.total_files,
        "total_size": result.total_size,
        "algorithm": DEFAULT_ALGO,
        "files": [
            {
                "source_path": e.source_path,
                "backup_path": e.backup_path,
                "size": e.size,
                "checksum": e.checksum,
            }
            for e in result.entries
        ],
    }
    manifest_path = os.path.join(result.backup_dir, MANIFEST_NAME)
    Path(manifest_path).write_text(json.dumps(manifest, indent=2))


def list_backups(backup_dir: str) -> List[dict]:
    """List all available backup versions in a backup directory."""
    backups = []
    if not os.path.isdir(backup_dir):
        return backups

    for entry in sorted(os.listdir(backup_dir)):
        full_path = os.path.join(backup_dir, entry)
        manifest_path = os.path.join(full_path, MANIFEST_NAME)
        if os.path.isdir(full_path) and os.path.isfile(manifest_path):
            try:
                data = json.loads(Path(manifest_path).read_text())
                backups.append({
                    "name": entry,
                    "path": full_path,
                    "timestamp": data.get("timestamp", ""),
                    "source_dir": data.get("source_dir", ""),
                    "total_files": data.get("total_files", 0),
                    "total_size": data.get("total_size", 0),
                })
            except (json.JSONDecodeError, OSError):
                pass
    return backups


def restore_backup(
    backup_dir: str,
    restore_dir: str,
    verify: bool = True,
) -> RestoreResult:
    """Restore files from a backup to a target directory."""
    console.print(f"[cyan]Restoring backup from: {backup_dir}[/cyan]")
    start = time.time()

    manifest_path = os.path.join(backup_dir, MANIFEST_NAME)
    if not os.path.isfile(manifest_path):
        console.print("[red]No manifest found in backup directory.[/red]")
        return RestoreResult(backup_dir=backup_dir, restore_dir=restore_dir)

    data = json.loads(Path(manifest_path).read_text())
    files = data.get("files", [])
    algorithm = data.get("algorithm", DEFAULT_ALGO)
    source_dir = data.get("source_dir", "")

    result = RestoreResult(backup_dir=backup_dir, restore_dir=restore_dir)
    os.makedirs(restore_dir, exist_ok=True)

    with Progress(
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TextColumn("{task.percentage:>3.0f}%"),
        TimeRemainingColumn(),
        console=console,
    ) as progress:
        task = progress.add_task("Restoring...", total=len(files))
        for entry in files:
            backup_path = entry["backup_path"]
            # Reconstruct relative path
            files_dir = os.path.join(backup_dir, "files")
            if backup_path.startswith(files_dir):
                rel_path = os.path.relpath(backup_path, files_dir)
            else:
                rel_path = os.path.basename(backup_path)

            dst_path = os.path.join(restore_dir, rel_path)

            try:
                if not os.path.isfile(backup_path):
                    result.failed += 1
                    result.errors.append(f"Missing: {backup_path}")
                    progress.advance(task)
                    continue

                os.makedirs(os.path.dirname(dst_path), exist_ok=True)
                shutil.copy2(backup_path, dst_path)

                if verify:
                    expected = entry.get("checksum", "")
                    actual = _hash_file(dst_path, algorithm) or ""
                    if expected and actual != expected:
                        result.failed += 1
                        result.errors.append(f"Checksum mismatch: {dst_path}")
                        progress.advance(task)
                        continue

                result.restored += 1
            except (OSError, PermissionError) as e:
                result.failed += 1
                result.errors.append(f"{dst_path}: {e}")

            progress.advance(task)

    result.restore_time = time.time() - start
    console.print(f"  [green]Restored {result.restored} files[/green]"
                  + (f", [red]{result.failed} failed[/red]" if result.failed else ""))
    return result


def _human_size(size: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024:
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} TB"
