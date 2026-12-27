"""Plain text of a PDF (KAP disclosure attachments).

Many disclosures carry their whole content in a PDF attachment ("açıklama ekte yer
almaktadır"); without the attachment text the site shows only a file name. pypdf's layout
mode keeps table columns aligned, so MKK ownership tables and similar grids stay readable
in a monospace block.

Attachments are untrusted input: the caller caps the download size, and this module caps
the page count, the size of one page's instructions and the output length. A PDF that is only scanned images yields no text
(``pages_with_text == 0``); reading those needs OCR / a vision model and is out of scope.
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

import structlog

if TYPE_CHECKING:
    from pypdf import PageObject

logger = structlog.get_logger(__name__)

PDF_MAGIC = b"%PDF-"

_BLANK_LINES_RE = re.compile(r"\n{3,}")
# Layout mode reproduces justified prose ("BU    DUYURU,    BU"). A line whose widest
# inner gap is short is prose: its gaps collapse to one space. Table rows keep their
# alignment because at least one column gap is wide.
_INNER_GAP_RE = re.compile(r"(?<=\S) {2,}(?=\S)")
_COLUMN_GAP = 6
# Decoded drawing instructions of one page. pypdf needs ~17 MB of memory per MB of them, and a
# 200 KB file can unpack to 75 MB; text pages stay far below this, vector maps do not.
_MAX_PAGE_CONTENT_BYTES = 8_000_000


class PdfTextError(ValueError):
    """The bytes are not a PDF pypdf can open (corrupt, encrypted, not a PDF)."""


@dataclass(frozen=True)
class PdfText:
    text: str
    pages: int
    pages_read: int
    pages_with_text: int
    truncated: bool


def _dedent(text: str) -> str:
    """Remove the left margin shared by every non-blank line (layout mode pads to the page)."""
    lines = text.split("\n")
    indents = [len(line) - len(line.lstrip(" ")) for line in lines if line.strip()]
    margin = min(indents, default=0)
    return "\n".join(line[margin:] for line in lines) if margin else text


def _unjustify(line: str) -> str:
    gaps = _INNER_GAP_RE.findall(line)
    if not gaps or max(len(gap) for gap in gaps) >= _COLUMN_GAP:
        return line
    return _INNER_GAP_RE.sub(" ", line)


def _tidy(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "").replace("\u00a0", " ")
    # pypdf decodes with "surrogatepass": halves of a pair are joined, a lone one (which neither
    # PostgreSQL nor a JSON response can carry) becomes U+FFFD.
    text = text.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")
    text = "\n".join(_unjustify(line.rstrip(" \t")) for line in text.split("\n"))
    text = _BLANK_LINES_RE.sub("\n\n", text)
    return _dedent(text).strip("\n")


def _too_heavy(page: PageObject) -> bool:
    contents = page.get_contents()
    return contents is not None and len(contents.get_data()) > _MAX_PAGE_CONTENT_BYTES


def _page_text(page: PageObject, layout: bool) -> str:
    if not layout:
        return page.extract_text() or ""
    try:
        return page.extract_text(extraction_mode="layout") or ""
    except Exception:  # layout mode fails on some odd fonts; plain mode still reads them
        return page.extract_text() or ""


def extract_pdf_text(
    data: bytes, *, max_pages: int = 20, max_chars: int = 30_000, layout: bool = True
) -> PdfText:
    """Text of the first ``max_pages`` pages, pages separated by a blank line.

    ``layout`` keeps columns side by side as on the page; ``False`` gives the text in the
    order it was written, so that a table cell's sentence stays in one piece.

    Raises :class:`PdfTextError` when the PDF cannot be opened at all; a page that fails to
    extract is skipped (logged) so one bad page does not hide the rest.
    """
    if not data.startswith(PDF_MAGIC):
        raise PdfTextError("not a PDF")
    from pypdf import PdfReader  # imported lazily: only content views need it

    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            reader.decrypt("")  # KAP PDFs are sometimes "encrypted" with an empty owner password
        page_count = len(reader.pages)
    except Exception as e:
        raise PdfTextError(f"{type(e).__name__}: {e}"[:200]) from e

    parts: list[str] = []
    total = 0
    pages_read = 0
    pages_with_text = 0
    truncated = page_count > max_pages
    for number in range(min(page_count, max_pages)):
        try:
            page = reader.pages[number]
            if _too_heavy(page):
                logger.info("pdf_page_too_heavy", page=number + 1)
                truncated = True
                text = ""
            else:
                text = _tidy(_page_text(page, layout))
        except Exception as e:
            logger.info("pdf_page_unreadable", page=number + 1, error=f"{type(e).__name__}: {e}"[:200])
            text = ""
        pages_read += 1
        if not text.strip():
            continue
        pages_with_text += 1
        if total + len(text) > max_chars:
            parts.append(text[: max(max_chars - total, 0)].rstrip())
            truncated = True
            break
        parts.append(text)
        total += len(text) + 2
    return PdfText(
        text="\n\n".join(p for p in parts if p),
        pages=page_count,
        pages_read=pages_read,
        pages_with_text=pages_with_text,
        truncated=truncated,
    )


#: A page image this large (pixels per side) is a scan of the page, not a logo or stamp.
_MIN_SCAN_SIDE = 800
_JPEG_MAGIC = b"\xff\xd8\xff"


def scanned_page_images(data: bytes, *, max_pages: int = 3) -> list[bytes]:
    """JPEG bytes of the first ``max_pages`` pages that are one full-page JPEG scan.

    A KAP PDF without a text layer is usually a scanner's output: every page draws one
    large ``/DCTDecode`` image, whose stream *is* a JPEG file, so it can be handed to a
    vision model without decoding (no Pillow). Other scans (fax/CCITT, JBIG2, raw bitmaps,
    many strips per page) would need a renderer and are skipped. Raises
    :class:`PdfTextError` when the PDF cannot be opened.
    """
    if not data.startswith(PDF_MAGIC):
        raise PdfTextError("not a PDF")
    from pypdf import PdfReader
    from pypdf.generic import DictionaryObject, StreamObject

    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            reader.decrypt("")
        pages = list(reader.pages[:max_pages])
    except Exception as e:
        raise PdfTextError(f"{type(e).__name__}: {e}"[:200]) from e

    images: list[bytes] = []
    for number, page in enumerate(pages):
        try:
            resources = page.get("/Resources")
            resources = resources.get_object() if resources is not None else None
            if not isinstance(resources, DictionaryObject):
                continue
            xobjects = resources.get("/XObject")
            xobjects = xobjects.get_object() if xobjects is not None else None
            if not isinstance(xobjects, DictionaryObject):
                continue
            scans = []
            for name in xobjects:
                obj = xobjects[name].get_object()
                if not isinstance(obj, StreamObject):
                    continue
                filters = obj.get("/Filter")
                filters = [str(f) for f in filters] if isinstance(filters, list) else [str(filters)]
                width, height = int(obj.get("/Width") or 0), int(obj.get("/Height") or 0)
                if (
                    obj.get("/Subtype") == "/Image"
                    and filters == ["/DCTDecode"]
                    and min(width, height) >= _MIN_SCAN_SIDE
                ):
                    scans.append(obj._data)
            if len(scans) == 1 and scans[0].startswith(_JPEG_MAGIC):
                images.append(bytes(scans[0]))
        except Exception as e:  # one odd page must not hide the others
            logger.info("pdf_scan_unreadable", page=number + 1, error=f"{type(e).__name__}: {e}"[:200])
    return images
