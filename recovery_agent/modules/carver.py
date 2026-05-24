"""File carver module — recover files by magic byte signatures from raw data."""

import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from rich.console import Console
from rich.progress import BarColumn, Progress, TextColumn, TimeRemainingColumn

console = Console()

# File signatures: (magic_bytes, extension, max_size_bytes, optional_footer)
FILE_SIGNATURES: Dict[str, dict] = {
    "jpeg": {
        "header": b"\xff\xd8\xff",
        "footer": b"\xff\xd9",
        "ext": ".jpg",
        "max_size": 25 * 1024 * 1024,  # 25 MB
    },
    "png": {
        "header": b"\x89PNG\r\n\x1a\n",
        "footer": b"IEND\xaeB`\x82",
        "ext": ".png",
        "max_size": 25 * 1024 * 1024,
    },
    "gif": {
        "header": b"GIF8",
        "footer": b"\x00\x3b",
        "ext": ".gif",
        "max_size": 10 * 1024 * 1024,
    },
    "pdf": {
        "header": b"%PDF",
        "footer": b"%%EOF",
        "ext": ".pdf",
        "max_size": 100 * 1024 * 1024,
    },
    "zip": {
        "header": b"PK\x03\x04",
        "footer": None,
        "ext": ".zip",
        "max_size": 500 * 1024 * 1024,
    },
    "docx": {
        "header": b"PK\x03\x04",
        "footer": None,
        "ext": ".docx",
        "max_size": 100 * 1024 * 1024,
    },
    "mp3": {
        "header": b"ID3",
        "footer": None,
        "ext": ".mp3",
        "max_size": 50 * 1024 * 1024,
    },
    "mp4": {
        "header": b"\x00\x00\x00",  # ftyp box (partial)
        "footer": None,
        "ext": ".mp4",
        "max_size": 2 * 1024 * 1024 * 1024,
    },
    "bmp": {
        "header": b"BM",
        "footer": None,
        "ext": ".bmp",
        "max_size": 50 * 1024 * 1024,
    },
    "sqlite": {
        "header": b"SQLite format 3\x00",
        "footer": None,
        "ext": ".sqlite",
        "max_size": 500 * 1024 * 1024,
    },
}

# More precise mp4 check: ftyp at offset 4
MP4_FTYP = b"ftyp"


@dataclass
class CarvedFile:
    offset: int  # byte offset in source
    size: int
    file_type: str
    output_path: str
    is_complete: bool = True  # True if footer was found


@dataclass
class CarveResult:
    source_path: str
    source_size: int
    output_dir: str
    carved_files: List[CarvedFile] = field(default_factory=list)
    total_recovered: int = 0
    total_bytes: int = 0
    carve_time: float = 0.0


def _find_footer(data: bytes, start: int, footer: bytes, max_size: int) -> int:
    """Search for a file footer within max_size bytes from start."""
    search_end = min(start + max_size, len(data))
    pos = data.find(footer, start, search_end)
    if pos != -1:
        return pos + len(footer)
    return -1


def carve_from_data(
    data: bytes,
    output_dir: str,
    file_types: Optional[List[str]] = None,
) -> List[CarvedFile]:
    """Carve files from raw bytes based on magic signatures."""
    results = []
    os.makedirs(output_dir, exist_ok=True)

    sigs = FILE_SIGNATURES
    if file_types:
        sigs = {k: v for k, v in FILE_SIGNATURES.items() if k in file_types}

    for sig_name, sig_info in sigs.items():
        header = sig_info["header"]
        footer = sig_info.get("footer")
        ext = sig_info["ext"]
        max_size = sig_info["max_size"]

        offset = 0
        count = 0
        while offset < len(data):
            pos = data.find(header, offset)
            if pos == -1:
                break

            # Special mp4 check
            if sig_name == "mp4":
                if pos + 7 >= len(data) or data[pos + 4: pos + 8] != MP4_FTYP:
                    offset = pos + 1
                    continue

            # Determine end of file
            is_complete = True
            if footer:
                end = _find_footer(data, pos + len(header), footer, max_size)
                if end == -1:
                    # No footer found — extract up to max_size
                    end = min(pos + max_size, len(data))
                    is_complete = False
            else:
                end = min(pos + max_size, len(data))
                is_complete = False  # No footer to confirm completeness

            file_data = data[pos:end]
            if len(file_data) < 8:  # Too small to be valid
                offset = pos + 1
                continue

            out_name = f"recovered_{sig_name}_{count:04d}{ext}"
            out_path = os.path.join(output_dir, out_name)
            with open(out_path, "wb") as f:
                f.write(file_data)

            results.append(CarvedFile(
                offset=pos,
                size=len(file_data),
                file_type=sig_name,
                output_path=out_path,
                is_complete=is_complete,
            ))

            count += 1
            offset = end  # Skip past this file

    return results


def carve(
    source_path: str,
    output_dir: str = "recovered_files",
    file_types: Optional[List[str]] = None,
    chunk_size: int = 64 * 1024 * 1024,  # 64 MB chunks
) -> CarveResult:
    """Carve recoverable files from a disk image or raw file.

    For large files, reads in overlapping chunks to handle files spanning
    chunk boundaries.
    """
    console.print(f"[cyan]Carving files from: {source_path}[/cyan]")
    start_time = time.time()

    source_size = os.path.getsize(source_path)
    os.makedirs(output_dir, exist_ok=True)

    result = CarveResult(
        source_path=source_path,
        source_size=source_size,
        output_dir=output_dir,
    )

    # For files small enough to fit in memory, read all at once
    max_memory = 512 * 1024 * 1024  # 512 MB threshold
    if source_size <= max_memory:
        console.print(f"[dim]Reading {_human_size(source_size)} into memory...[/dim]")
        with open(source_path, "rb") as f:
            data = f.read()
        carved = carve_from_data(data, output_dir, file_types)
        result.carved_files = carved
    else:
        # Chunked reading with overlap for large files
        overlap = 1 * 1024 * 1024  # 1 MB overlap
        all_carved = []

        with Progress(
            TextColumn("[progress.description]{task.description}"),
            BarColumn(),
            TextColumn("{task.percentage:>3.0f}%"),
            TimeRemainingColumn(),
            console=console,
        ) as progress:
            task = progress.add_task("Carving...", total=source_size)
            with open(source_path, "rb") as f:
                offset = 0
                while offset < source_size:
                    read_size = min(chunk_size + overlap, source_size - offset)
                    f.seek(offset)
                    chunk = f.read(read_size)

                    chunk_dir = os.path.join(output_dir, f"chunk_{offset}")
                    carved = carve_from_data(chunk, chunk_dir, file_types)

                    # Adjust offsets to be absolute
                    for cf in carved:
                        cf.offset += offset
                    all_carved.extend(carved)

                    offset += chunk_size
                    progress.update(task, completed=min(offset, source_size))

        result.carved_files = all_carved

    result.total_recovered = len(result.carved_files)
    result.total_bytes = sum(cf.size for cf in result.carved_files)
    result.carve_time = time.time() - start_time

    console.print(f"  [green]Recovered {result.total_recovered} files "
                  f"({_human_size(result.total_bytes)})[/green]")
    return result


def list_supported_types() -> List[str]:
    """Return list of supported file type names."""
    return sorted(FILE_SIGNATURES.keys())


def _human_size(size: int) -> str:
    """Convert bytes to human-readable string."""
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024:
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} TB"
