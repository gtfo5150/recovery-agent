"""Integrity checker module — checksums, corruption detection, file validation."""

import hashlib
import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

from rich.console import Console
from rich.progress import BarColumn, Progress, TextColumn, TimeRemainingColumn

console = Console()

HASH_ALGORITHMS = ("sha256", "md5", "sha1")
DEFAULT_ALGO = "sha256"


@dataclass
class FileChecksum:
    path: str
    name: str
    size: int
    checksum: str
    algorithm: str


@dataclass
class IntegrityIssue:
    path: str
    issue_type: str  # "missing", "modified", "corrupted", "size_zero", "permission_error"
    details: str = ""
    expected: str = ""
    actual: str = ""


@dataclass
class CheckResult:
    base_path: str
    files_checked: int = 0
    files_ok: int = 0
    issues: List[IntegrityIssue] = field(default_factory=list)
    check_time: float = 0.0


@dataclass
class ManifestResult:
    base_path: str
    checksums: List[FileChecksum] = field(default_factory=list)
    total_files: int = 0
    total_size: int = 0
    algorithm: str = DEFAULT_ALGO


def _hash_file(path: str, algorithm: str = DEFAULT_ALGO, buf_size: int = 65536) -> Optional[str]:
    """Compute the hash of a file."""
    try:
        h = hashlib.new(algorithm)
        with open(path, "rb") as f:
            while True:
                data = f.read(buf_size)
                if not data:
                    break
                h.update(data)
        return h.hexdigest()
    except (OSError, PermissionError):
        return None


def generate_manifest(
    directory: str,
    algorithm: str = DEFAULT_ALGO,
    extensions: Optional[List[str]] = None,
) -> ManifestResult:
    """Generate checksums for all files in a directory."""
    console.print(f"[cyan]Generating {algorithm} manifest for: {directory}[/cyan]")
    start = time.time()

    ext_filter = None
    if extensions:
        ext_filter = {e.lower().lstrip(".") for e in extensions}

    result = ManifestResult(base_path=directory, algorithm=algorithm)
    files_to_hash = []

    for root, _dirs, files in os.walk(directory):
        for fname in files:
            if ext_filter:
                ext = os.path.splitext(fname)[1].lower().lstrip(".")
                if ext not in ext_filter:
                    continue
            files_to_hash.append(os.path.join(root, fname))

    with Progress(
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TextColumn("{task.percentage:>3.0f}%"),
        TimeRemainingColumn(),
        console=console,
    ) as progress:
        task = progress.add_task("Hashing files...", total=len(files_to_hash))
        for fpath in files_to_hash:
            checksum = _hash_file(fpath, algorithm)
            if checksum:
                try:
                    size = os.path.getsize(fpath)
                except OSError:
                    size = 0
                result.checksums.append(FileChecksum(
                    path=fpath,
                    name=os.path.basename(fpath),
                    size=size,
                    checksum=checksum,
                    algorithm=algorithm,
                ))
                result.total_size += size
            progress.advance(task)

    result.total_files = len(result.checksums)
    elapsed = time.time() - start
    console.print(f"  [green]Generated checksums for {result.total_files} files[/green]")
    return result


def save_manifest(manifest: ManifestResult, output_path: str) -> str:
    """Save a manifest to a JSON file."""
    data = {
        "base_path": manifest.base_path,
        "algorithm": manifest.algorithm,
        "total_files": manifest.total_files,
        "total_size": manifest.total_size,
        "files": [
            {
                "path": cs.path,
                "name": cs.name,
                "size": cs.size,
                "checksum": cs.checksum,
            }
            for cs in manifest.checksums
        ],
    }
    Path(output_path).write_text(json.dumps(data, indent=2))
    console.print(f"[green]Manifest saved to: {output_path}[/green]")
    return output_path


