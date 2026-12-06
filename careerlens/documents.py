"""Extract text in memory; no uploaded document is written to disk."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

from .profiling import MAX_TEXT_CHARS, ProfileError

MAX_FILE_BYTES = 5 * 1024 * 1024


def extract_resume_text(filename: str, content: bytes) -> str:
    if not content or len(content) > MAX_FILE_BYTES:
        raise ProfileError("请选择大小不超过 5 MB 的简历文件。")
    suffix = Path(filename).suffix.lower()
    try:
        if suffix == ".txt":
            text = content.decode("utf-8-sig")
        elif suffix == ".pdf":
            from pypdf import PdfReader
            reader = PdfReader(io.BytesIO(content))
            if reader.is_encrypted:
                raise ProfileError("暂不支持加密 PDF，请解除密码或直接粘贴文字。")
            if len(reader.pages) > 20:
                raise ProfileError("简历最多支持 20 页，请精简后上传。")
            text = "\n".join(page.extract_text() or "" for page in reader.pages)
        elif suffix == ".docx":
            with zipfile.ZipFile(io.BytesIO(content)) as package:
                if len(package.infolist()) > 2000 or sum(x.file_size for x in package.infolist()) > 30 * 1024 * 1024:
                    raise ProfileError("文档内容过大，请精简后上传。")
            from docx import Document
            document = Document(io.BytesIO(content))
            parts = [p.text for p in document.paragraphs]
            parts.extend(" | ".join(cell.text for cell in row.cells) for table in document.tables for row in table.rows)
            text = "\n".join(parts)
        else:
            raise ProfileError("支持 PDF、DOCX 和 UTF-8 TXT 文件；也可以直接粘贴文字。")
    except ProfileError:
        raise
    except Exception:
        raise ProfileError("无法读取这份文件，请换一份文件或直接粘贴简历文字。") from None
    text = text.strip()
    if len(text) < 12:
        raise ProfileError("没有识别到可用文字。扫描版简历请先转换为文字，或直接粘贴内容。")
    if len(text) > MAX_TEXT_CHARS:
        raise ProfileError(f"提取文字超过 {MAX_TEXT_CHARS:,} 字符，请精简简历。")
    return text
