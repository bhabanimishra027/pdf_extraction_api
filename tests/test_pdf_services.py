import tempfile
import unittest
from pathlib import Path

from app.services.pdf_extractor import PDFValidationError, extract_page_text_from_pdf, validate_pdf
from tests.pdf_helpers import make_pdf


class PDFServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.path = Path(self.temp_dir.name, "synthetic.pdf")

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_text_invoice_and_resume_pages_are_extracted(self):
        self.path.write_bytes(make_pdf([
            "Synthetic invoice INV-1001 Amount 125.00",
            "Synthetic resume Candidate Example Education Analyst",
        ]))
        self.assertEqual(validate_pdf(str(self.path), max_pages=2), 2)
        pages = extract_page_text_from_pdf(str(self.path), max_pages=2)
        self.assertIn("INV-1001", pages[0])
        self.assertIn("Education", pages[1])

    def test_invalid_and_corrupt_pdf_are_rejected(self):
        for payload in (b"", b"not a PDF", b"%PDF-1.4\nincomplete"):
            with self.subTest(payload=payload):
                self.path.write_bytes(payload)
                with self.assertRaises(PDFValidationError):
                    validate_pdf(str(self.path))

    def test_page_limit_is_enforced(self):
        self.path.write_bytes(make_pdf(["Page one", "Page two"]))
        with self.assertRaisesRegex(PDFValidationError, "maximum of 1 pages"):
            validate_pdf(str(self.path), max_pages=1)


if __name__ == "__main__":
    unittest.main()
