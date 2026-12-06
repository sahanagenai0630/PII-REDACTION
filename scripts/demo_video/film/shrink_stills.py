"""Make the document screenshots (docs/mvp/screens, 1x) from the film stills (out/product, 2x).

    python film/shrink_stills.py

Needs Pillow. A documentation tool, not part of the locked project environment.
"""

from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
SRC = HERE.parent / "out" / "product"
DEST = HERE.parents[2] / "docs" / "mvp" / "screens"
DEST.mkdir(parents=True, exist_ok=True)
for p in sorted(SRC.glob("*.png")):
    im = Image.open(p)
    im.resize((im.width // 2, im.height // 2), Image.LANCZOS).save(DEST / p.name, optimize=True)
    print(p.name, im.size, "->", (im.width // 2, im.height // 2))
