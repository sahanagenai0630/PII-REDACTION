"""The model pack format: manifest.json and the SHA-256 check. Needs nothing outside the standard library.

A pack is a folder with exactly these checked files:

    manifest.json    name, version, precision, model settings and one SHA-256 per file below
    model.onnx       the network
    tokenizer.json   the tokenizer

and, optionally, LICENSE, LICENSE.backbone and NOTICE (licence texts of the weights; not hashed).

The manifest is read strictly. A manifest that lists no files would otherwise "verify" with nothing
checked, and one that lists a path outside the folder would have that path hashed, so both are refused
here, before anything is loaded. Every problem is a ModelPackError with one plain sentence: callers
never see a JSON or KeyError traceback from a damaged pack.

What the hashes prove: that the files are the ones the manifest was written for (no corruption, no
partial copy). They do not prove who made the pack, because the manifest travels with the files. To
pin one exact pack, obtain the manifest digest separately and set PG_MODEL_PACK_SHA256 (checked on
every read) or pass it to `privacy-gateway pack install --sha256`.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any

from privacy_gateway.errors import PrivacyGatewayError

MANIFEST = "manifest.json"
FORMAT = "privacy-gateway-model-pack/1"
HASHED_FILES = ("model.onnx", "tokenizer.json")  # the manifest must list exactly these
OPTIONAL_FILES = ("LICENSE", "LICENSE.backbone", "NOTICE")  # copied when present, never hashed
PIN_ENV = "PG_MODEL_PACK_SHA256"
MAX_MANIFEST_BYTES = 1 << 20

_SAFE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
_HEX64 = re.compile(r"[0-9a-fA-F]{64}")


class ModelPackError(RuntimeError, PrivacyGatewayError):
    """The model pack is missing, incomplete or does not match its manifest."""


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def manifest_digest(pack_dir: str | Path) -> str:
    """SHA-256 of manifest.json. It covers the hash of every checked file, so it identifies the pack."""
    path = Path(pack_dir) / MANIFEST
    if not path.is_file():
        raise ModelPackError(f"no {MANIFEST} in model pack {Path(pack_dir)}")
    try:
        return sha256_file(path)
    except OSError as e:
        raise ModelPackError(f"cannot read {MANIFEST} in model pack {Path(pack_dir)}: {e.strerror}") from None


def normalise_digest(value: str) -> str:
    """A SHA-256 as 64 lower-case hex characters ("sha256:" prefix allowed), or ModelPackError."""
    digest = value.strip().lower().removeprefix("sha256:")
    if not _HEX64.fullmatch(digest):
        raise ModelPackError("a SHA-256 digest is 64 hex characters")
    return digest


def pack_id(manifest: dict[str, Any]) -> str:
    """The folder name a pack is installed under: <name>-<precision>-<version>."""
    for key in ("name", "version"):
        if not isinstance(manifest.get(key), str):
            raise ModelPackError(f"model pack manifest has no {key}")
    return f"{manifest['name']}-{manifest.get('precision', 'fp32')}-{manifest['version']}"


def _safe_string(manifest: dict[str, Any], key: str, required: bool) -> None:
    if key not in manifest or manifest[key] is None:
        if required:
            raise ModelPackError(f"model pack manifest has no {key}")
        return
    value = manifest[key]
    if not isinstance(value, str) or not _SAFE.fullmatch(value):
        raise ModelPackError(
            f"model pack manifest has an unusable {key}: it must be 1 to 64 letters, digits, '.', '_' or '-'"
        )


def check_manifest(manifest: Any, identity: bool = True) -> dict[str, Any]:
    """Check the shape of a parsed manifest (no file is touched) and return it."""
    if not isinstance(manifest, dict):
        raise ModelPackError(f"{MANIFEST} is not a JSON object")
    if manifest.get("format") != FORMAT:
        raise ModelPackError(f"unknown model pack format {str(manifest.get('format'))[:80]!r}")
    _safe_string(manifest, "name", required=identity)
    _safe_string(manifest, "version", required=identity)
    _safe_string(manifest, "precision", required=False)
    if not isinstance(manifest.get("model"), dict):
        raise ModelPackError("model pack manifest has no model settings")
    files = manifest.get("files")
    if not isinstance(files, dict):
        raise ModelPackError("model pack manifest has no file list")
    for name in files:
        if not isinstance(name, str) or "/" in name or "\\" in name or name in (".", ".."):
            raise ModelPackError("model pack manifest lists a file name with a path in it")
        if name not in HASHED_FILES:
            raise ModelPackError(
                f"model pack manifest lists an unexpected file {name[:80]!r}: only "
                + " and ".join(HASHED_FILES)
                + " are allowed"
            )
    for name in HASHED_FILES:
        if name not in files:
            raise ModelPackError(f"model pack manifest does not list {name}")
        entry = files[name]
        if not isinstance(entry, dict) or not isinstance(entry.get("sha256"), str):
            raise ModelPackError(f"model pack manifest has no sha256 for {name}")
        if not _HEX64.fullmatch(entry["sha256"]):
            raise ModelPackError(f"model pack manifest has a malformed sha256 for {name}")
        size = entry.get("bytes")
        if size is not None and (isinstance(size, bool) or not isinstance(size, int) or size < 0):
            raise ModelPackError(f"model pack manifest has a malformed size for {name}")
    return manifest


def load_manifest(path: str | Path, identity: bool = True) -> dict[str, Any]:
    """Parse and shape-check one manifest.json file. The files it lists are not looked at."""
    p = Path(path)
    try:
        if p.stat().st_size > MAX_MANIFEST_BYTES:
            raise ModelPackError(f"{MANIFEST} is larger than {MAX_MANIFEST_BYTES} bytes")
        manifest = json.loads(p.read_text(encoding="utf-8"))
    except OSError as e:
        raise ModelPackError(f"cannot read {MANIFEST}: {e.strerror}") from None
    except (ValueError, RecursionError):  # JSONDecodeError and UnicodeDecodeError are ValueErrors
        raise ModelPackError(f"{MANIFEST} is not valid JSON") from None
    return check_manifest(manifest, identity=identity)


def check_pin(pack_dir: str | Path) -> None:
    """If PG_MODEL_PACK_SHA256 is set, the manifest digest must equal it."""
    pin = os.environ.get(PIN_ENV, "").strip()
    if not pin:
        return
    try:
        want = normalise_digest(pin)
    except ModelPackError:
        raise ModelPackError(f"{PIN_ENV} is not a SHA-256 (64 hex characters): no model pack is accepted") from None
    got = manifest_digest(pack_dir)
    if got != want:
        raise ModelPackError(
            f"model pack {Path(pack_dir)} is not the pinned one: its manifest digest is {got}, {PIN_ENV} asks for another"
        )


def read_manifest(
    pack_dir: str | Path, verify: bool = True, *, identity: bool = False, pin: bool = True
) -> dict[str, Any]:
    """Load manifest.json, check its shape and the files it lists, and return it.

    Always checked: the JSON shape, that both files exist and have the stated size, and the
    PG_MODEL_PACK_SHA256 pin when that variable is set. `verify` adds the SHA-256 of each file (reads
    the whole pack). `identity=True` also requires name and version; installing, listing and verifying
    packs always ask for it. `pin=False` skips the pin, for listing what is installed.
    """
    pack = Path(pack_dir)
    path = pack / MANIFEST
    if not path.is_file():
        raise ModelPackError(f"no {MANIFEST} in model pack {pack}")
    manifest = load_manifest(path, identity=identity)
    if pin:
        check_pin(pack)
    for name in HASHED_FILES:
        want = manifest["files"][name]
        f = pack / name
        if not f.is_file():
            raise ModelPackError(f"model pack file missing: {name}")
        size = want.get("bytes")
        try:
            if size is not None and f.stat().st_size != size:
                raise ModelPackError(f"model pack file does not match its manifest: {name} (size differs)")
            if verify and sha256_file(f) != want["sha256"].lower():
                raise ModelPackError(f"model pack file does not match its manifest: {name}")
        except OSError as e:
            raise ModelPackError(f"cannot read model pack file {name}: {e.strerror}") from None
    return manifest
