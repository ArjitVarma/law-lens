import io

import pytest

from backend.extractor import (ExtractionError, clean_text, extract_text, process_document,
                               segment_clauses)


def labels(clauses):
    return [c.label for c in clauses]


def test_numbered_clauses_and_subclauses(rental_clauses):
    ls = labels(rental_clauses)
    assert ls[0] == "Preamble"
    for expected in ["1", "1.1", "1.2", "2.1", "3.2", "5.2", "9.1", "10.1"]:
        assert expected in ls
    by = {c.label: c for c in rental_clauses}
    assert by["3"].title == "SECURITY DEPOSIT"
    assert by["3.2"].heading == "SECURITY DEPOSIT"
    assert "non-refundable" in by["3.2"].text


def test_keyword_headings_section_and_inline_title(service_bytes):
    _, clauses = process_document("s.txt", service_bytes)
    by = {c.label: c for c in clauses}
    assert {"1", "2", "3", "8"} <= set(by)
    assert by["3"].title == "FEES AND PAYMENT"
    assert by["3"].text.startswith("The Client shall pay")


def test_various_heading_styles():
    text = ("Clause 1: Definitions - In this agreement words mean what they say.\n"
            "Article II. Payment terms apply here and payment is monthly.\n"
            "3) The tenant shall keep the place clean.\n"
            "4.1 Sub clause text here.\n"
            "2024 was a good year and this line is not a heading.")
    clauses = segment_clauses(text)
    assert labels(clauses) == ["1", "2", "3", "4.1"]
    assert "2024 was a good year" in clauses[-1].text


def test_paragraph_fallback_when_no_numbers():
    text = "This is the first paragraph about rent.\n\nThis is the second one about deposit.\n\nThird."
    clauses = segment_clauses(text)
    assert labels(clauses) == ["P1", "P2", "P3"]


def test_duplicate_numbers_get_unique_labels():
    clauses = segment_clauses("1. First clause text.\n2. Second clause text.\n1. Restarted numbering here.")
    assert labels(clauses) == ["1", "2", "1-2"]


def test_clean_text_removes_page_noise_and_fixes_hyphenation():
    raw = "The secu-\nrity deposit\nPage 2 of 5\n“quoted”  text\r\n- 3 -\nend"
    cleaned = clean_text(raw)
    assert "security deposit" in cleaned
    assert "Page 2" not in cleaned and "- 3 -" not in cleaned
    assert '"quoted" text' in cleaned


def test_pii_masked_during_processing(rental_bytes):
    text, clauses = process_document("r.txt", rental_bytes)
    assert "ABCPS1234K" not in text and "4821 5567 9032" not in text
    assert "XXXX XXXX 9032" in text


def test_docx_extraction_includes_tables():
    import docx

    d = docx.Document()
    d.add_paragraph("1. RENT")
    d.add_paragraph("1.1 The rent is Rs. 10,000 per month.")
    table = d.add_table(rows=1, cols=2)
    table.rows[0].cells[0].text = "Deposit"
    table.rows[0].cells[1].text = "Rs. 30,000"
    buf = io.BytesIO()
    d.save(buf)
    text = extract_text("a.docx", buf.getvalue())
    assert "1.1 The rent is Rs. 10,000 per month." in text
    assert "Deposit | Rs. 30,000" in text


def test_pdf_extraction():
    import pymupdf as fitz

    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), "1. TERM")
    page.insert_text((72, 90), "1.1 The term is eleven months from 1st April 2026.")
    data = doc.tobytes()
    text, clauses = process_document("a.pdf", data)
    assert "1.1" in labels(clauses)


def test_unsupported_and_empty_files():
    with pytest.raises(ExtractionError):
        extract_text("a.xlsx", b"data")
    with pytest.raises(ExtractionError):
        process_document("a.txt", b"   ")


def test_sample_pdf_and_docx_match_txt():
    from tests.conftest import SAMPLES

    def labels_of(name):
        return labels(process_document(name, (SAMPLES / name).read_bytes())[1])

    assert labels_of("rental_agreement_bhopal.pdf") == labels_of("rental_agreement_bhopal.txt")
    assert labels_of("job_offer_letter.docx") == labels_of("job_offer_letter.txt")
