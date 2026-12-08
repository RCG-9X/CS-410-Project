"""Extract text in memory; no uploaded document is written to disk."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

from .profiling import MAX_TEXT_CHARS, ProfileError

MAX_FILE_BYTES = 5 * 1024 * 1024


def extract_resume_text(filename: str, content: bytes) -> str:
    if not content or len(content) > MAX_FILE_BYTES:
        raise ProfileError("Choose a résumé file that is 5 MB or smaller.")
    suffix = Path(filename).suffix.lower()
    try:
        if suffix == ".txt":
            text = content.decode("utf-8-sig")
        elif suffix == ".pdf":
            from pypdf import PdfReader
            reader = PdfReader(io.BytesIO(content))
            if reader.is_encrypted:
                raise ProfileError("Encrypted PDFs are unsupported. Remove the password or paste the text.")
            if len(reader.pages) > 20:
                raise ProfileError("Upload a résumé with 20 pages or fewer.")
            text = "\n".join(page.extract_text() or "" for page in reader.pages)
        elif suffix == ".docx":
            with zipfile.ZipFile(io.BytesIO(content)) as package:
                if len(package.infolist()) > 2000 or sum(x.file_size for x in package.infolist()) > 30 * 1024 * 1024:
                    raise ProfileError("This document contains too much text. Shorten it before uploading.")
            from docx import Document
            document = Document(io.BytesIO(content))
            parts = [p.text for p in document.paragraphs]
            parts.extend(" | ".join(cell.text for cell in row.cells) for table in document.tables for row in table.rows)
            text = "\n".join(parts)
        else:
            raise ProfileError("Use a PDF, DOCX, or UTF-8 TXT file, or paste the text directly.")
    except ProfileError:
        raise
    except Exception:
        raise ProfileError("Could not read this file. Choose another file or paste your résumé text.") from None
    text = text.strip()
    if len(text) < 12:
        raise ProfileError("No readable text was found. Convert the scanned résumé to text or paste the contents.")
    if len(text) > MAX_TEXT_CHARS:
        raise ProfileError(f"The extracted text exceeds {MAX_TEXT_CHARS:,} characters. Shorten your résumé.")
    return text
