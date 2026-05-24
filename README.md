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
