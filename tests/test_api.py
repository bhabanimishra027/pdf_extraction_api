import base64
import asyncio
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import main
from app.services.ocr_service import OCRProcessingError
from app.services.parser import GeminiRequestError
from tests.pdf_helpers import make_pdf


class PDFAPITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Selector loops avoid Proactor self-pipe hangs in some Windows Python builds.
        if sys.platform == "win32" and hasattr(asyncio, "WindowsSelectorEventLoopPolicy"):
            asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
        cls.temp_uploads = tempfile.TemporaryDirectory()
        main.UPLOAD_DIR = cls.temp_uploads.name
        cls.client = TestClient(main.app)

    @classmethod
    def tearDownClass(cls):
        cls.temp_uploads.cleanup()

    def test_text_invoice_and_dynamic_keyword_preserve_response_fields(self):
        invoice = make_pdf(["INVOICE 2041 Total 125.00 Supplier Example Ltd"])
        with patch.object(main, "extract_data_with_llm", return_value={"title": "Invoice", "important_details": {"invoice_number": "2041"}}) as llm:
            response = self.client.post("/parse-pdf", files={"file": ("invoice.pdf", invoice, "application/pdf")}, data={"keyword": "total"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.json()), {"status", "upload_mode", "filename", "document_type", "keyword", "extracted_data", "preview_text"})
        self.assertEqual(response.json()["document_type"], "text_pdf")
        llm.assert_called_once()
        self.assertEqual(llm.call_args.args[1], "total")

    def test_keyword_mode_keeps_api_envelope_and_returns_only_keyword_data(self):
        invoice = make_pdf(["INVOICE total amount 15000 supplier Example invoice INV-44"])
        with patch.object(main, "extract_data_with_llm", return_value={"total_amount": "15000"}) as llm:
            response = self.client.post("/parse-pdf", files={"file": ("invoice.pdf", invoice, "application/pdf")}, data={"keyword": "total_amount"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "success")
        self.assertEqual(response.json()["keyword"], "total_amount")
        self.assertEqual(response.json()["extracted_data"], {"total_amount": "15000"})
        self.assertEqual(response.json()["preview_text"], "15000")
        llm.assert_called_once()

    def test_resume_base64_route_and_unsafe_filename(self):
        resume = make_pdf(["RESUME Jane Example Education Computer Science Experience Analyst"])
        original_upload_dir = main.UPLOAD_DIR
        with tempfile.TemporaryDirectory() as traversal_root:
            isolated_upload_dir = Path(traversal_root, "isolated", "uploads")
            isolated_upload_dir.mkdir(parents=True, exist_ok=True)
            main.UPLOAD_DIR = str(isolated_upload_dir)
            try:
                with patch.object(main, "extract_data_with_llm", return_value={"title": "Resume", "important_details": {"candidate_name": "Jane Example"}}):
                    response = self.client.post("/parse-pdf-base64", json={
                        "filename": "../../outside.pdf",
                        "pdf_data": base64.b64encode(resume).decode(),
                        "keyword": "education",
                    })
            finally:
                main.UPLOAD_DIR = original_upload_dir
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["filename"], "outside.pdf")
            self.assertFalse(Path(traversal_root, "outside.pdf").exists())

    def test_binary_upload(self):
        with patch.object(main, "extract_data_with_llm", return_value={"title": "Receipt"}):
            response = self.client.post("/parse-pdf-binary", content=make_pdf(["RECEIPT Amount 12.50"]), headers={"Content-Type": "application/pdf"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["upload_mode"], "binary")

    def test_scanned_and_mixed_pdf_ocr_only_pages_without_text(self):
        scanned = make_pdf([""])
        with patch.object(main, "extract_text_for_pages_using_ocr", return_value={0: "OCR extracted synthetic receipt amount 12.50"}) as ocr, patch.object(main, "extract_data_with_llm", return_value={"title": "Receipt"}):
            response = self.client.post("/parse-pdf", files={"file": ("scan.pdf", scanned, "application/pdf")})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["document_type"], "scanned_pdf")
        ocr.assert_called_once()

        mixed = make_pdf(["Embedded text page with enough content to avoid OCR.", ""])
        with patch.object(main, "extract_text_for_pages_using_ocr", return_value={1: "OCR scanned page content"}) as ocr, patch.object(main, "extract_data_with_llm", return_value={"title": "Mixed"}):
            response = self.client.post("/parse-pdf", files={"file": ("mixed.pdf", mixed, "application/pdf")})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["document_type"], "text_pdf")
        self.assertEqual(ocr.call_args.args[1], [1])
        self.assertIn("OCR scanned page content", response.json()["preview_text"])

    def test_empty_invalid_and_corrupt_pdfs(self):
        empty = self.client.post("/parse-pdf-binary", content=b"")
        invalid = self.client.post("/parse-pdf-binary", content=b"not a pdf")
        corrupt = self.client.post("/parse-pdf-binary", content=b"%PDF-1.4\nnot a complete document")
        self.assertEqual(empty.status_code, 422)
        self.assertEqual(invalid.status_code, 422)
        self.assertEqual(corrupt.status_code, 422)

    def test_wrong_extension_and_oversized_upload(self):
        wrong = self.client.post("/parse-pdf", files={"file": ("notes.txt", b"text", "text/plain")})
        self.assertEqual(wrong.status_code, 415)
        original_limit = main.MAX_UPLOAD_BYTES
        main.MAX_UPLOAD_BYTES = 64
        try:
            oversized = self.client.post("/parse-pdf-binary", content=b"%PDF-" + b"x" * 100)
        finally:
            main.MAX_UPLOAD_BYTES = original_limit
        self.assertEqual(oversized.status_code, 413)

    def test_gemini_and_ocr_errors_are_http_errors(self):
        with patch.object(main, "extract_data_with_llm", side_effect=GeminiRequestError("Gemini request failed", 503)):
            response = self.client.post("/parse-pdf", files={"file": ("invoice.pdf", make_pdf(["Invoice total 12.50"]), "application/pdf")})
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["status"], "error")

        with patch.object(main, "extract_text_for_pages_using_ocr", side_effect=OCRProcessingError("OCR unavailable")):
            response = self.client.post("/parse-pdf", files={"file": ("scan.pdf", make_pdf([""]), "application/pdf")})
        self.assertEqual(response.status_code, 503)

    def test_temporary_upload_is_removed_after_success(self):
        with patch.object(main, "extract_data_with_llm", return_value={"title": "Test"}):
            response = self.client.post("/parse-pdf", files={"file": ("invoice.pdf", make_pdf(["Invoice total 12.50"]), "application/pdf")})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(Path(self.temp_uploads.name).iterdir()), [])


if __name__ == "__main__":
    unittest.main()
