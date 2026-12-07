"""Shared binary-document extraction for research sources.

The HTML extractor handles web pages; this module adds PDF documents so every
research agent records evidence the same way: text, metadata, page references
and simple tables. Scanned PDFs are reported honestly - no OCR is available on
the zero-cost deployment, so they are marked as unreadable instead of being
silently treated as empty pages.
"""

import io
import re
from dataclasses import dataclass, field

PDF_MAGIC = b"%PDF-"
MAX_PDF_BYTES = 8_000_000

_CELL_SPLIT = re.compile(r"\s{2,}|\t")


@dataclass
class PdfPage:
    number: int
    text: str
    has_images: bool = False


@dataclass
class ExtractedPdf:
    title: str | None
    text: str
    pages: list[PdfPage] = field(default_factory=list)
    metadata: dict[str, str] = field(default_factory=dict)
    tables: list[list[list[str]]] = field(default_factory=list)
    status: str = "extracted"  # extracted | scanned | failed
    detail: str | None = None

    @property
    def page_count(self) -> int:
        return len(self.pages)


def is_pdf(url: str, content_type: str | None = None, head: bytes = b"") -> bool:
    """Detect PDFs by magic bytes, content type or URL extension."""
    if head.startswith(PDF_MAGIC):
        return True
    if content_type and "application/pdf" in content_type.lower():
        return True
    return url.lower().split("?")[0].endswith(".pdf")


def _table_rows(text: str) -> list[list[str]]:
    rows: list[list[str]] = []
    for line in text.splitlines():
        cells = [cell.strip() for cell in _CELL_SPLIT.split(line.strip()) if cell.strip()]
        if len(cells) >= 2:
            rows.append(cells)
    return rows


def _tables_from_pages(pages: list[PdfPage]) -> list[list[list[str]]]:
    """Group consecutive multi-column rows into tables (heuristic, per page)."""
    tables: list[list[list[str]]] = []
    current: list[list[str]] = []
    for page in pages:
        for line in page.text.splitlines():
            cells = [cell.strip() for cell in _CELL_SPLIT.split(line.strip()) if cell.strip()]
            if len(cells) >= 2:
                current.append(cells)
                continue
            if len(current) >= 2:
                tables.append(current)
            current = []
    if len(current) >= 2:
        tables.append(current)
    return tables


def extract_pdf(raw: bytes, url: str = "") -> ExtractedPdf:
    """Extract text, metadata, page references and tables from PDF bytes.

    Never raises: unreadable documents return ``status="failed"`` with a short
    reason, and image-only documents return ``status="scanned"``.
    """
    try:
        from pypdf import PdfReader
    except ImportError:  # pragma: no cover - dependency is declared in requirements
        return ExtractedPdf(None, "", status="failed", detail="PDF support is not installed.")

    try:
        reader = PdfReader(io.BytesIO(raw[:MAX_PDF_BYTES]))
        if reader.is_encrypted:
            try:
                reader.decrypt("")
            except Exception:
                return ExtractedPdf(None, "", status="failed", detail="PDF is password protected.")

        metadata: dict[str, str] = {}
        for key, value in (reader.metadata or {}).items():
            if value is None:
                continue
            metadata[key.lstrip("/")] = str(value)

        pages: list[PdfPage] = []
        for number, page in enumerate(reader.pages, start=1):
            text = (page.extract_text() or "").strip()
            try:
                has_images = bool(page.images)
            except Exception:
                has_images = False
            pages.append(PdfPage(number=number, text=text, has_images=has_images))

        embedded_chars = sum(len(page.text) for page in pages)
        if embedded_chars == 0:
            return ExtractedPdf(
                title=metadata.get("Title") or None,
                text="",
                pages=pages,
                metadata=metadata,
                tables=[],
                status="scanned",
                detail="No embedded text (scanned document); OCR is not available.",
            )

        # Page markers keep page references traceable in evidence excerpts.
        text = "\n\n".join(f"[page {page.number}]\n{page.text}" for page in pages if page.text)
        return ExtractedPdf(
            title=metadata.get("Title") or None,
            text=text,
            pages=pages,
            metadata=metadata,
            tables=_tables_from_pages(pages),
            status="extracted",
        )
    except Exception as exc:  # corrupt or unsupported PDF
        return ExtractedPdf(None, "", status="failed", detail=str(exc)[:300] or "PDF could not be read.")
