"""Tests for the integrity checker module."""

import hashlib
import json
import os
import tempfile
import unittest

from recovery_agent.modules.integrity import (
    CheckResult, FileChecksum, IntegrityIssue, ManifestResult,
    _hash_file, generate_manifest, load_manifest, quick_check,
    save_manifest, verify_manifest,
)


class TestHashFile(unittest.TestCase):
    def test_sha256(self):
        with tempfile.NamedTemporaryFile(delete=False) as f:
            f.write(b"hello world")
            path = f.name
        try:
            result = _hash_file(path, "sha256")
            expected = hashlib.sha256(b"hello world").hexdigest()
            self.assertEqual(result, expected)
        finally:
            os.unlink(path)

    def test_md5(self):
        with tempfile.NamedTemporaryFile(delete=False) as f:
            f.write(b"test data")
            path = f.name
        try:
            result = _hash_file(path, "md5")
            expected = hashlib.md5(b"test data").hexdigest()
            self.assertEqual(result, expected)
        finally:
            os.unlink(path)

    def test_missing_file(self):
        result = _hash_file("/nonexistent/file")
        self.assertIsNone(result)


class TestGenerateManifest(unittest.TestCase):
    def test_generates_checksums(self):
        with tempfile.TemporaryDirectory() as d:
            for name in ["a.txt", "b.txt"]:
                with open(os.path.join(d, name), "w") as f:
                    f.write(name)

            result = generate_manifest(d)
            self.assertEqual(result.total_files, 2)
            self.assertEqual(len(result.checksums), 2)
            self.assertGreater(result.total_size, 0)

    def test_filters_by_extension(self):
        with tempfile.TemporaryDirectory() as d:
            for name in ["a.txt", "b.py", "c.txt"]:
                with open(os.path.join(d, name), "w") as f:
                    f.write("x")

            result = generate_manifest(d, extensions=["txt"])
            self.assertEqual(result.total_files, 2)


class TestSaveLoadManifest(unittest.TestCase):
    def test_round_trip(self):
        with tempfile.TemporaryDirectory() as d:
            manifest = ManifestResult(
                base_path="/test",
                algorithm="sha256",
                total_files=1,
                total_size=100,
                checksums=[FileChecksum(
                    path="/test/f.txt", name="f.txt",
                    size=100, checksum="abc123", algorithm="sha256",
                )],
            )
            out_path = os.path.join(d, "manifest.json")
            save_manifest(manifest, out_path)

            loaded = load_manifest(out_path)
            self.assertEqual(loaded.base_path, "/test")
            self.assertEqual(loaded.algorithm, "sha256")
            self.assertEqual(len(loaded.checksums), 1)
            self.assertEqual(loaded.checksums[0].checksum, "abc123")


class TestVerifyManifest(unittest.TestCase):
    def test_all_ok(self):
        with tempfile.TemporaryDirectory() as d:
            fpath = os.path.join(d, "file.txt")
            with open(fpath, "w") as f:
                f.write("content")

            checksum = _hash_file(fpath)
            manifest = {
                "base_path": d,
                "algorithm": "sha256",
                "files": [{"path": fpath, "name": "file.txt",
                           "size": os.path.getsize(fpath), "checksum": checksum}],
            }
            mpath = os.path.join(d, "m.json")
            with open(mpath, "w") as f:
                json.dump(manifest, f)

            result = verify_manifest(mpath)
            self.assertEqual(result.files_ok, 1)
            self.assertEqual(len(result.issues), 0)

    def test_detects_missing_file(self):
        with tempfile.TemporaryDirectory() as d:
            manifest = {
                "base_path": d,
                "algorithm": "sha256",
                "files": [{"path": "/gone/file.txt", "name": "file.txt",
                           "size": 10, "checksum": "abc"}],
            }
            mpath = os.path.join(d, "m.json")
            with open(mpath, "w") as f:
                json.dump(manifest, f)

            result = verify_manifest(mpath)
            self.assertEqual(len(result.issues), 1)
            self.assertEqual(result.issues[0].issue_type, "missing")

    def test_detects_modification(self):
        with tempfile.TemporaryDirectory() as d:
            fpath = os.path.join(d, "file.txt")
            with open(fpath, "w") as f:
                f.write("original")

            manifest = {
                "base_path": d, "algorithm": "sha256",
                "files": [{"path": fpath, "name": "file.txt",
                           "size": 8, "checksum": "wrong_hash"}],
            }
            mpath = os.path.join(d, "m.json")
            with open(mpath, "w") as f:
                json.dump(manifest, f)

            result = verify_manifest(mpath)
            self.assertEqual(result.issues[0].issue_type, "modified")


class TestQuickCheck(unittest.TestCase):
    def test_finds_zero_byte_files(self):
        with tempfile.TemporaryDirectory() as d:
            open(os.path.join(d, "empty.txt"), "w").close()
            with open(os.path.join(d, "ok.txt"), "w") as f:
                f.write("data")

            result = quick_check(d)
            self.assertEqual(result.files_checked, 2)
            self.assertEqual(result.files_ok, 1)
            self.assertEqual(len(result.issues), 1)
            self.assertEqual(result.issues[0].issue_type, "size_zero")


class TestDataclasses(unittest.TestCase):
    def test_check_result_defaults(self):
        r = CheckResult(base_path=".")
        self.assertEqual(r.files_checked, 0)
        self.assertEqual(r.issues, [])

    def test_integrity_issue_defaults(self):
        i = IntegrityIssue(path="x", issue_type="missing")
        self.assertEqual(i.details, "")
        self.assertEqual(i.expected, "")


if __name__ == "__main__":
    unittest.main()
