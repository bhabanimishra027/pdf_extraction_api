import base64
import binascii
import json
import os
import tempfile
import uuid
from typing import BinaryIO

from dotenv import load_dotenv
from fastapi import (FastAPI, File, Form, Request, UploadFile)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field
from starlette.types import ASGIApp, Receive, Scope, Send

from app.services.ocr_service import OCRProcessingError, extract_text_for_pages_using_ocr
from app.services.parser import (GeminiRequestError, clean_text, extract_data_with_llm)
from app.services.pdf_extractor import (extract_page_text_from_pdf, validate_pdf)

load_dotenv()

UPLOAD_DIR = os.getenv("UPLOAD_DIR", "uploads")
MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_BYTES", str(20 * 1024 * 1024)))
MAX_PDF_PAGES = int(os.getenv("MAX_PDF_PAGES", "100"))
MIN_PAGE_TEXT_CHARS = int(os.getenv("MIN_PAGE_TEXT_CHARS", "25"))
MAX_BASE64_CHARS = ((MAX_UPLOAD_BYTES + 2) // 3) * 4
MAX_REQUEST_BYTES = MAX_BASE64_CHARS + 64 * 1024

app = FastAPI(
    title="PDF Information Extraction API",
    description="Upload PDFs and extract structured information using OCR and LLM",
    version="1.0.0"
)


class RequestBodyLimitMiddleware:
    """Bound request buffering before FastAPI parses multipart or JSON bodies."""

    def __init__(self, app: ASGIApp, max_bytes: int):
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        if scope["type"] != "http" or scope.get("method") not in {"POST", "PUT", "PATCH"}:
            await self.app(scope, receive, send)
            return
        headers = dict(scope.get("headers", []))
        content_length = headers.get(b"content-length")
        if content_length:
            try:
                if int(content_length) > self.max_bytes:
                    await JSONResponse(
                        status_code=413,
                        content={"status": "error", "message": "Request exceeds the maximum upload size"},
                    )(scope, receive, send)
                    return
            except ValueError:
                await JSONResponse(status_code=400, content={"status": "error", "message": "Invalid Content-Length"})(scope, receive, send)
                return

        buffered = []
        total = 0
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            if message["type"] != "http.request":
                continue
            total += len(message.get("body", b""))
            if total > self.max_bytes:
                await JSONResponse(
                    status_code=413,
                    content={"status": "error", "message": "Request exceeds the maximum upload size"},
                )(scope, receive, send)
                return
            buffered.append(message)
            if not message.get("more_body", False):
                break

        async def replay_receive():
            if buffered:
                return buffered.pop(0)
            return await receive()

        await self.app(scope, replay_receive, send)


app.add_middleware(RequestBodyLimitMiddleware, max_bytes=MAX_REQUEST_BYTES)
app.mount("/static", StaticFiles(directory="app/static"), name="static")
templates = Jinja2Templates(directory="app/templates")

cors_origins = [origin.strip() for origin in os.getenv("CORS_ORIGINS", "").split(",") if origin.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
)

os.makedirs(UPLOAD_DIR, exist_ok=True)


class Base64PDFRequest(BaseModel):
    filename: str = Field(min_length=1, max_length=255)
    pdf_data: str = Field(min_length=1, max_length=MAX_BASE64_CHARS)
    keyword: str = Field(default="", max_length=500)


def _error(message: str, status_code: int) -> JSONResponse:
    return JSONResponse(status_code=status_code, content={"status": "error", "message": message})


def _safe_display_filename(filename: str) -> str:
    # The supplied name is metadata only; temporary paths always use random names.
    normalized = filename.replace("\\", "/")
    return normalized.rsplit("/", 1)[-1][:255]


def _write_limited(source: BinaryIO, target_path: str) -> int:
    total = 0
    with open(target_path, "wb") as target:
        while True:
            chunk = source.read(1024 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if total > MAX_UPLOAD_BYTES:
                raise ValueError("PDF exceeds the maximum upload size")
            target.write(chunk)
    return total


async def _write_request_limited(request: Request, target_path: str) -> int:
    total = 0
    with open(target_path, "wb") as target:
        async for chunk in request.stream():
            total += len(chunk)
            if total > MAX_UPLOAD_BYTES:
                raise ValueError("PDF exceeds the maximum upload size")
            target.write(chunk)
    return total


def _extract_document(file_path: str):
    page_texts = extract_page_text_from_pdf(file_path, max_pages=MAX_PDF_PAGES)
    page_indexes_for_ocr = [
        index for index, page_text in enumerate(page_texts)
        if len(page_text.strip()) < MIN_PAGE_TEXT_CHARS
    ]
    try:
        ocr_text = extract_text_for_pages_using_ocr(file_path, page_indexes_for_ocr) if page_indexes_for_ocr else {}
    except OCRProcessingError:
        if not any(text.strip() for text in page_texts):
            raise
        ocr_text = {}
    combined = "\n".join(
        ocr_text.get(index) or page_texts[index]
        for index in range(len(page_texts))
    )
    document_type = "text_pdf" if any(text.strip() for text in page_texts) else "scanned_pdf"
    if not combined.strip():
        raise ValueError("No readable text could be extracted from the PDF")
    return clean_text(combined), document_type


def _process_pdf(file_path: str, display_filename: str, upload_mode: str, keyword: str):
    extracted_text, document_type = _extract_document(file_path)
    normalized_keyword = keyword.strip()
    data = extract_data_with_llm(extracted_text, normalized_keyword)
    if normalized_keyword:
        preview_value = data.get(normalized_keyword, data.get("message", "")) if isinstance(data, dict) else ""
        preview_text = preview_value if isinstance(preview_value, str) else json.dumps(preview_value, ensure_ascii=False)
    else:
        preview_text = extracted_text[:1000]
    return {
        "status": "success",
        "upload_mode": upload_mode,
        "filename": display_filename,
        "document_type": document_type,
        "keyword": keyword if normalized_keyword else None,
        "extracted_data": data,
        "preview_text": preview_text[:1000]
    }


def _failure_response(error: Exception):
    if isinstance(error, OCRProcessingError):
        return _error(str(error), 503)
    if isinstance(error, GeminiRequestError):
        return _error(str(error), error.http_status)
    if isinstance(error, ValueError):
        message = str(error)
        if "maximum upload size" in message:
            return _error(message, 413)
        if "Only PDF" in message:
            return _error(message, 415)
        if "Gemini API" in message:
            return _error(message, 503)
        return _error(message, 422)
    if isinstance(error, OSError):
        return _error("PDF processing failed because a required file or system resource was unavailable", 503)
    return _error("PDF processing failed", 500)


def _temporary_pdf():
    handle = tempfile.NamedTemporaryFile(mode="wb", suffix=".pdf", prefix="pdf-", dir=UPLOAD_DIR, delete=False)
    handle.close()
    return handle.name


@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
    return templates.TemplateResponse(request=request, name="index.html")


@app.post("/parse-pdf")
async def parse_pdf(file: UploadFile = File(...), keyword: str = Form("")):
    file_path = None
    try:
        filename = file.filename or "upload.pdf"
        if not filename.lower().endswith(".pdf"):
            return _error("Only PDF files are allowed", 415)
        file_path = _temporary_pdf()
        size = _write_limited(file.file, file_path)
        if not size:
            return _error("No PDF data received", 422)
        validate_pdf(file_path, MAX_PDF_PAGES)
        return _process_pdf(file_path, _safe_display_filename(filename), "form-data", keyword)
    except Exception as error:
        return _failure_response(error)
    finally:
        await file.close()
        if file_path and os.path.exists(file_path):
            os.remove(file_path)


@app.post("/parse-pdf-binary")
async def parse_pdf_binary(request: Request, keyword: str = ""):
    file_path = None
    try:
        content_length = request.headers.get("content-length")
        if content_length and int(content_length) > MAX_UPLOAD_BYTES:
            return _error("PDF exceeds the maximum upload size", 413)
        file_path = _temporary_pdf()
        size = await _write_request_limited(request, file_path)
        if not size:
            return _error("No PDF data received", 422)
        validate_pdf(file_path, MAX_PDF_PAGES)
        return _process_pdf(file_path, f"{uuid.uuid4()}.pdf", "binary", keyword)
    except Exception as error:
        return _failure_response(error)
    finally:
        if file_path and os.path.exists(file_path):
            os.remove(file_path)


@app.post("/parse-pdf-base64")
async def parse_pdf_base64(request_data: Base64PDFRequest):
    file_path = None
    try:
        try:
            pdf_bytes = base64.b64decode(request_data.pdf_data, validate=True)
        except (binascii.Error, ValueError):
            return _error("pdf_data must contain valid base64-encoded PDF bytes", 422)
        if len(pdf_bytes) > MAX_UPLOAD_BYTES:
            return _error("PDF exceeds the maximum upload size", 413)
        if not pdf_bytes:
            return _error("No PDF data received", 422)
        file_path = _temporary_pdf()
        with open(file_path, "wb") as target:
            target.write(pdf_bytes)
        validate_pdf(file_path, MAX_PDF_PAGES)
        return _process_pdf(file_path, _safe_display_filename(request_data.filename), "base64", request_data.keyword)
    except Exception as error:
        return _failure_response(error)
    finally:
        if file_path and os.path.exists(file_path):
            os.remove(file_path)
