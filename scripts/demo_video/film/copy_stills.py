"""Copy the 2x stills (out/product) into docs/mvp/screens for the documents, at full resolution.

    python film/copy_stills.py

At 2x a full-page still is 2,880 px wide: about 440 ppi across a 16.5 cm Word page, so screenshots stay
sharp when printed or zoomed. Needs Pillow (re-saves each PNG optimised). A documentation tool, not part of
the locked project environment.
"""

from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
SRC = HERE.parent / "out" / "product"
DEST = HERE.parents[2] / "docs" / "mvp" / "screens"
DEST.mkdir(parents=True, exist_ok=True)
for p in sorted(SRC.glob("*.png")):
    im = Image.open(p)
    im.save(DEST / p.name, optimize=True)
    print(p.name, im.size)
