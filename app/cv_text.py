"""Extract plain text from an uploaded CV PDF."""

import io

from pypdf import PdfReader


class CVTextError(Exception):
    """The PDF could not be read."""


def pdf_to_text(data: bytes) -> str:
    try:
        reader = PdfReader(io.BytesIO(data))
        pages = [page.extract_text() or "" for page in reader.pages]
    except Exception as exc:
        raise CVTextError("Could not read the PDF") from exc
    return "\n".join(pages).replace("\x00", "").strip()
