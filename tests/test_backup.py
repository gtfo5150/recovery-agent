"""Tests for the backup manager module."""

import json
import os
import tempfile
import unittest

from recovery_agent.modules.backup import (
    BackupEntry, BackupResult, RestoreResult,
    create_backup, list_backups, restore_backup,
)


class TestCreateBackup(unittest.TestCase):
    def test_backs_up_files(self):
        with tempfile.TemporaryDirectory() as src, tempfile.TemporaryDirectory() as bak:
            for name in ["a.txt", "b.txt"]:
                with open(os.path.join(src, name), "w") as f:
                    f.write(f"content of {name}")

            result = create_backup(src, bak)
            self.assertEqual(result.total_files, 2)
            self.assertGreater(result.total_size, 0)
            self.assertTrue(os.path.isdir(result.backup_dir))
            # Manifest should exist
            self.assertTrue(os.path.isfile(
                os.path.join(result.backup_dir, "backup_manifest.json")))

    def test_extension_filter(self):
        with tempfile.TemporaryDirectory() as src, tempfile.TemporaryDirectory() as bak:
            for name in ["a.txt", "b.py", "c.txt"]:
                with open(os.path.join(src, name), "w") as f:
                    f.write("x")

            result = create_backup(src, bak, extensions=["txt"])
            self.assertEqual(result.total_files, 2)

    def test_exclude_dirs(self):
        with tempfile.TemporaryDirectory() as src, tempfile.TemporaryDirectory() as bak:
            os.makedirs(os.path.join(src, "keep"))
            os.makedirs(os.path.join(src, "skip"))
            with open(os.path.join(src, "keep", "a.txt"), "w") as f:
                f.write("keep")
            with open(os.path.join(src, "skip", "b.txt"), "w") as f:
                f.write("skip")

            result = create_backup(src, bak, exclude_dirs=["skip"])
            names = [e.source_path for e in result.entries]
            self.assertTrue(any("keep" in n for n in names))
            self.assertFalse(any("skip" in n for n in names))

    def test_preserves_structure(self):
        with tempfile.TemporaryDirectory() as src, tempfile.TemporaryDirectory() as bak:
            os.makedirs(os.path.join(src, "sub"))
            with open(os.path.join(src, "sub", "file.txt"), "w") as f:
                f.write("nested")

            result = create_backup(src, bak)
            # Check the backed-up file preserves sub/file.txt
            self.assertTrue(any("sub" in e.backup_path for e in result.entries))


class TestListBackups(unittest.TestCase):
    def test_lists_backups(self):
        with tempfile.TemporaryDirectory() as src, tempfile.TemporaryDirectory() as bak:
            with open(os.path.join(src, "f.txt"), "w") as f:
                f.write("x")
            create_backup(src, bak)
            create_backup(src, bak)

            versions = list_backups(bak)
            self.assertEqual(len(versions), 2)
            self.assertIn("total_files", versions[0])

    def test_empty_dir(self):
        with tempfile.TemporaryDirectory() as d:
            versions = list_backups(d)
            self.assertEqual(len(versions), 0)

    def test_nonexistent_dir(self):
        versions = list_backups("/nonexistent/path")
        self.assertEqual(len(versions), 0)


class TestRestoreBackup(unittest.TestCase):
    def test_restores_files(self):
        with tempfile.TemporaryDirectory() as src, \
             tempfile.TemporaryDirectory() as bak, \
             tempfile.TemporaryDirectory() as restore:
            with open(os.path.join(src, "file.txt"), "w") as f:
                f.write("restore me")

            backup_result = create_backup(src, bak)
            result = restore_backup(backup_result.backup_dir, restore)

            self.assertEqual(result.restored, 1)
            self.assertEqual(result.failed, 0)
            restored_file = os.path.join(restore, "file.txt")
            self.assertTrue(os.path.isfile(restored_file))
            with open(restored_file) as f:
                self.assertEqual(f.read(), "restore me")

    def test_verifies_checksums(self):
        with tempfile.TemporaryDirectory() as src, \
             tempfile.TemporaryDirectory() as bak, \
             tempfile.TemporaryDirectory() as restore:
            with open(os.path.join(src, "f.txt"), "w") as f:
                f.write("data")

            backup_result = create_backup(src, bak)
            result = restore_backup(backup_result.backup_dir, restore, verify=True)
            self.assertEqual(result.restored, 1)
            self.assertEqual(result.failed, 0)

    def test_missing_manifest(self):
        with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as r:
            result = restore_backup(d, r)
            self.assertEqual(result.restored, 0)


class TestDataclasses(unittest.TestCase):
    def test_backup_result_defaults(self):
        r = BackupResult(backup_dir="a", source_dir="b", timestamp="t")
        self.assertEqual(r.entries, [])
        self.assertEqual(r.total_files, 0)

    def test_restore_result_defaults(self):
        r = RestoreResult(backup_dir="a", restore_dir="b")
        self.assertEqual(r.restored, 0)
        self.assertEqual(r.errors, [])


if __name__ == "__main__":
    unittest.main()
