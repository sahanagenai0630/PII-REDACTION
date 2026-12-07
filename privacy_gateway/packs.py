"""Model packs on this machine: where they live, how one is installed and which one is used.

A pack is a folder with manifest.json, model.onnx and tokenizer.json (privacy_gateway/engine/onnx_ner.py).
Packs are not part of the Python package: the model is hundreds of megabytes and is replaced on its
own schedule. They are kept in the user's data folder:

    Linux    $XDG_DATA_HOME/privacy-gateway/packs      (default ~/.local/share/privacy-gateway/packs)
    Windows  %LOCALAPPDATA%\\privacy-gateway\\packs
    macOS    ~/Library/Application Support/privacy-gateway/packs

PRIVACY_GATEWAY_HOME moves that folder (containers, shared machines). PII_MODEL_PACK names one pack
folder directly and wins over everything installed. Installing never touches the network: the source
is a folder or a .tar.gz / .zip archive already on disk, and every file is checked against the
manifest's SHA-256 before the pack becomes the active one.
"""

from __future__ import annotations

import os
import shutil
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path
from typing import Any

from privacy_gateway.engine.pack_format import MANIFEST, ModelPackError, read_manifest

PACK_FILES = (MANIFEST, "model.onnx", "tokenizer.json")
_ACTIVE = "active.txt"


def home() -> Path:
    override = os.environ.get("PRIVACY_GATEWAY_HOME", "").strip()
    if override:
        return Path(override)
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "privacy-gateway"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "privacy-gateway"
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "privacy-gateway"


def packs_dir() -> Path:
    return home() / "packs"


def pack_id(manifest: dict[str, Any]) -> str:
    return f"{manifest['name']}-{manifest.get('precision', 'fp32')}-{manifest['version']}"


def installed() -> dict[str, dict[str, Any]]:
    """Installed packs by folder name (manifest only; files are not re-hashed here)."""
    out: dict[str, dict[str, Any]] = {}
    root = packs_dir()
    if root.is_dir():
        for d in sorted(root.iterdir()):
            if (d / MANIFEST).is_file():
                try:
                    out[d.name] = read_manifest(d, verify=False)
                except (ModelPackError, ValueError, KeyError):
                    continue
    return out


def active() -> str | None:
    marker = packs_dir() / _ACTIVE
    if marker.is_file():
        name = marker.read_text(encoding="utf-8").strip()
        if name and (packs_dir() / name / MANIFEST).is_file():
            return name
    names = list(installed())
    return names[0] if len(names) == 1 else None


def activate(name: str) -> None:
    if name not in installed():
        raise ModelPackError(f"no installed model pack named {name!r}")
    (packs_dir() / _ACTIVE).write_text(name + "\n", encoding="utf-8")


def find_pack() -> Path | None:
    """The pack folder to load: PII_MODEL_PACK if set, otherwise the active installed pack."""
    env = os.environ.get("PII_MODEL_PACK", "").strip()
    if env:
        return Path(env)
    name = active()
    return packs_dir() / name if name else None


def _unpack(archive: Path, dest: Path) -> None:
    """Copy only the three pack files out of an archive. Paths inside the archive are never trusted."""

    def wanted(member_name: str) -> str | None:
        parts = Path(member_name.replace("\\", "/")).parts
        return parts[-1] if parts and len(parts) <= 2 and parts[-1] in PACK_FILES else None

    if zipfile.is_zipfile(archive):
        with zipfile.ZipFile(archive) as z:
            for info in z.infolist():
                name = None if info.is_dir() else wanted(info.filename)
                if name:
                    with z.open(info) as src, (dest / name).open("wb") as out:
                        shutil.copyfileobj(src, out)
    elif tarfile.is_tarfile(archive):
        with tarfile.open(archive) as t:
            for member in t:
                name = wanted(member.name) if member.isfile() else None
                data = t.extractfile(member) if name else None
                if name and data is not None:
                    with data, (dest / name).open("wb") as out:
                        shutil.copyfileobj(data, out)
    else:
        raise ModelPackError(f"not a model pack folder, .tar.gz or .zip: {archive}")


def install(source: str | os.PathLike[str], make_active: bool = True) -> Path:
    """Install a pack from a folder or archive; returns its installed folder. Verifies every file."""
    src = Path(source)
    if not src.exists():
        raise ModelPackError(f"no such file or folder: {src}")
    root = packs_dir()
    root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root, prefix=".incoming-") as tmp:
        staging = Path(tmp) / "pack"
        staging.mkdir()
        if src.is_dir():
            for name in PACK_FILES:
                if (src / name).is_file():
                    shutil.copyfile(src / name, staging / name)
        else:
            _unpack(src, staging)
        manifest = read_manifest(staging, verify=True)
        name = pack_id(manifest)
        if not all(c.isalnum() or c in "-._" for c in name) or name.startswith("."):
            raise ModelPackError(f"model pack has an unusable name: {name!r}")
        target = root / name
        if target.exists():
            shutil.rmtree(target)
        staging.replace(target)
    if make_active:
        activate(name)
    return target


def archive(pack_dir: str | os.PathLike[str], out: str | os.PathLike[str]) -> Path:
    """Write a pack folder as one .tar.gz, after checking it against its manifest."""
    pack = Path(pack_dir)
    manifest = read_manifest(pack, verify=True)
    out_path = Path(out)
    with tarfile.open(out_path, "w:gz", compresslevel=1) as t:
        for name in PACK_FILES:
            t.add(pack / name, arcname=f"{pack_id(manifest)}/{name}")
    return out_path
