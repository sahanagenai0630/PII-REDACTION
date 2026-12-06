"""Build the Privacy Gateway MVP hand-over zip, laid out like the CT Model Benchmark reference package.

    python scripts/package_mvp.py                      -> ~/Downloads/Privacy Gateway MVP.zip
    python scripts/package_mvp.py -o some/folder/x.zip

Export the documents first: scripts/export_docx.py, then PDF from Word, then scripts/pdf_full_res.py so the
PDFs carry the full-resolution screenshots.
"""

from __future__ import annotations

import argparse
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
TOP = "Privacy Gateway MVP"
IMAGES = f"{TOP}/Privacy Gateway MVP images"
VIDEO = f"{TOP}/Privacy-Gateway-Video"

FILES = {
    "mvp_case_study.docx": f"{TOP}/Privacy Gateway MVP - Case Study.docx",
    "mvp_case_study.pdf": f"{TOP}/Privacy Gateway MVP - Case Study.pdf",
    "mvp_report_raw.docx": f"{TOP}/Privacy_Gateway_MVP_raw.docx",
    "mvp_report_raw.pdf": f"{TOP}/Privacy_Gateway_MVP_raw.pdf",
    "mvp_document.docx": f"{TOP}/Privacy Gateway MVP - Functional and Technical Document.docx",
    "mvp_document.pdf": f"{TOP}/Privacy Gateway MVP - Functional and Technical Document.pdf",
    "mvp_blog.docx": f"{TOP}/Privacy Gateway MVP - Blog.docx",
    "mvp_blog.pdf": f"{TOP}/Privacy Gateway MVP - Blog.pdf",
    "architecture/mvp_arch.png": f"{IMAGES}/architecture.png",
    "architecture/mvp_arch.svg": f"{IMAGES}/architecture (editable).svg",
    "demo/privacy_gateway_product.mp4": f"{VIDEO}/Privacy Gateway MVP.mp4",
}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("-o", "--out", type=Path, default=Path.home() / "Downloads" / f"{TOP}.zip")
    out = ap.parse_args().out
    entries = {DOCS / src: arc for src, arc in FILES.items()}
    for png in sorted((DOCS / "mvp" / "screens").glob("*.png")):
        entries[png] = f"{IMAGES}/{png.name}"
    for f in sorted((DOCS / "mvp" / "video").iterdir()):
        entries[f] = f"{VIDEO}/{f.name}"
    missing = [str(p) for p in entries if not p.exists()]
    if missing:
        raise SystemExit("missing: " + ", ".join(missing))
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for src, arc in entries.items():
            z.write(src, arc)
    print(f"wrote {out} ({len(entries)} files, {out.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
