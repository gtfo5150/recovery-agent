# Recovery Agent

Data recovery CLI tool. Scan for deleted files, carve files from disk images, verify integrity, and manage backups.

> **⚠ Note:** File carving from raw devices (e.g. `/dev/sdb`) may require root privileges.

## Features

- **File Scanner** — Scan trash, temp directories, and filesystem for recoverable/recently modified files
- **File Carver** — Recover files by magic byte signatures from disk images or raw data (JPEG, PNG, PDF, ZIP, MP3, MP4, SQLite, and more)
- **Integrity Checker** — SHA-256/MD5/SHA-1 checksums, manifest generation, verification, corruption detection
- **Backup Manager** — Versioned backups with checksums, directory exclusion, extension filtering, and verified restore

## Installation

```bash
git clone https://github.com/gtfo5150/recovery-agent.git
cd recovery-agent
pip3 install -e .
```

## Quick Start

```bash
# Scan for recoverable files (trash, temp, recent)
recovery-agent scan

# Carve files from a disk image
recovery-agent carve disk.img

# Generate integrity checksums
recovery-agent manifest ~/Documents

# Quick corruption check
recovery-agent check ~/Documents

# Create a backup
recovery-agent backup ~/Documents ~/Backups

# Restore from backup
recovery-agent restore ~/Backups/backup_20260524_120000 ~/Restored
```

## Commands

### `scan` — Find Recoverable Files

Scans trash, temp directories, and the filesystem for recoverable files.

```bash
recovery-agent scan [PATH] [OPTIONS]
```

```bash
recovery-agent scan                          # scan current dir + trash + temp
recovery-agent scan ~/Documents --hours 48   # recently modified (last 48h)
recovery-agent scan . -e jpg,png,pdf         # find specific file types
recovery-agent scan --no-trash --no-temp     # filesystem only
```

### `carve` — File Carving

Recover files from disk images or raw data by matching magic byte signatures.

```bash
recovery-agent carve <SOURCE> [OPTIONS]
```

```bash
recovery-agent carve disk.img                        # recover all supported types
recovery-agent carve disk.img --types jpeg,png,pdf   # specific types only
recovery-agent carve disk.img -o ~/recovered         # custom output directory
```

Supported types: `bmp`, `docx`, `gif`, `jpeg`, `mp3`, `mp4`, `pdf`, `png`, `sqlite`, `zip`

### `manifest` — Generate Checksums

Create a checksum manifest for verifying file integrity later.

```bash
recovery-agent manifest <DIRECTORY> [OPTIONS]
```

```bash
recovery-agent manifest ~/Documents                    # SHA-256 manifest
recovery-agent manifest ~/project -a md5               # MD5 manifest
recovery-agent manifest ~/project -o checksums.json    # custom output
recovery-agent manifest ~/project -e py,json           # specific types only
```

### `verify` — Verify Integrity

Check files against a previously generated manifest.

```bash
recovery-agent verify manifest_sha256.json
```

Detects: missing files, modified files, zero-byte files, permission errors.

### `check` — Quick Integrity Check

Fast scan for zero-byte and unreadable files (no manifest needed).

```bash
recovery-agent check ~/Documents
recovery-agent check /Volumes/USB
```

### `backup` — Create Backup

Versioned backup with SHA-256 checksums for each file.

```bash
recovery-agent backup <SOURCE> <BACKUP_DIR> [OPTIONS]
```

```bash
recovery-agent backup ~/Documents ~/Backups
recovery-agent backup ~/project ~/Backups -e py,json           # specific types
recovery-agent backup ~/project ~/Backups -x node_modules,.git  # exclude dirs
```

### `backups` — List Backups

```bash
recovery-agent backups ~/Backups
```

### `restore` — Restore from Backup

```bash
recovery-agent restore <BACKUP_DIR> <RESTORE_DIR> [OPTIONS]
```

```bash
recovery-agent restore ~/Backups/backup_20260524_120000 ~/Restored
recovery-agent restore ~/Backups/backup_20260524_120000 ~/Restored --no-verify
```

## Real-World Workflows

### Recover photos from a corrupted SD card

