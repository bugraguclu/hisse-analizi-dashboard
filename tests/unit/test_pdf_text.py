"""PDF attachment text extraction (src/parsers/pdf_text.py) on small hand-built PDFs."""

import time

import pytest

from src.parsers import pdf_text
from src.parsers.pdf_text import PdfTextError, extract_pdf_text


def make_pdf(*pages: list[str]) -> bytes:
    """A minimal valid PDF: one Helvetica text line per string, an empty page for []."""
    objects: list[bytes] = []
    page_ids = [4 + 2 * i for i in range(len(pages))]
    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    objects.append(f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>".encode())
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    for pid, lines in zip(page_ids, pages, strict=True):
        ops = ["BT", "/F1 11 Tf", "14 TL", "40 800 Td"]
        for line in lines:
            escaped = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            ops.append(f"({escaped}) Tj T*")
        ops.append("ET")
        stream = "\n".join(ops).encode("latin-1") if lines else b""
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R >> >> "
            f"/Contents {pid + 1} 0 R >>".encode()
        )
        objects.append(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    for offset in offsets:
        out += b"%010d 00000 n \n" % offset
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


def test_text_of_every_page_in_order():
    pdf = extract_pdf_text(make_pdf(["Ozel Durum Aciklamasi", "Pay alimi yapilmistir."], ["Ikinci sayfa"]))

    assert pdf.pages == 2 and pdf.pages_read == 2 and pdf.pages_with_text == 2
    assert not pdf.truncated
    assert pdf.text.index("Ozel Durum Aciklamasi") < pdf.text.index("Pay alimi") < pdf.text.index("Ikinci sayfa")


def test_a_pdf_without_a_text_layer_reports_no_text_pages():
    pdf = extract_pdf_text(make_pdf([], []))

    assert pdf.pages == 2 and pdf.pages_with_text == 0 and pdf.text == ""


def test_page_and_length_caps_mark_the_text_truncated():
    many = make_pdf(*[[f"Sayfa {n}"] for n in range(1, 6)])

    by_pages = extract_pdf_text(many, max_pages=2)
    assert by_pages.pages == 5 and by_pages.pages_read == 2 and by_pages.truncated
    assert "Sayfa 2" in by_pages.text and "Sayfa 3" not in by_pages.text

    by_chars = extract_pdf_text(make_pdf(["x" * 80], ["y" * 80]), max_chars=50)
    assert by_chars.truncated and len(by_chars.text) <= 50


@pytest.mark.parametrize("data", [b"", b"<html>not found</html>", b"%PDF-1.4\ngarbage without objects"])
def test_bytes_that_are_not_a_readable_pdf_raise(data):
    with pytest.raises(PdfTextError):
        extract_pdf_text(data)


def test_justified_prose_collapses_but_table_columns_stay_aligned():
    prose = "BU    DUYURU,   BU  DUYURUDAN    BAHSEDILEN"
    row = "20/11/2026     BAHKM        1.582.934,00       1.668.087,00"

    assert pdf_text._unjustify(prose) == "BU DUYURU, BU DUYURUDAN BAHSEDILEN"
    assert pdf_text._unjustify(row) == row


def test_tidy_drops_the_shared_left_margin_and_extra_blank_lines():
    text = "      Baslik\n\n\n\n      Govde   \n         girintili "

    assert pdf_text._tidy(text) == "Baslik\n\nGovde\n   girintili"


def test_half_surrogates_become_storable_text():
    text = pdf_text._tidy("Oran \ud835 ve \ud835\udc00")  # a formula font: one lone half, one pair

    assert text == "Oran \ufffd ve \U0001d400"
    text.encode("utf-8")  # what PostgreSQL and the JSON response do


def test_long_runs_of_spaces_are_tidied_in_linear_time():
    started = time.process_time()
    text = pdf_text._tidy("\n".join("a" + " " * 10_000 + "b" for _ in range(30)))

    assert text.count("\n") == 29 and time.process_time() - started < 2  # was 0.4 s per line


def test_a_page_with_huge_drawing_instructions_is_skipped(monkeypatch):
    monkeypatch.setattr(pdf_text, "_MAX_PAGE_CONTENT_BYTES", 200)
    pdf = extract_pdf_text(make_pdf(["Birinci"], ["x" * 300], ["Son sayfa"]))

    assert pdf.pages_with_text == 2 and pdf.truncated
    assert "Birinci" in pdf.text and "Son sayfa" in pdf.text and "xxx" not in pdf.text


# --- scanned pages (vision model input) ------------------------------------------------

FAKE_JPEG = b"\xff\xd8\xff\xe0" + b"scan" * 50


def make_scan_pdf(*pages: list[tuple[int, int, str]]) -> bytes:
    """A PDF whose pages draw image XObjects: (width, height, filter) per image."""
    objects: list[bytes] = [b"<< /Type /Catalog /Pages 2 0 R >>", b""]
    page_ids: list[int] = []
    for images in pages:
        names = []
        for width, height, filt in images:
            objects.append(
                b"<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /DeviceRGB "
                b"/BitsPerComponent 8 /Filter /%s /Length %d >>\nstream\n" % (width, height, filt.encode(), len(FAKE_JPEG))
                + FAKE_JPEG
                + b"\nendstream"
            )
            names.append(f"/Im{len(names)} {len(objects)} 0 R")
        content = b"q 595 0 0 842 0 0 cm /Im0 Do Q" if images else b""
        objects.append(b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream")
        content_id = len(objects)
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /XObject << {' '.join(names)} >> >> "
            f"/Contents {content_id} 0 R >>".encode()
        )
        page_ids.append(len(objects))
    objects[1] = f"<< /Type /Pages /Kids [{' '.join(f'{p} 0 R' for p in page_ids)}] /Count {len(page_ids)} >>".encode()
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    for offset in offsets:
        out += b"%010d 00000 n \n" % offset
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


def test_full_page_jpeg_scans_are_returned_as_is():
    pdf = make_scan_pdf([(2338, 1653, "DCTDecode")], [(1654, 2339, "DCTDecode")])
    assert extract_pdf_text(pdf).pages_with_text == 0
    assert pdf_text.scanned_page_images(pdf) == [FAKE_JPEG, FAKE_JPEG]
    assert pdf_text.scanned_page_images(pdf, max_pages=1) == [FAKE_JPEG]


def test_logos_strips_and_fax_scans_are_skipped():
    pdf = make_scan_pdf(
        [(120, 80, "DCTDecode")],  # a logo, not a scan
        [(1654, 52, "DCTDecode"), (1654, 52, "DCTDecode")],  # a page drawn in strips
        [(1700, 2200, "CCITTFaxDecode")],  # fax: needs a decoder
        [],  # an empty page
    )
    assert pdf_text.scanned_page_images(pdf) == []


def test_scanned_page_images_rejects_non_pdfs():
    with pytest.raises(PdfTextError):
        pdf_text.scanned_page_images(b"not a pdf")
