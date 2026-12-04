"""Text out of uploaded documents, page by page, and long-document processing.

Supported: PDF (text layer; scanned images need OCR, which is not included), Word .docx (paragraphs and
tables), Excel .xlsx (each sheet, row by row), CSV and plain text.

Every page (or sheet, or block of rows) is a Segment. Detection runs segment by segment, so a 60-page
document never has to fit in one model window, and every span keeps an offset into the whole document.
The masked document can be downloaded as text or Word.
"""

from __future__ import annotations

import csv
import io
import time
from dataclasses import dataclass, field
from typing import Any

MAX_BYTES = 25 * 1024 * 1024
ROWS_PER_SEGMENT = 50
KINDS = {".pdf": "pdf", ".docx": "docx", ".xlsx": "xlsx", ".csv": "csv", ".txt": "txt", ".md": "txt"}


class DocumentError(ValueError):
    """The file could not be read. The message never quotes the file's content."""


@dataclass
class Segment:
    label: str  # "Page 3", "Sheet Orders, rows 1-50", "Part 2"
    text: str


@dataclass
class Document:
    name: str
    kind: str
    segments: list[Segment]
    rows: list[list[str]] | None = None  # CSV / Excel: the table, for batch analysis
    header: list[str] | None = None
    sheet_names: list[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        return "\n\n".join(s.text for s in self.segments)

    def offsets(self) -> list[tuple[int, int]]:
        out, pos = [], 0
        for s in self.segments:
            out.append((pos, pos + len(s.text)))
            pos += len(s.text) + 2
        return out


def kind_of(filename: str) -> str:
    low = filename.lower()
    for ext, kind in KINDS.items():
        if low.endswith(ext):
            return kind
    raise DocumentError("unsupported file type: use PDF, Word (.docx), Excel (.xlsx), CSV or text")


def read_document(filename: str, data: bytes) -> Document:
    if len(data) > MAX_BYTES:
        raise DocumentError(f"file larger than {MAX_BYTES // (1024 * 1024)} MB")
    kind = kind_of(filename)
    try:
        if kind == "pdf":
            return _pdf(filename, data)
        if kind == "docx":
            return _docx(filename, data)
        if kind == "xlsx":
            return _xlsx(filename, data)
        if kind == "csv":
            return _csv(filename, data)
        return _txt(filename, data)
    except DocumentError:
        raise
    except Exception as e:  # a broken file: say so, never echo its content
        raise DocumentError(f"could not read this {kind.upper()} file ({type(e).__name__})") from None


def _decode(data: bytes) -> str:
    for enc in ("utf-8-sig", "utf-16", "cp1252"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _pdf(name: str, data: bytes) -> Document:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    if reader.is_encrypted:
        raise DocumentError("the PDF is password-protected")
    segs = [Segment(f"Page {i + 1}", (p.extract_text() or "").strip()) for i, p in enumerate(reader.pages)]
    if not any(s.text for s in segs):
        raise DocumentError("no text found: the PDF looks scanned (OCR is not part of the MVP yet)")
    return Document(name, "pdf", segs)


def _docx(name: str, data: bytes) -> Document:
    import docx

    d = docx.Document(io.BytesIO(data))
    blocks: list[str] = [p.text for p in d.paragraphs]
    for t in d.tables:
        for row in t.rows:
            blocks.append(" | ".join(c.text.strip() for c in row.cells))
    # Word has no fixed pages: split into parts of about 3,000 characters on paragraph ends
    segs, cur, n = [], "", 1
    for b in blocks:
        if cur and len(cur) + len(b) > 3000:
            segs.append(Segment(f"Part {n}", cur.strip()))
            cur, n = "", n + 1
        cur += b + "\n"
    if cur.strip():
        segs.append(Segment(f"Part {n}", cur.strip()))
    return Document(name, "docx", segs or [Segment("Part 1", "")])


def _table_segments(rows: list[list[str]], label: str) -> list[Segment]:
    segs = []
    for i in range(0, len(rows), ROWS_PER_SEGMENT):
        chunk = rows[i : i + ROWS_PER_SEGMENT]
        segs.append(Segment(f"{label}rows {i + 1}-{i + len(chunk)}", "\n".join(" | ".join(r) for r in chunk)))
    return segs


def _xlsx(name: str, data: bytes) -> Document:
    from openpyxl import load_workbook  # type: ignore[import-untyped]

    wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    segs: list[Segment] = []
    first_rows: list[list[str]] | None = None
    for ws in wb.worksheets:
        rows = [["" if v is None else str(v) for v in r] for r in ws.iter_rows(values_only=True)]
        rows = [r for r in rows if any(c.strip() for c in r)]
        if first_rows is None and rows:
            first_rows = rows
        segs += _table_segments(rows, f"Sheet {ws.title}, ")
    header = first_rows[0] if first_rows else None
    return Document(
        name,
        "xlsx",
        segs,
        rows=first_rows[1:] if first_rows else [],
        header=header,
        sheet_names=[ws.title for ws in wb.worksheets],
    )


def _csv(name: str, data: bytes) -> Document:
    text = _decode(data)
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    rows = [r for r in csv.reader(io.StringIO(text), dialect) if any(c.strip() for c in r)]
    return Document(name, "csv", _table_segments(rows, ""), rows=rows[1:], header=rows[0] if rows else None)


def _txt(name: str, data: bytes) -> Document:
    text = _decode(data)
    # long plain text: parts of about 3,000 characters on blank lines
    paras = text.split("\n\n")
    segs, cur, n = [], "", 1
    for p in paras:
        if cur and len(cur) + len(p) > 3000:
            segs.append(Segment(f"Part {n}", cur.strip()))
            cur, n = "", n + 1
        cur += p + "\n\n"
    if cur.strip():
        segs.append(Segment(f"Part {n}", cur.strip()))
    return Document(name, "txt", segs or [Segment("Part 1", "")])


TEXT_COLUMNS = ("review", "comment", "feedback", "complaint", "message", "text", "body", "content", "description")


def pick_text_column(header: list[str] | None, rows: list[list[str]]) -> int:
    """The column holding the free text: a known name first, else the column with the longest cells."""
    if header:
        for i, h in enumerate(header):
            if any(k in h.strip().lower() for k in TEXT_COLUMNS):
                return i
    if not rows:
        return 0
    width = max(len(r) for r in rows)
    avg = [sum(len(r[i]) if i < len(r) else 0 for r in rows[:200]) for i in range(width)]
    return max(range(width), key=lambda i: avg[i])


# ---------------------------------------------------------------- masking a whole document
def mask_document(doc: Document, detect: Any, redact_fn: Any, scope: Any) -> dict[str, Any]:
    """Detect and mask segment by segment with one shared numbering. Returns pages, spans and timings.

    `detect(text) -> MvpDetection`; `redact_fn(text, spans, scope)` is pipeline.tokenise.redact.
    """
    pages: list[dict[str, Any]] = []
    layer_counts: dict[str, int] = {}
    types: dict[str, int] = {}
    t0 = time.perf_counter()
    for seg in doc.segments:
        ts = time.perf_counter()
        det = detect(seg.text) if seg.text.strip() else None
        spans = det.spans if det else []
        red = redact_fn(seg.text, spans, scope)
        for k, v in (det.layer_counts if det else {}).items():
            layer_counts[k] = layer_counts.get(k, 0) + v
        for s in spans:
            types[s.type.value] = types.get(s.type.value, 0) + 1
        pages.append(
            {
                "label": seg.label,
                "chars": len(seg.text),
                "found": len(spans),
                "masked_text": red.redacted_text,
                "ms": round((time.perf_counter() - ts) * 1000, 1),
                "spans": [
                    {
                        "start": s.start,
                        "end": s.end,
                        "type": s.type.value,
                        "score": s.score,
                        "placeholder": tok,
                        "source": s.source.value,
                        "category": cat,
                    }
                    for s, tok, cat in zip(spans, red.span_tokens, det.categories if det else [], strict=False)
                ],
            }
        )
    total_ms = (time.perf_counter() - t0) * 1000
    return {
        "pages": pages,
        "layers": layer_counts,
        "types": types,
        "chars": sum(p["chars"] for p in pages),
        "ms": round(total_ms, 1),
        "ms_per_page": round(total_ms / max(1, len(pages)), 1),
    }


def to_docx_bytes(title: str, pages: list[dict[str, Any]]) -> bytes:
    import docx
    from docx.shared import Pt, RGBColor

    d = docx.Document()
    h = d.add_heading(f"Masked copy: {title}", level=1)
    for r in h.runs:
        r.font.color.rgb = RGBColor(0x1F, 0x5B, 0xF0)
    note = d.add_paragraph(
        "Personal details are replaced with placeholders such as [NAME_1]. Made by the Privacy Gateway."
    )
    note.runs[0].font.size = Pt(9)
    for p in pages:
        d.add_heading(p["label"], level=2)
        for line in p["masked_text"].split("\n"):
            d.add_paragraph(line)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()
