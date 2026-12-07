"""PDF extraction: text, metadata, page references, tables, scanned documents."""

from app.research.extractors import extract_pdf, is_pdf


def build_pdf(pages: list[str], title: str = "Acme investor deck") -> bytes:
    """Build a small, valid multi-page PDF (Helvetica text) for the tests."""
    objects: list[bytes] = []
    font_id = 3 + 2 * len(pages)
    info_id = font_id + 1
    kids = " ".join(f"{3 + 2 * index} 0 R" for index in range(len(pages)))
    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    objects.append(f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>".encode())
    for index, content in enumerate(pages):
        page_id = 3 + 2 * index
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {page_id + 1} 0 R "
            f"/Resources << /Font << /F1 {font_id} 0 R >> >> >>".encode()
        )
        commands = " ".join(f"({line}) Tj 0 -18 Td" for line in content.splitlines())
        stream = f"BT /F1 12 Tf 72 720 Td {commands} ET".encode()
        objects.append(b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream")
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    objects.append(f"<< /Title ({title}) /Author (Acme) >>".encode())

    out = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    xref_at = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode()
    out += b"0000000000 65535 f \n"
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R /Info {info_id} 0 R >>\nstartxref\n{xref_at}\n%%EOF\n".encode()
    return bytes(out)


def test_extracts_text_metadata_and_page_references():
    raw = build_pdf(["Acme sells launch software.", "Our pricing starts at 10 dollars."])

    extracted = extract_pdf(raw, "https://acme.test/deck.pdf")

    assert extracted.status == "extracted"
    assert extracted.page_count == 2
    assert extracted.metadata.get("Title") == "Acme investor deck"
    assert "[page 1]" in extracted.text and "[page 2]" in extracted.text
    assert "launch software" in extracted.text
    assert "pricing" in extracted.text


def test_detects_tables_from_columnar_rows():
    raw = build_pdf(["Plan    Price", "Starter    10", "Growth    25"])

    extracted = extract_pdf(raw)

    assert extracted.status == "extracted"
    assert extracted.tables, "expected at least one table"
    assert ["Starter", "10"] in extracted.tables[0]


def test_scanned_pdf_is_reported_not_silently_empty():
    raw = build_pdf([""])

    extracted = extract_pdf(raw)

    assert extracted.status == "scanned"
    assert extracted.text == ""
    assert "OCR" in (extracted.detail or "")


def test_corrupt_pdf_fails_without_raising():
    extracted = extract_pdf(b"%PDF-1.4\nthis is not really a pdf", "https://acme.test/broken.pdf")

    assert extracted.status == "failed"
    assert extracted.detail


def test_is_pdf_detection():
    assert is_pdf("https://acme.test/report.pdf") is True
    assert is_pdf("https://acme.test/report", content_type="application/pdf; charset=binary") is True
    assert is_pdf("https://acme.test/download", head=b"%PDF-1.7") is True
    assert is_pdf("https://acme.test/", content_type="text/html") is False
