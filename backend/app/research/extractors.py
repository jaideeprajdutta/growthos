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

from app.ai.client import ImageInput, MAX_IMAGE_BYTES, sniff_image_mime, validate_image

PDF_MAGIC = b"%PDF-"
MAX_PDF_BYTES = 8_000_000
# Bounded so a decorative-heavy deck cannot exhaust memory or the vision
# budget; the first images on each document are the ones worth reading.
MAX_PDF_IMAGES = 20
# Page and text caps keep a hostile PDF from occupying a worker for minutes.
MAX_PDF_PAGES = 300
MAX_PDF_TEXT_CHARS = 2_000_000

_CELL_SPLIT = re.compile(r"\s{2,}|\t")


@dataclass
class PdfPage:
    number: int
    text: str
    has_images: bool = False


@dataclass
class PdfImage:
    """An embedded image with page/index attribution for evidence provenance."""

    page: int
    index: int
    name: str | None
    data: bytes
    mime_type: str
    width: int | None = None
    height: int | None = None


@dataclass
class ExtractedPdf:
    title: str | None
    text: str
    pages: list[PdfPage] = field(default_factory=list)
    metadata: dict[str, str] = field(default_factory=dict)
    tables: list[list[list[str]]] = field(default_factory=list)
    status: str = "extracted"  # extracted | scanned | failed
    detail: str | None = None
    images: list[PdfImage] = field(default_factory=list)
    #: Images present but rejected by the MIME/size/dimension limits.
    images_skipped: int = 0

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


def _collect_images(
    page,
    number: int,
    images: list[PdfImage],
    skipped: list[int],
) -> bool:
    """Extract one page's embedded images, enforcing the shared image limits.

    Returns whether the page has any embedded images. Invalid images are
    counted, not raised: a broken or oversized decorative asset must not
    discard the document's text.
    """
    try:
        page_images = list(page.images)
    except Exception:  # unsupported image encoding or missing decoder
        return False
    for index, embedded in enumerate(page_images, start=1):
        if len(images) >= MAX_PDF_IMAGES:
            skipped[0] += 1
            continue
        try:
            data = bytes(embedded.data or b"")
            if len(data) > MAX_IMAGE_BYTES:
                skipped[0] += 1
                continue
            mime_type = sniff_image_mime(data)
            if mime_type is None:
                skipped[0] += 1
                continue
            width, height = validate_image(ImageInput(data=data, mime_type=mime_type))
        except Exception:
            skipped[0] += 1
            continue
        images.append(
            PdfImage(
                page=number,
                index=index,
                name=(embedded.name or None),
                data=data,
                mime_type=mime_type,
                width=width,
                height=height,
            )
        )
    return bool(page_images)


def extract_pdf(raw: bytes, url: str = "") -> ExtractedPdf:
    """Extract text, metadata, page references, tables and embedded images.

    Images keep their 1-based page number and index within the page, and are
    filtered by the shared MIME/size/dimension limits. Never raises: unreadable
    documents return ``status="failed"`` with a short reason, and image-only
    documents return ``status="scanned"``.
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
        images: list[PdfImage] = []
        skipped = [0]
        total_pages = len(reader.pages)
        text_chars = 0
        text_truncated = False
        truncation_notes: list[str] = []
        if total_pages > MAX_PDF_PAGES:
            truncation_notes.append(f"Only the first {MAX_PDF_PAGES} of {total_pages} pages were read.")
        for number in range(1, min(total_pages, MAX_PDF_PAGES) + 1):
            page = reader.pages[number - 1]
            text = (page.extract_text() or "").strip()
            if text_chars + len(text) > MAX_PDF_TEXT_CHARS:
                text = text[: max(0, MAX_PDF_TEXT_CHARS - text_chars)]
                text_truncated = True
            text_chars += len(text)
            has_images = _collect_images(page, number, images, skipped)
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
                images=images,
                images_skipped=skipped[0],
            )

        if text_truncated:
            truncation_notes.append(f"Text was truncated at {MAX_PDF_TEXT_CHARS} characters.")
        # Page markers keep page references traceable in evidence excerpts.
        text = "\n\n".join(f"[page {page.number}]\n{page.text}" for page in pages if page.text)
        return ExtractedPdf(
            title=metadata.get("Title") or None,
            text=text,
            pages=pages,
            metadata=metadata,
            tables=_tables_from_pages(pages),
            status="extracted",
            detail=" ".join(truncation_notes) or None,
            images=images,
            images_skipped=skipped[0],
        )
    except Exception as exc:  # corrupt or unsupported PDF
        return ExtractedPdf(None, "", status="failed", detail=str(exc)[:300] or "PDF could not be read.")
