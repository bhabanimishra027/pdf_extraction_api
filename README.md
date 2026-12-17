# PDF Information Extraction API (Version 1)

FastAPI service for extracting structured information from text PDFs, scanned PDFs, and mixed PDFs. It uses pdfplumber for embedded text, Tesseract OCR through pdf2image/Poppler for pages with little or no text, and Google Gemini for dynamic document understanding. The three original upload endpoints and their successful response fields are retained.

## Features

- Text, scanned, and mixed-content PDF extraction.
- Dynamic document identification and keyword-focused extraction; fields are chosen from document contents.
- Mutually exclusive extraction modes: normal mode returns dynamic document details; keyword mode returns only the requested keyword result.
- Structured JSON output with a text preview.
- Multipart, raw binary, and base64 upload modes.
- Existing browser UI, Docker deployment, and Render deployment.
- Request size and page-count limits, server-generated temporary filenames, and cleanup after processing.

## Architecture

```text
Browser or API client
  -> FastAPI upload endpoint
  -> PDF validation and page count limit (pdfplumber)
  -> Embedded text per page; OCR fallback for pages with little text
     (pdf2image + Poppler + Tesseract)
  -> Gemini gemini-2.5-flash-lite with JSON response mode
  -> validated JSON and original response envelope
```

Main code is in `app/main.py`; PDF, OCR, and Gemini services are in `app/services/`. The static browser client is served by FastAPI from `app/static/` and `app/templates/`.

## Requirements

- Python 3.11 (the Docker image uses Python 3.11).
- Python packages in `requirements.txt`.
- Tesseract OCR and Poppler (`pdftoppm`/`pdfinfo`) for scanned pages.
- A Google Gemini API key for structured AI extraction.

Docker installs Tesseract and Poppler. On Windows, install both tools separately and ensure their executables are on `PATH`. On Debian/Ubuntu, install `tesseract-ocr` and `poppler-utils`.

## Configuration

Copy `.env.example` to `.env` and set `GEMINI_API_KEY`. Never commit `.env` or paste its key into source code. In Render, set the key as a secret environment variable in the service settings.

| Variable | Default | Meaning |
|---|---:|---|
| `GEMINI_API_KEY` | unset | Gemini credential; required for AI extraction |
| `CORS_ORIGINS` | empty | Comma-separated browser origins; empty allows same-origin use only |
| `MAX_UPLOAD_BYTES` | `20971520` | Maximum decoded PDF size (20 MiB) |
| `MAX_PDF_PAGES` | `100` | Maximum PDF page count |
| `MIN_PAGE_TEXT_CHARS` | `25` | Pages below this extracted text length are sent through OCR |
| `MAX_GEMINI_INPUT_CHARS` | `120000` | Maximum extracted characters sent to Gemini; longer text keeps the beginning and end |
| `POPPLER_PATH` | unset | Optional Poppler executable directory, useful on Windows |
| `UPLOAD_DIR` | `uploads` | Temporary processing directory; files are removed after each request |

The request model caps base64 payloads for the default 20 MiB setting. If increasing `MAX_UPLOAD_BYTES`, update the `Base64PDFRequest.pdf_data` model limit in `app/main.py` as well.

## Local setup

```powershell
python -m venv venv
venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
# Edit .env and set GEMINI_API_KEY
python -m uvicorn app.main:app --reload
```

Open `http://127.0.0.1:8000/` for the browser interface and `http://127.0.0.1:8000/docs` for interactive API docs.

## API endpoints

### `POST /parse-pdf`

Multipart form fields: `file` (PDF) and optional `keyword`.

```powershell
curl.exe -F "file=@sample.pdf" -F "keyword=total" http://127.0.0.1:8000/parse-pdf
```

### `POST /parse-pdf-binary`

Raw PDF bytes in the body; optional `keyword` query parameter.

```powershell
curl.exe --data-binary "@sample.pdf" -H "Content-Type: application/pdf" "http://127.0.0.1:8000/parse-pdf-binary?keyword=total"
```

### `POST /parse-pdf-base64`

JSON body with `filename`, `pdf_data` (base64), and optional `keyword`:

```json
{
  "filename": "sample.pdf",
  "pdf_data": "JVBERi0xLjQ...",
  "keyword": "total"
}
```

Successful endpoints retain the Version 1 envelope:

```json
{
  "status": "success",
  "upload_mode": "form-data",
  "filename": "sample.pdf",
  "document_type": "text_pdf",
  "keyword": "total",
  "extracted_data": {
    "title": "Invoice",
    "headings": [],
    "important_details": {"total_amount": "125.00"},
    "itemized_data": {},
    "keyword_result": "125.00"
  },
  "preview_text": "Invoice ..."
}
```

When `keyword` is supplied, `extracted_data` contains only the requested key. If no match is found, it contains a clear message instead:

```json
{
  "status": "success",
  "keyword": "total_amount",
  "extracted_data": {"total_amount": "15000"}
}
```

The existing response envelope metadata remains for compatibility. In keyword mode, `preview_text` is limited to the matching value/message instead of exposing the full document preview.

Error responses use an appropriate HTTP status with `{"status":"error","message":"..."}`. Common statuses include 413 (size limit), 415 (wrong form filename type), 422 (invalid/empty/corrupt PDF), 503 (Gemini configuration/quota or OCR system tool issue), and 502/504 (Gemini response/timeout).

## Tests

Synthetic PDFs are generated in memory; no user documents or personal data are used. Run:

```powershell
python -m unittest discover -s tests -v
```

## Docker

```powershell
docker build -t pdf-extraction-api-v1 .
docker run --rm -p 10000:10000 -e GEMINI_API_KEY=your_key pdf-extraction-api-v1
```

The image installs Tesseract and Poppler, excludes local secrets/documents through `.dockerignore`, and listens on Render's `PORT` when supplied.

## Render

The checked-in `render.yaml` builds the existing Dockerfile so Python packages and OCR system packages are installed together. Set `GEMINI_API_KEY` in the Render dashboard. Set `CORS_ORIGINS` only when a separate browser origin needs access; the included frontend uses same-origin requests.

## Security and data handling

- Uploads are capped at 20 MiB and 100 pages by default and validated before extraction.
- Client filenames are metadata only; temporary processing paths are random and removed after each request.
- CORS is same-origin by default and does not allow credentialed cross-origin requests.
- The API is unauthenticated. Add marketplace-level authentication, rate limits, and quotas before exposing it for paid use.
- Do not commit personal PDFs or generated payload files. Historical commits contained sensitive documents and an environment file; rotate any credential that was ever committed. Git history has not been rewritten.

## Limitations and costs

- Gemini requires network access, a configured API key, and may incur charges or quota limits under Google's current terms.
- OCR requires local Tesseract and Poppler installations and can be slower or less accurate on low-quality scans, handwriting, or unusual layouts.
- Large page counts and complex PDFs are limited; document extraction quality depends on source quality and Gemini output.
- Temporary uploads are removed after synchronous request processing. There is no persistent job queue, authentication, tenant isolation, or rate limiting in Version 1.
