import unittest
from unittest.mock import patch

from app import main


class APIPayloadTests(unittest.TestCase):
    def test_keyword_mode_keeps_envelope_but_only_exposes_matching_preview(self):
        with patch.object(main, "_extract_document", return_value=("Vendor Acme Invoice INV-45 Total 15000 Tax 500", "text_pdf")), patch.object(main, "extract_data_with_llm", return_value={"total_amount": "15000"}):
            result = main._process_pdf("unused.pdf", "invoice.pdf", "form-data", "total_amount")
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["keyword"], "total_amount")
        self.assertEqual(result["extracted_data"], {"total_amount": "15000"})
        self.assertEqual(result["preview_text"], "15000")

    def test_normal_mode_retains_dynamic_result_and_text_preview(self):
        text = "Invoice vendor and all ordinary document text"
        extracted = {"title": "Invoice", "important_details": {"vendor": "Acme", "total_amount": "15000"}}
        with patch.object(main, "_extract_document", return_value=(text, "text_pdf")), patch.object(main, "extract_data_with_llm", return_value=extracted):
            result = main._process_pdf("unused.pdf", "invoice.pdf", "form-data", "")
        self.assertIsNone(result["keyword"])
        self.assertEqual(result["extracted_data"], extracted)
        self.assertEqual(result["preview_text"], text)


if __name__ == "__main__":
    unittest.main()
