"""Tests for the file scanner module."""

import os
import tempfile
import time
import unittest
from unittest.mock import patch

from recovery_agent.modules.scanner import (
    FileInfo, ScanResult, _file_info, _get_trash_paths, _get_temp_paths,
    scan, scan_by_type, scan_recent,
)


class TestFileInfo(unittest.TestCase):
    def test_reads_real_file(self):
        with tempfile.NamedTemporaryFile(suffix=".txt", delete=False) as f:
            f.write(b"hello world")
            path = f.name
        try:
            info = _file_info(path, "test")
            self.assertIsNotNone(info)
            self.assertEqual(info.name, os.path.basename(path))
            self.assertEqual(info.size, 11)
            self.assertEqual(info.file_type, ".txt")
            self.assertEqual(info.source, "test")
        finally:
            os.unlink(path)

    def test_returns_none_for_missing(self):
        info = _file_info("/nonexistent/file.txt", "test")
        self.assertIsNone(info)

    def test_returns_none_for_directory(self):
        with tempfile.TemporaryDirectory() as d:
            info = _file_info(d, "test")
            self.assertIsNone(info)


class TestGetPaths(unittest.TestCase):
    def test_trash_paths_returns_list(self):
        paths = _get_trash_paths()
        self.assertIsInstance(paths, list)

    def test_temp_paths_returns_list(self):
        paths = _get_temp_paths()
        self.assertIsInstance(paths, list)
        self.assertGreater(len(paths), 0)


class TestScanRecent(unittest.TestCase):
    def test_finds_recent_files(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "recent.txt")
            with open(path, "w") as f:
                f.write("data")

            results = scan_recent(d, hours=1)
            names = [r.name for r in results]
            self.assertIn("recent.txt", names)

    def test_skips_old_files(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "old.txt")
            with open(path, "w") as f:
                f.write("data")
            # Set mtime to 48 hours ago
            old_time = time.time() - (48 * 3600)
            os.utime(path, (old_time, old_time))

            results = scan_recent(d, hours=1)
            names = [r.name for r in results]
            self.assertNotIn("old.txt", names)


class TestScanByType(unittest.TestCase):
    def test_finds_matching_extensions(self):
        with tempfile.TemporaryDirectory() as d:
            for name in ["a.txt", "b.py", "c.txt", "d.jpg"]:
                with open(os.path.join(d, name), "w") as f:
                    f.write("x")

            results = scan_by_type(d, ["txt"])
            names = {r.name for r in results}
            self.assertEqual(names, {"a.txt", "c.txt"})

    def test_handles_dotted_extensions(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "file.py"), "w") as f:
                f.write("x")

            results = scan_by_type(d, [".py"])
            self.assertEqual(len(results), 1)


class TestScan(unittest.TestCase):
    @patch("recovery_agent.modules.scanner.scan_trash", return_value=[])
    @patch("recovery_agent.modules.scanner.scan_temp", return_value=[])
    @patch("recovery_agent.modules.scanner.scan_recent", return_value=[])
    def test_scan_combines_results(self, mock_recent, mock_temp, mock_trash):
        mock_trash.return_value = [
            FileInfo(path="/trash/a.txt", name="a.txt", size=100,
                     modified=0, created=0, file_type=".txt", source="trash"),
        ]
        mock_temp.return_value = [
            FileInfo(path="/tmp/b.log", name="b.log", size=200,
                     modified=0, created=0, file_type=".log", source="temp"),
        ]

        result = scan(do_recent=False)
        self.assertEqual(result.total_found, 2)
        self.assertEqual(result.total_size, 300)

    @patch("recovery_agent.modules.scanner.scan_trash", return_value=[])
    @patch("recovery_agent.modules.scanner.scan_temp", return_value=[])
    @patch("recovery_agent.modules.scanner.scan_recent", return_value=[])
    def test_scan_respects_flags(self, mock_recent, mock_temp, mock_trash):
        scan(do_trash=False, do_temp=False, do_recent=False)
        mock_trash.assert_not_called()
        mock_temp.assert_not_called()
        mock_recent.assert_not_called()


class TestDataclasses(unittest.TestCase):
    def test_scan_result_defaults(self):
        r = ScanResult(scan_path=".")
        self.assertEqual(r.files, [])
        self.assertEqual(r.total_found, 0)

    def test_file_info_partial_default(self):
        fi = FileInfo(path="x", name="x", size=0, modified=0, created=0,
                      file_type=".x", source="test")
        self.assertFalse(fi.is_partial)


if __name__ == "__main__":
    unittest.main()
