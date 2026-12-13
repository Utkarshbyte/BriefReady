import io
import re
from pathlib import Path
from docx import Document
from docx.oxml.table import CT_Tbl
from docx.oxml.text.paragraph import CT_P
from docx.table import Table
from docx.text.paragraph import Paragraph
from pypdf import PdfReader

SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".md", ".markdown", ".txt"}
MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB
MIN_EXTRACTED_CHARS = 5
MAX_EXTRACTED_CHARS = 50000


class DocumentParseError(Exception):
    """Raised when an uploaded client document cannot be validated or parsed."""

    def __init__(self, code: str, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


def _normalize_extracted_text(raw: str) -> str:
    text = raw.replace("\r\n", "\n").replace("\r", "\n")
    text = "\n".join(line.rstrip() for line in text.split("\n"))
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _extract_pdf(content: bytes) -> str:
    try:
        reader = PdfReader(io.BytesIO(content))
        if reader.is_encrypted:
            try:
                decrypted = reader.decrypt("")
            except Exception as exc:
                raise DocumentParseError(
                    "PARSE_ERROR",
                    "This PDF is password-protected and cannot be parsed.",
                    status_code=422,
                ) from exc
            if not decrypted:
                raise DocumentParseError(
                    "PARSE_ERROR",
                    "This PDF is password-protected and cannot be parsed.",
                    status_code=422,
                )

        pages: list[str] = []
        for page in reader.pages:
            page_text = (page.extract_text() or "").strip()
            if page_text:
                pages.append(page_text)
        return "\n\n".join(pages)
    except DocumentParseError:
        raise
    except Exception as exc:
        raise DocumentParseError(
            "PARSE_ERROR",
            "Could not read this PDF file. Please ensure it is a valid, uncorrupted PDF.",
            status_code=422,
        ) from exc


def _extract_docx(content: bytes) -> str:
    try:
        doc = Document(io.BytesIO(content))
        blocks: list[str] = []
        for child in doc.element.body.iterchildren():
            if isinstance(child, CT_P):
                text = Paragraph(child, doc).text.strip()
                if text:
                    blocks.append(text)
            elif isinstance(child, CT_Tbl):
                table = Table(child, doc)
                for row in table.rows:
                    seen_tc_ids: set[int] = set()
                    row_cells: list[str] = []
                    for cell in row.cells:
                        tc_id = id(cell._tc)
                        if tc_id in seen_tc_ids:
                            continue
                        seen_tc_ids.add(tc_id)
                        cell_text = " ".join(part.strip() for part in cell.text.splitlines() if part.strip())
                        if cell_text:
                            row_cells.append(cell_text)
                    if row_cells:
                        blocks.append(" | ".join(row_cells))
        return "\n\n".join(blocks)
    except DocumentParseError:
        raise
    except Exception as exc:
        raise DocumentParseError(
            "PARSE_ERROR",
            "Could not read this DOCX file. Please ensure it is a valid Word (.docx) document.",
            status_code=422,
        ) from exc


def _extract_text_bytes(content: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise DocumentParseError(
        "PARSE_ERROR",
        "Could not decode text from this file. Please save it as UTF-8.",
        status_code=422,
    )


def extract_text_from_upload(filename: str | None, content: bytes) -> tuple[str, str]:
    """Parse an uploaded .pdf, .docx, .md, or .txt specification into normalized text.

    Returns a tuple of (extracted_text, normalized_file_type).
    """
    safe_name = (filename or "").strip()
    ext = Path(safe_name).suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        allowed = ", ".join(sorted(SUPPORTED_EXTENSIONS))
        raise DocumentParseError(
            "UNSUPPORTED_FILE_TYPE",
            f"Unsupported file type '{ext or 'unknown'}'. Supported formats: {allowed}.",
            status_code=400,
        )

    if not content:
        raise DocumentParseError(
            "EMPTY_DOCUMENT",
            "The uploaded file is empty.",
            status_code=400,
        )

    if len(content) > MAX_UPLOAD_BYTES:
        max_mb = MAX_UPLOAD_BYTES // (1024 * 1024)
        raise DocumentParseError(
            "FILE_TOO_LARGE",
            f"File exceeds the {max_mb} MB upload limit.",
            status_code=413,
        )

    if ext == ".pdf":
        raw_text = _extract_pdf(content)
        file_type = "pdf"
    elif ext == ".docx":
        raw_text = _extract_docx(content)
        file_type = "docx"
    else:
        raw_text = _extract_text_bytes(content)
        file_type = "md" if ext in {".md", ".markdown"} else "txt"

    normalized = _normalize_extracted_text(raw_text)
    if len(normalized) < MIN_EXTRACTED_CHARS:
        raise DocumentParseError(
            "EMPTY_DOCUMENT",
            "No readable text could be extracted from this file. If it is a scanned PDF, please paste the text instead.",
            status_code=422,
        )

    if len(normalized) > MAX_EXTRACTED_CHARS:
        raise DocumentParseError(
            "DOCUMENT_TOO_LARGE",
            f"Extracted text is {len(normalized):,} characters, which exceeds the {MAX_EXTRACTED_CHARS:,}-character limit.",
            status_code=422,
        )

    return normalized, file_type
