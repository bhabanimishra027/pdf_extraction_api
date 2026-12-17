import unittest
from unittest.mock import Mock, patch

from app.services.ocr_service import OCRProcessingError, extract_text_for_pages_using_ocr, verify_ocr_tools


class OCRServiceTests(unittest.TestCase):
    def test_only_requested_pages_are_rendered_and_recognized(self):
        image = Mock()
        with patch("app.services.ocr_service.verify_ocr_tools"), patch("app.services.ocr_service.convert_from_path", return_value=[image]) as render, patch("app.services.ocr_service.pytesseract.image_to_string", return_value="Synthetic OCR page") as recognize:
            result = extract_text_for_pages_using_ocr("synthetic.pdf", [2])
        self.assertEqual(result, {2: "Synthetic OCR page"})
        render.assert_called_once_with("synthetic.pdf", first_page=3, last_page=3, poppler_path=None)
        recognize.assert_called_once_with(image)
        image.close.assert_called_once()

    def test_missing_system_tools_are_reported(self):
        with patch("app.services.ocr_service.shutil.which", return_value=None):
            with self.assertRaisesRegex(OCRProcessingError, "Tesseract.*Poppler"):
                verify_ocr_tools()

    def test_ocr_failure_is_reported_as_processing_error(self):
        with patch("app.services.ocr_service.verify_ocr_tools"), patch("app.services.ocr_service.convert_from_path", side_effect=RuntimeError("renderer failure")):
            with self.assertRaises(OCRProcessingError):
                extract_text_for_pages_using_ocr("synthetic.pdf", [0])


if __name__ == "__main__":
    unittest.main()
