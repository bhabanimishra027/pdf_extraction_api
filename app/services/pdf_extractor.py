import pdfplumber


class PDFValidationError(ValueError):
    """Raised when a file is not a supported, readable PDF."""


def validate_pdf(pdf_path, max_pages=100):
    try:
        with open(pdf_path, "rb") as source:
            if b"%PDF-" not in source.read(1024):
                raise PDFValidationError("The uploaded file is not a valid PDF")
        with pdfplumber.open(pdf_path) as pdf:
            page_count = len(pdf.pages)
            if page_count == 0:
                raise PDFValidationError("The PDF contains no pages")
            if page_count > max_pages:
                raise PDFValidationError(f"PDF exceeds the maximum of {max_pages} pages")
            return page_count
    except PDFValidationError:
        raise
    except Exception as error:
        raise PDFValidationError("The PDF is corrupted or cannot be read") from error


def extract_page_text_from_pdf(pdf_path, max_pages=100):
    validate_pdf(pdf_path, max_pages)
    try:
        with pdfplumber.open(pdf_path) as pdf:
            return [(page.extract_text() or "") for page in pdf.pages]
    except Exception as error:
        raise PDFValidationError("Text extraction failed for this PDF") from error


def extract_text_from_pdf(pdf_path):
    return "\n".join(text for text in extract_page_text_from_pdf(pdf_path) if text)


def extract_tables_from_pdf(pdf_path):
    tables = []
    try:
        with pdfplumber.open(pdf_path) as pdf:
            for page in pdf.pages:
                tables.extend(table for table in page.extract_tables() if table)
    except Exception as error:
        raise PDFValidationError("Table extraction failed for this PDF") from error
    return tables
