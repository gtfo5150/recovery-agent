"""Tests for the file carver module."""

import os
import tempfile
import unittest

from recovery_agent.modules.carver import (
    CarvedFile, CarveResult, FILE_SIGNATURES, MP4_FTYP,
    _find_footer, _human_size, carve, carve_from_data, list_supported_types,
)


class TestFindFooter(unittest.TestCase):
    def test_finds_footer(self):
        data = b"HEADER...content...\xff\xd9rest"
        pos = _find_footer(data, 0, b"\xff\xd9", 100)
        self.assertEqual(pos, data.index(b"\xff\xd9") + 2)

    def test_returns_neg_when_missing(self):
        data = b"no footer here"
        pos = _find_footer(data, 0, b"\xff\xd9", 100)
        self.assertEqual(pos, -1)

    def test_respects_max_size(self):
        data = b"x" * 100 + b"\xff\xd9"
        pos = _find_footer(data, 0, b"\xff\xd9", 50)
        self.assertEqual(pos, -1)  # Footer beyond max_size


class TestCarveFromData(unittest.TestCase):
    def test_carves_jpeg(self):
        with tempfile.TemporaryDirectory() as d:
            # Build fake JPEG: header + content + footer
            jpeg_data = b"\xff\xd8\xff\xe0" + b"\x00" * 100 + b"\xff\xd9"
            data = b"\x00" * 50 + jpeg_data + b"\x00" * 50

            results = carve_from_data(data, d, file_types=["jpeg"])
            self.assertEqual(len(results), 1)
            self.assertEqual(results[0].file_type, "jpeg")
            self.assertTrue(results[0].is_complete)
            self.assertTrue(os.path.isfile(results[0].output_path))

    def test_carves_png(self):
        with tempfile.TemporaryDirectory() as d:
            header = b"\x89PNG\r\n\x1a\n"
            footer = b"IEND\xaeB`\x82"
            png_data = header + b"\x00" * 50 + footer
            data = png_data

            results = carve_from_data(data, d, file_types=["png"])
            self.assertEqual(len(results), 1)
            self.assertTrue(results[0].is_complete)

    def test_carves_pdf(self):
        with tempfile.TemporaryDirectory() as d:
            pdf_data = b"%PDF-1.4 content here %%EOF"
            results = carve_from_data(pdf_data, d, file_types=["pdf"])
            self.assertEqual(len(results), 1)
            self.assertEqual(results[0].file_type, "pdf")

    def test_skips_tiny_matches(self):
        with tempfile.TemporaryDirectory() as d:
            # Header only, less than 8 bytes total
            data = b"\xff\xd8\xff"
            results = carve_from_data(data, d, file_types=["jpeg"])
            self.assertEqual(len(results), 0)

    def test_multiple_files(self):
        with tempfile.TemporaryDirectory() as d:
            jpeg1 = b"\xff\xd8\xff\xe0" + b"\x00" * 20 + b"\xff\xd9"
            jpeg2 = b"\xff\xd8\xff\xe0" + b"\x00" * 30 + b"\xff\xd9"
            data = jpeg1 + b"\x00" * 10 + jpeg2

            results = carve_from_data(data, d, file_types=["jpeg"])
            self.assertEqual(len(results), 2)

    def test_filters_by_type(self):
        with tempfile.TemporaryDirectory() as d:
            data = b"\xff\xd8\xff\xe0" + b"\x00" * 20 + b"\xff\xd9"
            results = carve_from_data(data, d, file_types=["png"])
            self.assertEqual(len(results), 0)


class TestCarve(unittest.TestCase):
    def test_carves_from_file(self):
        with tempfile.TemporaryDirectory() as d:
            src = os.path.join(d, "image.raw")
            out = os.path.join(d, "output")
            jpeg = b"\xff\xd8\xff\xe0" + b"\x00" * 50 + b"\xff\xd9"
            with open(src, "wb") as f:
                f.write(b"\x00" * 100 + jpeg + b"\x00" * 100)

            result = carve(src, output_dir=out, file_types=["jpeg"])
            self.assertEqual(result.total_recovered, 1)
            self.assertGreater(result.total_bytes, 0)
            self.assertTrue(os.path.isdir(out))


class TestHumanSize(unittest.TestCase):
    def test_bytes(self):
        self.assertEqual(_human_size(500), "500.0 B")

    def test_kb(self):
        self.assertIn("KB", _human_size(2048))

    def test_mb(self):
        self.assertIn("MB", _human_size(5 * 1024 * 1024))

    def test_gb(self):
        self.assertIn("GB", _human_size(2 * 1024 * 1024 * 1024))


class TestListSupportedTypes(unittest.TestCase):
    def test_returns_sorted_list(self):
        types = list_supported_types()
        self.assertIsInstance(types, list)
        self.assertEqual(types, sorted(types))
        self.assertIn("jpeg", types)
        self.assertIn("pdf", types)


class TestDataclasses(unittest.TestCase):
    def test_carved_file_defaults(self):
        cf = CarvedFile(offset=0, size=100, file_type="jpeg", output_path="/tmp/f.jpg")
        self.assertTrue(cf.is_complete)

    def test_carve_result_defaults(self):
        cr = CarveResult(source_path="x", source_size=0, output_dir="y")
        self.assertEqual(cr.carved_files, [])
        self.assertEqual(cr.total_recovered, 0)


if __name__ == "__main__":
    unittest.main()
