"""Put the full-resolution screenshots back into a PDF that Word exported from one of our documents.

Word's PDF export caps pictures at about 200 ppi. This swaps every picture in the PDF for its original PNG
(our 2x screenshots are about 440 ppi on the page), losslessly: the PNG's compressed data goes into the PDF
as it is (FlateDecode with the PNG predictor), so the PDF grows only by the size of the PNG files.

    python scripts/pdf_full_res.py docs/mvp_case_study.md docs/mvp_case_study.pdf

The pictures are matched in order (the logo, then every ![...](...) in the Markdown) and each pair is checked
by aspect ratio; any mismatch stops the script before anything is written. Needs pypdf (BSD) and Pillow
(MIT-CMU). A documentation tool, not part of the locked project environment.
"""

from __future__ import annotations

import io
import re
import struct
import sys
import zlib
from pathlib import Path

from PIL import Image
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DictionaryObject, NameObject, NumberObject, StreamObject

ROOT = Path(__file__).resolve().parent.parent
LOGO = ROOT / "docs/reference/brand-guidelines/assets/logos/genai_protos_logo.png"
IMG = re.compile(r"^!\[[^\]]*\]\(([^)\s]+)")


def sources(md: Path) -> list[Path]:
    out = [LOGO] if LOGO.exists() else []
    for line in md.read_text(encoding="utf-8").splitlines():
        if m := IMG.match(line):
            p = (md.parent / m.group(1)).resolve()
            p = p.with_suffix(".png") if p.suffix == ".svg" else p
            if p.exists():
                out.append(p)
    return out


def png_stream(path: Path) -> tuple[StreamObject, int, int]:
    """An image XObject holding the PNG's own compressed pixels (8-bit RGB, not interlaced)."""
    im = Image.open(path)
    if im.mode != "RGB":
        bg = Image.new("RGB", im.size, (255, 255, 255))
        bg.paste(im, mask=im.getchannel("A") if "A" in im.getbands() else None)
        im = bg
    buf = io.BytesIO()
    im.save(buf, "PNG", optimize=True)
    data, pos, idat = buf.getvalue(), 8, b""
    while pos < len(data):
        (n,) = struct.unpack(">I", data[pos : pos + 4])
        kind = data[pos + 4 : pos + 8]
        if kind == b"IHDR":
            depth, color, interlace = data[pos + 16], data[pos + 17], data[pos + 20]
            assert (depth, color, interlace) == (8, 2, 0), f"{path.name}: unexpected PNG layout"
        elif kind == b"IDAT":
            idat += data[pos + 8 : pos + 8 + n]
        pos += 12 + n
    zlib.decompressobj().decompress(idat[:64])  # a valid zlib stream, or this raises
    w, h = im.size
    s = StreamObject()
    s.set_data(idat)  # stored as is: already Flate-compressed
    s.update(
        {
            NameObject("/Type"): NameObject("/XObject"),
            NameObject("/Subtype"): NameObject("/Image"),
            NameObject("/Width"): NumberObject(w),
            NameObject("/Height"): NumberObject(h),
            NameObject("/ColorSpace"): NameObject("/DeviceRGB"),
            NameObject("/BitsPerComponent"): NumberObject(8),
            NameObject("/Filter"): NameObject("/FlateDecode"),
            NameObject("/DecodeParms"): DictionaryObject(
                {
                    NameObject("/Predictor"): NumberObject(15),
                    NameObject("/Colors"): NumberObject(3),
                    NameObject("/BitsPerComponent"): NumberObject(8),
                    NameObject("/Columns"): NumberObject(w),
                }
            ),
        }
    )
    return s, w, h


def main() -> None:
    md, pdf = Path(sys.argv[1]), Path(sys.argv[2])
    want = sources(md)
    writer = PdfWriter(clone_from=PdfReader(str(pdf)))
    found = []  # (page, name, width, height) in reading order
    for page in writer.pages:
        xobjs = page.get("/Resources", {}).get("/XObject", {})
        xobjs = xobjs.get_object() if xobjs else {}
        names = [k for k in xobjs if xobjs[k].get_object().get("/Subtype") == "/Image"]
        for k in sorted(names, key=lambda k: int(re.sub(r"\D", "", k) or 0)):
            o = xobjs[k].get_object()
            found.append((xobjs, k, int(o["/Width"]), int(o["/Height"])))
    if len(found) != len(want):
        sys.exit(f"{pdf.name}: {len(found)} pictures in the PDF, {len(want)} in the document; nothing changed")
    plan = []
    for (xobjs, k, w, h), src in zip(found, want, strict=True):
        s, sw, sh = png_stream(src)
        if abs(sw / sh - w / h) > 0.02 * (w / h):
            sys.exit(f"{pdf.name}: {k} ({w}x{h}) does not match {src.name} ({sw}x{sh}); nothing changed")
        plan.append((xobjs, k, s))
    for xobjs, k, s in plan:
        xobjs[NameObject(k)] = writer._add_object(s)
    with pdf.open("wb") as f:
        writer.write(f)
    print(f"{pdf.name}: {len(plan)} pictures at full resolution ({pdf.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
