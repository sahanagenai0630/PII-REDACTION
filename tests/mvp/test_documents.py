"""Documents: PDF, Word, Excel, CSV and text read page by page; masked with one numbering; asking on a long file."""

from __future__ import annotations

import io

import pytest

from datagen.simple_pdf import simple_pdf
from mvp.documents import DocumentError, pick_text_column, read_document, to_docx_bytes
from mvp.service import MvpService, _select_pages
from mvp.tasks import MvpTask
from tests.mvp.conftest import OFFICER, VIEWER

PAGE1 = "Claim for Rebecca Stone. SSN 219-09-9999. Email rebecca.stone@example.com."
PAGE2 = "Second page: the same email rebecca.stone@example.com and phone (415) 555-0134."


def _docx(paragraphs: list[str]) -> bytes:
    import docx

    d = docx.Document()
    for p in paragraphs:
        d.add_paragraph(p)
    t = d.add_table(rows=1, cols=2)
    t.rows[0].cells[0].text, t.rows[0].cells[1].text = "SSN", "219-09-9999"
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def _xlsx(rows: list[list[str]]) -> bytes:
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "Reviews"
    for r in rows:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_pdf_pages() -> None:
    doc = read_document("claim.pdf", simple_pdf([PAGE1, PAGE2]))
    assert [s.label for s in doc.segments] == ["Page 1", "Page 2"]
    assert "219-09-9999" in doc.segments[0].text


def test_docx_paragraphs_and_tables() -> None:
    doc = read_document("letter.docx", _docx([PAGE1, PAGE2]))
    assert doc.kind == "docx"
    assert "SSN | 219-09-9999" in doc.text  # table cells kept, joined by " | "
    assert "Second page" in doc.text


def test_xlsx_and_csv_tables() -> None:
    rows = [["id", "review"], ["1", "Great service"], ["2", "Rude staff, call (415) 555-0134"]]
    x = read_document("r.xlsx", _xlsx(rows))
    assert x.header == ["id", "review"] and len(x.rows or []) == 2
    c = read_document("r.csv", b"id,review\n1,Great service\n2,Bad\n")
    assert c.header == ["id", "review"] and c.rows == [["1", "Great service"], ["2", "Bad"]]
    assert pick_text_column(c.header, c.rows or []) == 1
    assert pick_text_column(None, [["1", "a long free text cell"], ["2", "another long one"]]) == 1


def test_unsupported_and_broken_files_say_so_without_content() -> None:
    with pytest.raises(DocumentError):
        read_document("x.exe", b"MZ")
    with pytest.raises(DocumentError) as e:
        read_document("x.docx", b"SSN 219-09-9999 not a zip")
    assert "219" not in str(e.value)


def test_mask_document_shares_numbering_across_pages(service: MvpService) -> None:
    doc = read_document("claim.pdf", simple_pdf([PAGE1, PAGE2]))
    out = service.mask_doc(doc, VIEWER)
    p1, p2 = out["pages"]
    assert "[EMAIL_1]" in p1["masked_text"] and "[EMAIL_1]" in p2["masked_text"]  # same person, same placeholder
    for s in ("219-09-9999", "rebecca.stone@example.com", "(415) 555-0134"):
        assert s not in p1["masked_text"] + p2["masked_text"]
    assert out["trust"]["checks"][1]["id"] == "coverage"
    word = to_docx_bytes("claim.pdf", out["pages"])
    back = read_document("masked.docx", word)
    assert "[EMAIL_1]" in back.text and "rebecca.stone" not in back.text


def test_ask_on_document_masks_question_and_restores_for_officer(service: MvpService) -> None:
    doc = read_document("claim.pdf", simple_pdf([PAGE1, PAGE2]))
    rid = service.mask_doc(doc, OFFICER)["request_id"]
    out = service.ask_doc(rid, MvpTask.SUMMARISE, OFFICER, question="What did rebecca.stone@example.com claim?")
    assert out["masked_question"] == "What did [EMAIL_1] claim?"
    assert out["status"] == "done"
    assert "restored_reply" in out
    with pytest.raises(KeyError):
        service.ask_doc("no-such-id", MvpTask.SUMMARISE, OFFICER)


def test_long_document_window_picks_relevant_pages() -> None:
    pages = [{"label": f"Page {i + 1}", "masked_text": ("filler text " * 300)} for i in range(20)]
    pages[13]["masked_text"] = "The refund decision for the flooded basement claim. " + "x " * 1000
    content, used = _select_pages(pages, "What was the refund decision for the basement?")
    assert 13 in used
    assert len(content) <= 18_000 + 200
    assert len(used) < len(pages)