```bash
# 1. Create a disk image first (safer than carving directly from device)
sudo dd if=/dev/disk4 of=~/sdcard.img bs=4m status=progress

# 2. Carve images from the disk image
recovery-agent carve ~/sdcard.img --types jpeg,png,gif -o ~/recovered_photos

# 3. Quick-check the recovered files for corruption
recovery-agent check ~/recovered_photos
```

### Set up integrity monitoring for a project

```bash
# 1. Generate a baseline manifest after a known-good state
recovery-agent manifest ~/project -o ~/project_baseline.json

# 2. Later, verify nothing was corrupted or tampered with
recovery-agent verify ~/project_baseline.json

# 3. Regenerate after intentional changes
recovery-agent manifest ~/project -o ~/project_baseline.json
```

### Automated backup with exclusions

```bash
# Back up source code, skip build artifacts and dependencies
recovery-agent backup ~/myapp ~/Backups \
  -e py,js,ts,json,yaml,md,sql \
  -x node_modules,.git,__pycache__,dist,build,.venv

# List available backup versions
recovery-agent backups ~/Backups

# Restore a specific version
recovery-agent restore ~/Backups/backup_20260524_120000_123456 ~/myapp_restored
```

### Find recently deleted files

```bash
# Check trash and temp dirs for files deleted in the last 2 hours
recovery-agent scan --hours 2

# Search for specific file types that may have been recently lost
recovery-agent scan ~/Downloads -e docx,xlsx,pptx --no-trash --no-temp
```

## Edge Cases and Limitations

### File Carving

- **Raw device access** requires root/sudo (e.g. `sudo recovery-agent carve /dev/disk4`)
- **Large disk images** (>512 MB) are processed in 64 MB overlapping chunks — files spanning chunk boundaries at exactly the overlap seam may occasionally be missed
- **ZIP and DOCX** share the same magic bytes (`PK\x03\x04`), so ZIP-based formats (DOCX, XLSX, PPTX, JAR) may be detected as both
- **Files without footers** (MP3, ZIP, BMP, SQLite) are carved up to their max size limit, so the extracted file may contain trailing garbage — the `is_complete` field in results reflects this
- **Encrypted or compressed disk images** must be decrypted/decompressed before carving

### Scanner

- **macOS Trash** at `~/.Trash` is scanned; per-volume trashes at `/Volumes/<name>/.Trashes` are included if accessible
- **Linux Trash** follows the XDG spec (`~/.local/share/Trash/files`)
- **Symlinks** are not followed to avoid infinite loops
- **Permission-denied** directories are silently skipped — run with elevated privileges if needed
- **Scanning large directory trees** (e.g. `/`) can be slow; scope the scan path to the relevant directory

### Integrity Checker

- **Manifests use absolute paths** — if you move the directory after generating a manifest, verification will report all files as missing. Regenerate the manifest after moving files.
- **Zero-byte files** are flagged by `check` but may be intentional (e.g. `__init__.py`)
- **Hash algorithm choice**: SHA-256 (default) is recommended for integrity; MD5 is faster but cryptographically broken; SHA-1 is a middle ground

### Backup / Restore

- **Backups preserve directory structure** and file metadata (timestamps, permissions via `shutil.copy2`)
- **Each backup is a full copy**, not incremental — large directories will consume proportional disk space per version
- **Restore verifies checksums by default** — use `--no-verify` to skip if speed is critical
- **Backup manifests** are stored as `backup_manifest.json` inside each versioned backup directory
- **Cross-platform paths**: backups created on macOS may have path issues if restored on Windows (and vice versa) due to path separator differences

## Project Structure

```
recovery-agent/
├── README.md
├── setup.py
├── requirements.txt
├── recovery_agent/
│   ├── __init__.py
│   ├── cli.py                # Click CLI entry point
│   ├── modules/
│   │   ├── scanner.py        # Trash/temp/filesystem scanning
│   │   ├── carver.py         # Magic byte file carving
│   │   ├── integrity.py      # Checksums and verification
│   │   └── backup.py         # Versioned backup/restore
│   └── reporting/
│       └── reporter.py       # Rich display + JSON export
└── tests/
    ├── test_scanner.py
    ├── test_carver.py
    ├── test_integrity.py
    └── test_backup.py
```

## Testing

```bash
pip install pytest
python3 -m pytest tests -v
```

```
54 passed in 0.09s
```

## License

MIT