def load_manifest(manifest_path: str) -> ManifestResult:
    """Load a manifest from a JSON file."""
    data = json.loads(Path(manifest_path).read_text())
    result = ManifestResult(
        base_path=data["base_path"],
        algorithm=data.get("algorithm", DEFAULT_ALGO),
        total_files=data.get("total_files", 0),
        total_size=data.get("total_size", 0),
    )
    for entry in data.get("files", []):
        result.checksums.append(FileChecksum(
            path=entry["path"],
            name=entry["name"],
            size=entry["size"],
            checksum=entry["checksum"],
            algorithm=result.algorithm,
        ))
    return result


def verify_manifest(manifest_path: str) -> CheckResult:
    """Verify files against a previously generated manifest."""
    console.print(f"[cyan]Verifying integrity against manifest: {manifest_path}[/cyan]")
    start = time.time()

    manifest = load_manifest(manifest_path)
    result = CheckResult(base_path=manifest.base_path)

    with Progress(
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TextColumn("{task.percentage:>3.0f}%"),
        TimeRemainingColumn(),
        console=console,
    ) as progress:
        task = progress.add_task("Verifying...", total=len(manifest.checksums))
        for entry in manifest.checksums:
            result.files_checked += 1

            if not os.path.exists(entry.path):
                result.issues.append(IntegrityIssue(
                    path=entry.path,
                    issue_type="missing",
                    details="File no longer exists",
                    expected=entry.checksum,
                ))
                progress.advance(task)
                continue

            try:
                current_size = os.path.getsize(entry.path)
            except PermissionError:
                result.issues.append(IntegrityIssue(
                    path=entry.path,
                    issue_type="permission_error",
                    details="Cannot read file",
                ))
                progress.advance(task)
                continue

            if current_size == 0 and entry.size > 0:
                result.issues.append(IntegrityIssue(
                    path=entry.path,
                    issue_type="size_zero",
                    details=f"File is empty (was {entry.size} bytes)",
                    expected=str(entry.size),
                    actual="0",
                ))
                progress.advance(task)
                continue

            current_hash = _hash_file(entry.path, manifest.algorithm)
            if current_hash is None:
                result.issues.append(IntegrityIssue(
                    path=entry.path,
                    issue_type="corrupted",
                    details="Unable to compute checksum",
                ))
            elif current_hash != entry.checksum:
                result.issues.append(IntegrityIssue(
                    path=entry.path,
                    issue_type="modified",
                    details="Checksum mismatch",
                    expected=entry.checksum,
                    actual=current_hash,
                ))
            else:
                result.files_ok += 1

            progress.advance(task)

    result.check_time = time.time() - start
    ok = result.files_ok
    issues = len(result.issues)
    console.print(f"  [green]{ok} OK[/green], [{'red' if issues else 'green'}]{issues} issues[/]")
    return result


def quick_check(directory: str) -> CheckResult:
    """Quick integrity scan — checks for zero-byte files and unreadable files."""
    console.print(f"[cyan]Quick integrity check: {directory}[/cyan]")
    start = time.time()
    result = CheckResult(base_path=directory)

    for root, _dirs, files in os.walk(directory):
        for fname in files:
            fpath = os.path.join(root, fname)
            result.files_checked += 1
            try:
                st = os.stat(fpath)
                if st.st_size == 0:
                    result.issues.append(IntegrityIssue(
                        path=fpath,
                        issue_type="size_zero",
                        details="File is empty",
                    ))
                else:
                    # Try reading first few bytes
                    with open(fpath, "rb") as f:
                        f.read(1)
                    result.files_ok += 1
            except PermissionError:
                result.issues.append(IntegrityIssue(
                    path=fpath,
                    issue_type="permission_error",
                    details="Cannot read file",
                ))
            except OSError as e:
                result.issues.append(IntegrityIssue(
                    path=fpath,
                    issue_type="corrupted",
                    details=str(e),
                ))

    result.check_time = time.time() - start
    return result
