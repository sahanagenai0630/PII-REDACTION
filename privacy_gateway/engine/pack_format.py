"""The model pack format: manifest.json and the SHA-256 check. Needs nothing outside the standard library."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

MANIFEST = "manifest.json"


class ModelPackError(RuntimeError):
    """The model pack is missing, incomplete or does not match its manifest."""


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def read_manifest(pack_dir: str | Path, verify: bool = True) -> dict[str, Any]:
    """Load manifest.json and, unless verify is off, check every listed file against its SHA-256."""
    pack = Path(pack_dir)
    path = pack / MANIFEST
    if not path.is_file():
        raise ModelPackError(f"no {MANIFEST} in model pack {pack}")
    manifest: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    if manifest.get("format") != "privacy-gateway-model-pack/1":
        raise ModelPackError(f"unknown model pack format {manifest.get('format')!r}")
    for name, want in manifest["files"].items():
        f = pack / name
        if not f.is_file():
            raise ModelPackError(f"model pack file missing: {name}")
        if verify and sha256_file(f) != want["sha256"]:
            raise ModelPackError(f"model pack file does not match its manifest: {name}")
    return manifest
