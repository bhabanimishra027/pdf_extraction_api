import os
import shutil
from pathlib import Path

from pdf2image import convert_from_path
import pytesseract


class OCRProcessingError(RuntimeError):
    pass


def verify_ocr_tools():
    missing = []
    if not shutil.which("tesseract"):
        missing.append("Tesseract (tesseract)")
    poppler_path = os.getenv("POPPLER_PATH")
    for executable in ("pdftoppm", "pdfinfo"):
        found = shutil.which(executable)
        if not found and poppler_path:
            found = (Path(poppler_path) / (executable + (".exe" if os.name == "nt" else ""))).is_file()
        if not found:
            missing.append(f"Poppler ({executable})")
    if missing:
        raise OCRProcessingError("Missing OCR tools: " + ", ".join(missing) + ". Install Tesseract and Poppler and configure PATH/POPPLER_PATH.")


def extract_text_for_pages_using_ocr(pdf_path, page_indexes):
    """OCR only pages with little or no embedded text; indexes are zero based."""
    verify_ocr_tools()
    results = {}
    errors = []
    for page_index in page_indexes:
        images = []
        try:
            images = convert_from_path(
                pdf_path,
                first_page=page_index + 1,
                last_page=page_index + 1,
                poppler_path=os.getenv("POPPLER_PATH") or None,
            )
            if images:
                results[page_index] = pytesseract.image_to_string(images[0]) or ""
            else:
                results[page_index] = ""
        except Exception as error:
            errors.append(error)
        finally:
            for image in images:
                image.close()
    if errors and not any(value.strip() for value in results.values()):
        raise OCRProcessingError("OCR could not process scanned pages; verify that Tesseract and Poppler are installed") from errors[0]
    return results


def extract_text_using_ocr(pdf_path):
    """Backward-compatible helper that OCRs every page in a PDF."""
    verify_ocr_tools()
    text = []
    try:
        images = convert_from_path(pdf_path, poppler_path=os.getenv("POPPLER_PATH") or None)
        for image in images:
            try:
                text.append(pytesseract.image_to_string(image) or "")
            finally:
                image.close()
    except Exception as error:
        raise OCRProcessingError("OCR could not process the PDF; verify that Tesseract and Poppler are installed") from error
    return "\n".join(text)
