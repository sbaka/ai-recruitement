import io
import logging
import re
import zipfile
from pathlib import Path

from pypdf import PdfReader

logging.getLogger("pypdf").setLevel(logging.ERROR)  # broken PDFs are expected; we just return ""


def extract_text(name, content):
    """Plain text of a CV for the AI. Returns "" when we cannot read it (e.g. old .doc files)."""
    suffix = Path(name).suffix.lower()
    try:
        if suffix == ".pdf":
            pages = PdfReader(io.BytesIO(content)).pages
            text = "\n".join(page.extract_text() or "" for page in pages)
        elif suffix == ".docx":
            with zipfile.ZipFile(io.BytesIO(content)) as archive:
                xml = archive.read("word/document.xml").decode("utf-8", "ignore")
            text = re.sub(r"<[^>]+>", " ", xml.replace("</w:p>", "\n"))
        else:
            return ""
    except Exception:
        return ""
    return text.strip()[:20000]
