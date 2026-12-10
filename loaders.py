"""Turn an uploaded source file (.txt, .pdf, .docx) into plain text for the retriever.

Pure-Python readers only (pypdf, python-docx), so this works on Streamlit Cloud with no
system packages. Legacy binary Word files (.doc) are not supported: re-save them as .docx.
"""
from __future__ import annotations

import io
import os

from docx import Document
from pypdf import PdfReader

SUPPORTED_TYPES = ["txt", "pdf", "docx"]


class UnreadableSource(ValueError):
    """The file was read, but it has no usable text (e.g. a scanned PDF)."""


def _from_txt(data: bytes) -> str:
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", "ignore")


def _from_pdf(data: bytes) -> str:
    reader = PdfReader(io.BytesIO(data))
    if reader.is_encrypted:
        try:
            reader.decrypt("")  # many "protected" PDFs only restrict copying/printing
        except Exception as e:
            raise UnreadableSource("This PDF is password-protected.") from e
    return "\n\n".join((page.extract_text() or "") for page in reader.pages)


def _from_docx(data: bytes) -> str:
    doc = Document(io.BytesIO(data))
    parts = [p.text for p in doc.paragraphs]
    for table in doc.tables:
        for row in table.rows:
            parts.append(" | ".join(cell.text for cell in row.cells))
    return "\n".join(parts)


def extract_text(filename: str, data: bytes) -> str:
    """Return the text of an uploaded file, chosen by its extension."""
    ext = os.path.splitext(filename)[1].lower().lstrip(".")
    if ext == "txt":
        text = _from_txt(data)
    elif ext == "pdf":
        text = _from_pdf(data)
    elif ext == "docx":
        text = _from_docx(data)
    elif ext == "doc":
        raise UnreadableSource("Old .doc files aren't supported. Open it in Word and save as .docx.")
    else:
        raise UnreadableSource(f"Unsupported file type: .{ext}")

    if not text.strip():
        hint = " It may be a scanned PDF (images only), which has no selectable text." if ext == "pdf" else ""
        raise UnreadableSource(f"No text could be found in {filename}.{hint}")
    return text
