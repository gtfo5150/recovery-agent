"""CLI entry point for Recovery Agent."""

import click

from rich.console import Console

console = Console()

BANNER = r"""
    ____                                          ___                    __
   / __ \___  _________  _   _____  _______  __  /   | ____ ____  ____  / /_
  / /_/ / _ \/ ___/ __ \| | / / _ \/ ___/ / / / / /| |/ __ `/ _ \/ __ \/ __/
 / _, _/  __/ /__/ /_/ /| |/ /  __/ /  / /_/ / / ___ / /_/ /  __/ / / / /_
/_/ |_|\___/\___/\____/ |___/\___/_/   \__, / /_/  |_\__, /\___/_/ /_/\__/
                                      /____/        /____/
    Data Recovery Toolkit v0.1
"""


@click.group()
@click.version_option(version="0.1.0", prog_name="recovery-agent")
def cli():
    """Recovery Agent — Data Recovery Toolkit.

    Scan, recover, verify, and back up your files.
    """


@cli.command()
@click.argument("path", default=".")
@click.option("--no-trash", is_flag=True, help="Skip trash scanning.")
@click.option("--no-temp", is_flag=True, help="Skip temp directory scanning.")
@click.option("--no-recent", is_flag=True, help="Skip recent files scanning.")
@click.option("--hours", default=24, help="Hours back to scan for recent files.")
@click.option("--extensions", "-e", default=None, help="Comma-separated file extensions to find.")
@click.option("--output", "-o", default=None, help="Export results to JSON.")
def scan(path, no_trash, no_temp, no_recent, hours, extensions, output):
    """Scan for recoverable files (trash, temp, recent).

    Examples:

        recovery-agent scan

        recovery-agent scan ~/Documents --hours 48

        recovery-agent scan . --extensions jpg,png,pdf
    """
    from recovery_agent.modules.scanner import scan as do_scan
    from recovery_agent.reporting.reporter import display_scan, export_json
    from dataclasses import asdict

    ext_list = [e.strip() for e in extensions.split(",")] if extensions else None

    result = do_scan(
        path=path,
        do_trash=not no_trash,
        do_temp=not no_temp,
        do_recent=not no_recent,
        recent_hours=hours,
        extensions=ext_list,
    )
    display_scan(result)

    if output:
        export_json("scan", asdict(result), output)


@cli.command()
@click.argument("source")
@click.option("--output-dir", "-o", default="recovered_files", help="Output directory.")
@click.option("--types", "-t", default=None, help="Comma-separated file types (jpeg,png,pdf,etc).")
def carve(source, output_dir, types):
    """Carve files from a disk image or raw file by magic signatures.

    Examples:

        recovery-agent carve disk.img

        recovery-agent carve disk.img --types jpeg,png,pdf

        recovery-agent carve /dev/sdb -o ~/recovered
    """
    from recovery_agent.modules.carver import carve as do_carve, list_supported_types
    from recovery_agent.reporting.reporter import display_carve

    type_list = [t.strip() for t in types.split(",")] if types else None
    if type_list:
        supported = list_supported_types()
        invalid = [t for t in type_list if t not in supported]
        if invalid:
            click.echo(f"Unsupported types: {', '.join(invalid)}", err=True)
            click.echo(f"Supported: {', '.join(supported)}", err=True)
            raise SystemExit(1)

    result = do_carve(source, output_dir=output_dir, file_types=type_list)
    display_carve(result)


@cli.command()
@click.argument("directory")
@click.option("--algorithm", "-a", default="sha256",
              type=click.Choice(["sha256", "md5", "sha1"]), help="Hash algorithm.")
@click.option("--output", "-o", default=None, help="Save manifest to file.")
@click.option("--extensions", "-e", default=None, help="Only hash specific file types.")
def manifest(directory, algorithm, output, extensions):
    """Generate a checksum manifest for a directory.

    Examples:

        recovery-agent manifest ~/Documents

        recovery-agent manifest ~/project -a sha256 -o checksums.json
    """
    from recovery_agent.modules.integrity import generate_manifest, save_manifest
    from recovery_agent.reporting.reporter import display_manifest

    ext_list = [e.strip() for e in extensions.split(",")] if extensions else None
    result = generate_manifest(directory, algorithm=algorithm, extensions=ext_list)
    display_manifest(result)

    out = output or f"manifest_{algorithm}.json"
    save_manifest(result, out)


@cli.command()
@click.argument("manifest_path")
def verify(manifest_path):
    """Verify file integrity against a checksum manifest.

    Examples:

        recovery-agent verify manifest_sha256.json
    """
    from recovery_agent.modules.integrity import verify_manifest
    from recovery_agent.reporting.reporter import display_integrity

    result = verify_manifest(manifest_path)
    display_integrity(result)


@cli.command()
@click.argument("directory")
def check(directory):
    """Quick integrity check (zero-byte files, unreadable files).

    Examples:

        recovery-agent check ~/Documents

        recovery-agent check /Volumes/USB
    """
    from recovery_agent.modules.integrity import quick_check
    from recovery_agent.reporting.reporter import display_integrity

    result = quick_check(directory)
    display_integrity(result)


@cli.command()
@click.argument("source_dir")
@click.argument("backup_dir")
@click.option("--extensions", "-e", default=None, help="Only back up specific file types.")
@click.option("--exclude", "-x", default=None, help="Comma-separated directory names to exclude.")
def backup(source_dir, backup_dir, extensions, exclude):
    """Create a versioned backup with checksums.

    Examples:

        recovery-agent backup ~/Documents ~/Backups

        recovery-agent backup ~/project ~/Backups --extensions py,json

        recovery-agent backup ~/project ~/Backups --exclude node_modules,.git
    """
    from recovery_agent.modules.backup import create_backup
    from recovery_agent.reporting.reporter import display_backup

    ext_list = [e.strip() for e in extensions.split(",")] if extensions else None
    exc_list = [e.strip() for e in exclude.split(",")] if exclude else None

    result = create_backup(source_dir, backup_dir, extensions=ext_list, exclude_dirs=exc_list)
    display_backup(result)


@cli.command()
@click.argument("backup_dir")
def backups(backup_dir):
    """List all backup versions in a directory.

    Examples:

        recovery-agent backups ~/Backups
    """
    from recovery_agent.modules.backup import list_backups

    versions = list_backups(backup_dir)
    if not versions:
        console.print("[yellow]No backups found.[/yellow]")
        return

    from rich.table import Table
    table = Table(title="Available Backups", show_lines=False)
    table.add_column("Name", style="cyan")
    table.add_column("Timestamp", style="green")
    table.add_column("Files", style="yellow", justify="right")
    table.add_column("Source", style="dim")

    for v in versions:
        table.add_row(v["name"], v["timestamp"], str(v["total_files"]), v["source_dir"])

    console.print(table)


@cli.command()
@click.argument("backup_dir")
@click.argument("restore_dir")
@click.option("--no-verify", is_flag=True, help="Skip checksum verification on restore.")
def restore(backup_dir, restore_dir, no_verify):
    """Restore files from a backup.

    Examples:

        recovery-agent restore ~/Backups/backup_20260524_120000 ~/Restored

        recovery-agent restore ~/Backups/backup_20260524_120000 ~/Restored --no-verify
    """
    from recovery_agent.modules.backup import restore_backup
    from recovery_agent.reporting.reporter import display_restore

    result = restore_backup(backup_dir, restore_dir, verify=not no_verify)
    display_restore(result)


def main():
    cli()


if __name__ == "__main__":
    main()
