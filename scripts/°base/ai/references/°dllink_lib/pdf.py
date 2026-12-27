from __future__ import annotations

import io

from .models import DownloadError, Response


PDF_MAGIC = b"%PDF-"


def looks_pdf(response: Response) -> bool:
    if "application/pdf" in response.content_type.lower():
        return True
    # end if
    return response.content.lstrip()[:5] == PDF_MAGIC
# end def


def pdf_to_markdown(content: bytes) -> str:
    try:
        from pypdf import PdfReader  # type: ignore
    except ImportError as exc:
        raise DownloadError("PDF conversion needs `pypdf` (run via `uv run --script` or `pip install pypdf`).") from exc
    # end try
    try:
        reader = PdfReader(io.BytesIO(content))
        if reader.is_encrypted and not reader.decrypt(""):
            raise DownloadError("PDF is password protected.")
        # end if
        pages = [(page.extract_text() or "").strip() for page in reader.pages]
    except DownloadError:
        raise
    except Exception as exc:
        raise DownloadError(f"could not read PDF: {exc}") from exc
    # end try
    if not any(pages):
        raise DownloadError("PDF contains no extractable text (scanned image? OCR is not supported).")
    # end if
    sections = [f"<!-- page {number} -->\n\n{text}" for number, text in enumerate(pages, start=1) if text]
    return "\n\n".join(sections).strip() + "\n"
# end def
