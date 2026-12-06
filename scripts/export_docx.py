"""Export a Markdown document from docs/ to a GenAI Protos branded Word file.

    python scripts/export_docx.py docs/project_document.md            -> docs/project_document.docx
    python scripts/export_docx.py docs/findings_summary.md -o out.docx
    python scripts/export_docx.py docs/mvp_case_study.md --footer "GenAI Protos · MVP · synthetic data only"

Needs `python-docx` (MIT; `pip install python-docx`). It is a documentation tool, not part of the locked
project environment, so it is not in uv.lock.

Brand (docs/reference/brand-guidelines/BRAND-GUIDELINES.md): logo on top, Google Sans (Word falls back to a
system font if it is not installed), text in Charcoal #2B2828, headings in Primary Blue #1F5BF0 and
Charcoal, table headers in Navy #0B1B29, borders Slate 200 #E2E8F0.

Handles the Markdown we write: #/##/### headings (#### is shown like ###), paragraphs, "- " and "1. " lists, tables, ``` code
blocks, "> " notes, images (an .svg is replaced by the .png next to it; a title such as "8" sets the width in cm), **bold**, *italic*, `code` and
[links](url). Anything still in {{DOUBLE_BRACES}} or marked "[Final test run: pending]" is highlighted in
yellow so it cannot slip into a final copy unnoticed.
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_COLOR_INDEX, WD_PARAGRAPH_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

ROOT = Path(__file__).resolve().parent.parent
LOGO = ROOT / "docs/reference/brand-guidelines/assets/logos/genai_protos_logo.png"
FONT = "Google Sans"
BLUE, CHARCOAL, NAVY, MUTED = (
    RGBColor(0x1F, 0x5B, 0xF0),
    RGBColor(0x2B, 0x28, 0x28),
    "0B1B29",
    RGBColor(0x60, 0x5C, 0x5C),
)
BORDER, CODE_FILL, NOTE_FILL = "E2E8F0", "F1F5F9", "EEF3FE"
PENDING = re.compile(r"(\{\{[A-Z0-9_]+\}\}|\[Final test run: pending\])")
INLINE = re.compile(r"(\*\*[^*]+\*\*|\*[^*\s][^*]*\*|`[^`]+`|\[[^\]]+\]\([^)]+\))")


def _shade(el, fill: str) -> None:
    pr = el.get_or_add_tcPr() if el.tag.endswith("}tc") else el.get_or_add_pPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)
    pr.append(shd)


def _font(
    run, size: float | None = None, color: RGBColor | None = None, bold: bool | None = None, mono: bool = False
) -> None:
    name = "Consolas" if mono else FONT
    run.font.name = name
    run._element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), name)
    if size:
        run.font.size = Pt(size)
    if color is not None:
        run.font.color.rgb = color
    if bold is not None:
        run.bold = bold


def add_inline(par, text: str, size: float = 10.5, color: RGBColor = CHARCOAL, bold: bool = False) -> None:
    for part in INLINE.split(text):
        if not part:
            continue
        kw = {"bold": bold}
        mono = False
        if part.startswith("**") and part.endswith("**"):
            part, kw["bold"] = part[2:-2], True
        elif part.startswith("`") and part.endswith("`"):
            part, mono = part[1:-1], True
        elif part.startswith("[") and "](" in part:
            part = part[1 : part.index("](")]
        elif part.startswith("*") and part.endswith("*") and len(part) > 2:
            part = part[1:-1]
            run = par.add_run(part)
            run.italic = True
            _font(run, size, color, bold)
            continue
        for piece in PENDING.split(part):
            if not piece:
                continue
            run = par.add_run(piece)
            _font(run, size - (0.5 if mono else 0), color, kw["bold"], mono)
            if PENDING.fullmatch(piece):
                run.font.highlight_color = WD_COLOR_INDEX.YELLOW


def add_table(doc, rows: list[list[str]]) -> None:
    head, body = rows[0], rows[1:]
    ncols = len(head)
    table = doc.add_table(rows=1 + len(body), cols=ncols)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        b = OxmlElement(f"w:{edge}")
        b.set(qn("w:val"), "single")
        b.set(qn("w:sz"), "4")
        b.set(qn("w:color"), BORDER)
        borders.append(b)
    table._tbl.tblPr.append(borders)
    for r, cells in enumerate([head, *body]):
        for c in range(ncols):
            cell = table.cell(r, c)
            text = cells[c] if c < len(cells) else ""
            par = cell.paragraphs[0]
            par.paragraph_format.space_after = Pt(0)
            if r == 0:
                _shade(cell._tc, NAVY)
                add_inline(par, text, 9, RGBColor(0xFF, 0xFF, 0xFF), bold=True)
            else:
                add_inline(par, text, 9)
    doc.add_paragraph().paragraph_format.space_after = Pt(2)


def add_code(doc, lines: list[str]) -> None:
    for i, line in enumerate(lines):
        par = doc.add_paragraph()
        _shade(par._p, CODE_FILL)
        fmt = par.paragraph_format
        fmt.space_before, fmt.space_after = Pt(4 if i == 0 else 0), Pt(4 if i == len(lines) - 1 else 0)
        fmt.left_indent = Cm(0.3)
        run = par.add_run(line or " ")
        _font(run, 8.5, CHARCOAL, mono=True)


def convert(src: Path, out: Path, footer_text: str = "GenAI Protos · internal POC · synthetic data only") -> None:
    doc = Document()
    sec = doc.sections[0]
    sec.page_height, sec.page_width = Cm(29.7), Cm(21.0)  # A4
    sec.left_margin = sec.right_margin = Cm(2.2)
    sec.top_margin = sec.bottom_margin = Cm(2.0)
    normal = doc.styles["Normal"]
    normal.font.name, normal.font.size = FONT, Pt(10.5)
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.15
    styles = {1: (20, BLUE, 18, 6), 2: (14, CHARCOAL, 14, 4), 3: (12, CHARCOAL, 10, 3)}
    for level, (size, color, before, after) in styles.items():
        st = doc.styles[f"Heading {level}"]
        st.font.name, st.font.size, st.font.bold, st.font.color.rgb = FONT, Pt(size), True, color
        st.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
        st.paragraph_format.space_before, st.paragraph_format.space_after = Pt(before), Pt(after)
        st.paragraph_format.keep_with_next = True

    if LOGO.exists():
        doc.add_picture(str(LOGO), width=Cm(5))
    footer = sec.footer.paragraphs[0]
    footer.alignment = WD_PARAGRAPH_ALIGNMENT.CENTER
    add_inline(footer, footer_text, 8, MUTED)

    lines = src.read_text(encoding="utf-8").splitlines()
    i, first_h1 = 0, True
    while i < len(lines):
        line = lines[i]
        if line.startswith("```"):
            j = i + 1
            while j < len(lines) and not lines[j].startswith("```"):
                j += 1
            add_code(doc, lines[i + 1 : j])
            i = j + 1
            continue
        if line.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                if not all(re.fullmatch(r":?-{3,}:?", c) for c in cells if c):
                    rows.append(cells)
                i += 1
            add_table(doc, rows)
            continue
        if m := re.match(r"^(#{1,4}) (.*)", line):  # #### is shown like ###
            level, text = len(m.group(1)), m.group(2)
            if level == 1 and first_h1:  # document title
                par = doc.add_paragraph()
                add_inline(par, text, 24, CHARCOAL, bold=True)
                first_h1 = False
            else:
                par = doc.add_heading(level=min(level, 3) if level > 1 else 1)
                add_inline(par, text, styles[min(level, 3)][0], styles[min(level, 3)][1], bold=True)
            i += 1
            continue
        if m := re.match(r"^!\[([^\]]*)\]\(([^)\s]+)(?:\s+\"([\d.]+)\")?\)", line):
            img = (src.parent / m.group(2)).resolve()
            if img.suffix == ".svg":
                img = img.with_suffix(".png")
            if img.exists():
                doc.add_picture(str(img), width=Cm(float(m.group(3) or 16.5)))  # ![cap](a.png "8"): 8 cm wide
                cap = doc.add_paragraph()
                add_inline(cap, m.group(1), 8.5, MUTED)
            i += 1
            continue
        if line.startswith(">"):
            text = []
            while i < len(lines) and lines[i].startswith(">"):
                text.append(lines[i].lstrip("> ").strip())
                i += 1
            par = doc.add_paragraph()
            _shade(par._p, NOTE_FILL)
            par.paragraph_format.left_indent = Cm(0.3)
            add_inline(par, " ".join(text), 10, CHARCOAL)
            continue
        if m := re.match(r"^(\s*)(- |\d+\. )(.*)", line):
            ordered = m.group(2)[0].isdigit()
            text = [m.group(3)]
            i += 1
            while i < len(lines) and lines[i].startswith("  ") and not re.match(r"^\s*(- |\d+\. )", lines[i]):
                text.append(lines[i].strip())
                i += 1
            par = doc.add_paragraph(style="List Number" if ordered else "List Bullet")
            if m.group(1):
                par.paragraph_format.left_indent = Cm(1.4)
            par.paragraph_format.space_after = Pt(2)
            add_inline(par, " ".join(text))
            continue
        if not line.strip() or line.strip() == "---":
            i += 1
            continue
        text = [line.strip()]
        i += 1
        while i < len(lines) and lines[i].strip() and not re.match(r"^(#|\||```|>|!\[|\s*- |\d+\. |---)", lines[i]):
            text.append(lines[i].strip())
            i += 1
        add_inline(doc.add_paragraph(), " ".join(text))

    doc.core_properties.author = "GenAI Protos"
    doc.core_properties.title = src.stem.replace("_", " ")
    _keep_full_resolution(doc)
    doc.save(str(out))


# Elements that come after w:doNotAutoCompressPictures in the settings schema (CT_Settings order matters to Word).
_AFTER_NO_COMPRESS = (
    "forceUpgrade",
    "captions",
    "readModeInkLockDown",
    "smartTagType",
    "schemaLibrary",
    "shapeDefaults",
    "doNotEmbedSmartTags",
    "decimalSymbol",
    "listSeparator",
)


def _keep_full_resolution(doc) -> None:
    """Tell Word not to compress pictures, so screenshots stay sharp in the file and in a PDF made from it."""
    settings = doc.settings.element
    if settings.find(qn("w:doNotAutoCompressPictures")) is not None:
        return
    flag = OxmlElement("w:doNotAutoCompressPictures")
    later = [c for c in settings if any(c.tag == qn(f"w:{n}") for n in _AFTER_NO_COMPRESS)]
    if later:
        later[0].addprevious(flag)
    else:
        settings.append(flag)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("src", type=Path)
    ap.add_argument("-o", "--out", type=Path)
    ap.add_argument("--footer", default="GenAI Protos · internal POC · synthetic data only")
    args = ap.parse_args()
    out = args.out or args.src.with_suffix(".docx")
    convert(args.src, out, args.footer)
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
