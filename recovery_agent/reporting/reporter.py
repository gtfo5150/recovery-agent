"""Report generation — rich console display and JSON export."""

import json
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from recovery_agent.modules.scanner import ScanResult
from recovery_agent.modules.carver import CarveResult
from recovery_agent.modules.integrity import CheckResult, ManifestResult
from recovery_agent.modules.backup import BackupResult, RestoreResult

console = Console()


def _human_size(size: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024:
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} TB"


def _human_time(ts: float) -> str:
    return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S")


def display_scan(result: ScanResult) -> None:
    if not result.files:
        console.print("[yellow]No recoverable files found.[/yellow]")
        return

    table = Table(title=f"Recoverable Files — {result.scan_path}", show_lines=False)
    table.add_column("Name", style="cyan", max_width=40)
    table.add_column("Size", style="green", width=12, justify="right")
    table.add_column("Type", style="yellow", width=10)
    table.add_column("Source", style="dim", width=12)
    table.add_column("Modified", style="dim", width=20)

    for f in result.files[:100]:  # Cap display at 100
        table.add_row(f.name, _human_size(f.size), f.file_type, f.source, _human_time(f.modified))

    console.print(table)
    if result.total_found > 100:
        console.print(f"[dim]... and {result.total_found - 100} more files[/dim]")
    console.print(f"\n[dim]Total: {result.total_found} files ({_human_size(result.total_size)}) "
                  f"in {result.scan_time:.1f}s[/dim]")


def display_carve(result: CarveResult) -> None:
    if not result.carved_files:
        console.print("[yellow]No files recovered.[/yellow]")
        return

    table = Table(title="Carved Files", show_lines=False)
    table.add_column("File", style="cyan", max_width=40)
    table.add_column("Type", style="yellow", width=10)
    table.add_column("Size", style="green", width=12, justify="right")
    table.add_column("Offset", style="dim", width=14)
    table.add_column("Complete", width=10)

    for cf in result.carved_files:
        name = Path(cf.output_path).name
        complete = "[green]Yes[/green]" if cf.is_complete else "[yellow]Partial[/yellow]"
        table.add_row(name, cf.file_type, _human_size(cf.size), f"0x{cf.offset:X}", complete)

    console.print(table)
    console.print(f"\n[dim]Recovered {result.total_recovered} files "
                  f"({_human_size(result.total_bytes)}) in {result.carve_time:.1f}s[/dim]")
    console.print(f"[dim]Output: {result.output_dir}[/dim]")


def display_integrity(result: CheckResult) -> None:
    summary = (f"Checked: {result.files_checked} | "
               f"OK: {result.files_ok} | Issues: {len(result.issues)}")
    color = "green" if not result.issues else "red"
    console.print(Panel(summary, title="Integrity Check", border_style=color))

    if result.issues:
        table = Table(title="Issues Found", show_lines=False)
        table.add_column("File", style="cyan", max_width=50)
        table.add_column("Issue", style="red", width=18)
        table.add_column("Details", style="dim", max_width=40)

        for issue in result.issues[:50]:
            table.add_row(Path(issue.path).name, issue.issue_type, issue.details)

        console.print(table)
        if len(result.issues) > 50:
            console.print(f"[dim]... and {len(result.issues) - 50} more issues[/dim]")


def display_manifest(result: ManifestResult) -> None:
    console.print(Panel(
        f"Path: {result.base_path}\n"
        f"Files: {result.total_files}\n"
        f"Size: {_human_size(result.total_size)}\n"
        f"Algorithm: {result.algorithm}",
        title="Manifest Generated",
        border_style="green",
    ))


def display_backup(result: BackupResult) -> None:
    console.print(Panel(
        f"Source: {result.source_dir}\n"
        f"Backup: {result.backup_dir}\n"
        f"Files: {result.total_files}\n"
        f"Size: {_human_size(result.total_size)}\n"
        f"Time: {result.backup_time:.1f}s",
        title="Backup Complete",
        border_style="green",
    ))


def display_restore(result: RestoreResult) -> None:
    color = "green" if not result.failed else "yellow"
    lines = [
        f"From: {result.backup_dir}",
        f"To: {result.restore_dir}",
        f"Restored: {result.restored}",
    ]
    if result.failed:
        lines.append(f"Failed: {result.failed}")
    lines.append(f"Time: {result.restore_time:.1f}s")

    console.print(Panel("\n".join(lines), title="Restore Complete", border_style=color))

    if result.errors:
        for err in result.errors[:10]:
            console.print(f"  [red]✗[/red] {err}")


def export_json(
    operation: str,
    result_data: dict,
    output_path: Optional[str] = None,
) -> str:
    report = {
        "operation": operation,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "results": result_data,
    }

    if not output_path:
        output_path = f"recovery_{operation}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"

    Path(output_path).write_text(json.dumps(report, indent=2, default=str))
    console.print(f"\n[green]Report saved to: {output_path}[/green]")
    return output_path
