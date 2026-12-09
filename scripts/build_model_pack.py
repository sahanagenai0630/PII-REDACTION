"""Build a model pack for privacy_gateway/engine/onnx_ner.py from the GLiNER checkpoint.

    uv run python scripts/build_model_pack.py                       # fp16 pack, about 580 MB
    uv run python scripts/build_model_pack.py --precision compact   # about 390 MB
    uv run python scripts/build_model_pack.py --precision fp32      # about 1.2 GB, bit-for-bit the original

Precisions (measured on the dev split, scripts/compare_model_packs.py):
  fp32     the exported network unchanged.
  fp16     weights stored as 16-bit floats and widened to 32-bit when the model loads, so it computes
           in 32-bit at full speed. Half the download.
  compact  fp16, plus the vocabulary table stored as 8-bit integers. Smallest; scores move slightly.
Ordinary int8 quantisation of the transformer layers is NOT offered: on this model (mDeBERTa-v3) it
loses most detections, including when only the feed-forward layers are quantised.

Needs the dev machine's full environment (torch, gliner, onnx, onnxruntime) once; the pack it writes
needs only numpy, onnxruntime and tokenizers to run. Output: models/packs/<name>-<precision>/ with
model.onnx, tokenizer.json and manifest.json (settings plus a SHA-256 per file), and the licence files
LICENSE (Apache-2.0, the source model), LICENSE.backbone (MIT, the backbone) and NOTICE (what the pack
is and where the licence texts came from). models/ is not in git.

Add the licence files to a pack that was built before they existed. Needs nothing but the standard
library, and does not touch model.onnx, tokenizer.json or manifest.json:

    python scripts/build_model_pack.py --add-licenses models/packs/gliner-multi-pii-v1-fp16

The licence texts live in scripts/pack_licenses/ and are copied byte for byte from upstream files
(see scripts/pack_licenses/README.md); their SHA-256 is checked before they are written.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import shutil
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from privacy_gateway.engine.pack_format import MANIFEST, read_manifest, sha256_file  # noqa: E402

SOURCE = "urchade/gliner_multi_pii-v1"
NAME = "gliner-multi-pii-v1"
BACKBONE = "microsoft/mdeberta-v3-base"

LICENSE_DIR = Path(__file__).resolve().parent / "pack_licenses"
# pack file -> (file in scripts/pack_licenses, its SHA-256). A changed licence text stops the build.
LICENSE_SHA256 = {
    "LICENSE": ("Apache-2.0.txt", "c71d239df91726fc519c6eb72d318ec65820627232b2f796219e87dcf35d0ab4"),
    "LICENSE.backbone": ("MIT-Microsoft.txt", "2f07c72751aed99790b8a4869cf2311df85a860b22ded05fa22803587a48922c"),
}
PRECISION_NOTES = {
    "fp32": "the exported network unchanged",
    "fp16": "weights stored as 16-bit floats and widened to 32-bit when the model loads",
    "compact": "fp16, with the vocabulary table stored as 8-bit integers",
}


def write_licenses(pack: Path, manifest: dict[str, Any]) -> list[str]:
    """Write LICENSE, LICENSE.backbone and NOTICE into a pack folder; returns the names written.

    Only these three files are written. They are not in the manifest, so the manifest digest and the
    hashes of model.onnx and tokenizer.json stay what they were.
    """
    for target, (source, digest) in LICENSE_SHA256.items():
        if sha256_file(LICENSE_DIR / source) != digest:
            raise SystemExit(f"scripts/pack_licenses/{source} is not the upstream text it was copied from")
        shutil.copyfile(LICENSE_DIR / source, pack / target)
    source_info = manifest.get("source") or {}
    precision = str(manifest.get("precision", "fp32"))
    notice = (
        (LICENSE_DIR / "NOTICE.template")
        .read_text(encoding="utf-8")
        .format(
            name=manifest["name"],
            version=manifest["version"],
            precision=precision,
            precision_note=PRECISION_NOTES.get(precision, "see manifest.json"),
            source_model=source_info.get("model") or SOURCE,
            revision=source_info.get("revision") or "not recorded",
            backbone=source_info.get("backbone") or BACKBONE,
        )
    )
    (pack / "NOTICE").write_text(notice, encoding="utf-8")
    return [*LICENSE_SHA256, "NOTICE"]


def export(export_dir: Path) -> str | None:
    """Export the fp32 ONNX file into export_dir; returns the source revision if known."""
    from gliner import GLiNER

    model = GLiNER.from_pretrained(SOURCE)
    model.eval()
    model.export_to_onnx(export_dir, quantize=False)
    try:
        from huggingface_hub import scan_cache_dir

        for repo in scan_cache_dir().repos:
            if repo.repo_id == SOURCE:
                return sorted(repo.revisions, key=lambda r: r.last_modified)[-1].commit_hash
    except Exception:  # the revision is a nice-to-have in the manifest
        pass
    return None


def shrink(src: Path, dst: Path, precision: str) -> None:
    import numpy as np
    import onnx
    from onnx import TensorProto, helper, numpy_helper

    if precision == "fp32":
        shutil.copyfile(src, dst)
        return
    work = src
    if precision == "compact":
        from onnxruntime.quantization import QuantType, quantize_dynamic

        work = dst.with_suffix(".emb8.onnx")
        quantize_dynamic(str(src), str(work), weight_type=QuantType.QUInt8, op_types_to_quantize=["Gather"])
    graph = onnx.load(str(work), load_external_data=True)
    inits, casts = [], []
    for init in graph.graph.initializer:
        if init.data_type == TensorProto.FLOAT and int(np.prod(init.dims)) >= 4096:
            half = numpy_helper.from_array(numpy_helper.to_array(init).astype(np.float16), init.name + "__f16")
            inits.append(half)
            casts.append(
                helper.make_node("Cast", [half.name], [init.name], to=TensorProto.FLOAT, name=init.name + "__cast")
            )
        else:
            inits.append(init)
    nodes = list(graph.graph.node)
    del graph.graph.initializer[:]
    del graph.graph.node[:]
    graph.graph.initializer.extend(inits)
    graph.graph.node.extend(casts + nodes)
    onnx.save(graph, str(dst))
    if work != src:
        work.unlink()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--precision", choices=["fp16", "compact", "fp32"], default="fp16")
    ap.add_argument("--export-dir", type=Path, default=ROOT / "models" / "export")
    ap.add_argument("--reuse-export", action="store_true", help="use the ONNX files already in --export-dir")
    ap.add_argument("--archive", action="store_true", help="also write models/packs/<pack id>.tar.gz to hand out")
    ap.add_argument("--version", default="1.0.0")
    ap.add_argument("--revision", default=None, help="source model revision, when --reuse-export is used")
    ap.add_argument(
        "--add-licenses",
        type=Path,
        metavar="PACK_FOLDER",
        help="only add LICENSE, LICENSE.backbone and NOTICE to this existing pack; nothing else is changed",
    )
    args = ap.parse_args()

    if args.add_licenses is not None:
        existing = read_manifest(args.add_licenses, verify=False, identity=True, pin=False)
        for written in write_licenses(args.add_licenses, existing):
            print(f"wrote {args.add_licenses / written}")
        return

    revision = args.revision
    if not (args.reuse_export and (args.export_dir / "model.onnx").is_file()):
        revision = export(args.export_dir) or revision

    cfg = json.loads((args.export_dir / "gliner_config.json").read_text(encoding="utf-8"))
    if (
        cfg["span_mode"] != "markerV0"
        or cfg["subtoken_pooling"] != "first"
        or cfg["words_splitter_type"] != "whitespace"
    ):
        raise SystemExit(
            "privacy_gateway/engine/onnx_ner.py only implements markerV0 / first-subtoken / whitespace models"
        )

    pack = ROOT / "models" / "packs" / f"{NAME}-{args.precision}"
    pack.mkdir(parents=True, exist_ok=True)
    shrink(args.export_dir / "model.onnx", pack / "model.onnx", args.precision)
    shutil.copyfile(args.export_dir / "tokenizer.json", pack / "tokenizer.json")

    manifest: dict[str, Any] = {
        "format": "privacy-gateway-model-pack/1",
        "name": NAME,
        "version": args.version,
        "precision": args.precision,
        "built_on": dt.date.today().isoformat(),
        "source": {
            "model": SOURCE,
            "revision": revision,
            "license": "Apache-2.0",
            "backbone": cfg["model_name"],
            "backbone_license": "MIT",
        },
        "model": {
            "architecture": "gliner-uniencoder-span",
            "max_len": cfg["max_len"],
            "max_width": cfg["max_width"],
            "ent_token": cfg["ent_token"],
            "sep_token": cfg["sep_token"],
            "max_subword_tokens": None,
        },
        "files": {
            f: {"sha256": sha256_file(pack / f), "bytes": (pack / f).stat().st_size}
            for f in ("model.onnx", "tokenizer.json")
        },
    }
    (pack / MANIFEST).write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    write_licenses(pack, manifest)
    total = sum(v["bytes"] for v in manifest["files"].values())
    print(f"{pack.relative_to(ROOT)}  {total / 1e6:.0f} MB")
    if args.archive:
        from privacy_gateway import packs

        out = packs.archive(pack, pack.parent / f"{packs.pack_id(manifest)}.tar.gz")
        print(f"{out.relative_to(ROOT)}  {out.stat().st_size / 1e6:.0f} MB")


if __name__ == "__main__":
    main()
