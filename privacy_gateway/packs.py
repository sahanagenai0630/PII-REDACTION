"""Model packs on this machine: where they live, how one is installed and which one is used.

A pack is a folder with manifest.json, model.onnx and tokenizer.json, and optionally the licence
files LICENSE, LICENSE.backbone and NOTICE (privacy_gateway/engine/pack_format.py). Packs are not
part of the Python package: the model is hundreds of megabytes and is replaced on its own schedule.
They are kept in the user's data folder:

    Linux    $XDG_DATA_HOME/privacy-gateway/packs      (default ~/.local/share/privacy-gateway/packs)
    Windows  %LOCALAPPDATA%\\privacy-gateway\\packs
    macOS    ~/Library/Application Support/privacy-gateway/packs

PG_HOME moves that folder (containers, shared machines); PRIVACY_GATEWAY_HOME is the older name and
is still read. PG_MODEL_PACK (older name PII_MODEL_PACK) names one pack folder directly and wins over
everything installed.

Installing never touches the network: the source is a folder or a .tar.gz / .zip archive already on
disk. It is built to be safe on untrusted input:

- only the known file names are taken out of an archive, and paths inside it are never used;
- the manifest is read first and each file is copied only up to the size the manifest states, with
  4 GB for the whole pack, so a small archive cannot fill the disk;
- every file is checked against the manifest's SHA-256 in a staging folder before anything changes;
- putting a pack in place of an installed one with the same id moves the old folder aside first and
  deletes it only after the new one is there, so a failure leaves the old pack working.
"""

from __future__ import annotations

import gzip
import os
import shutil
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path
from typing import IO, Any

from privacy_gateway.engine.pack_format import (
    HASHED_FILES,
    MANIFEST,
    MAX_MANIFEST_BYTES,
    OPTIONAL_FILES,
    ModelPackError,
    load_manifest,
    manifest_digest,
    normalise_digest,
    pack_id,
    read_manifest,
    sha256_file,
)

__all__ = [
    "MAX_PACK_BYTES",
    "PACK_FILES",
    "activate",
    "active",
    "archive",
    "find_pack",
    "home",
    "install",
    "installed",
    "pack_id",
    "packs_dir",
    "remove",
    "verify",
]

PACK_FILES = (MANIFEST, *HASHED_FILES)
MAX_PACK_BYTES = 4 * 1024**3  # the whole pack, whatever its manifest says
MAX_TEXT_BYTES = 1 << 20  # each of LICENSE, LICENSE.backbone, NOTICE
_ACTIVE = "active.txt"
_ASIDE = ".replaced-"  # <packs>/.replaced-<id>: the previous copy while a reinstall is in flight
_CHUNK = 1 << 20


def _env(*names: str) -> str:
    """The first of these environment variables that is set and not blank (newest name first)."""
    for name in names:
        value = os.environ.get(name, "").strip()
        if value:
            return value
    return ""


def home() -> Path:
    override = _env("PG_HOME", "PRIVACY_GATEWAY_HOME")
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


def _recover(root: Path) -> None:
    """Finish a reinstall that was interrupted between "old folder moved aside" and "new folder in place".

    If the pack folder is missing, the copy that was moved aside is put back. If it is there, the copy
    is no longer needed. Best effort: on a read-only folder nothing changes.
    """
    try:
        asides = [d for d in root.iterdir() if d.name.startswith(_ASIDE) and d.is_dir()]
    except OSError:
        return
    for aside in asides:
        target = root / aside.name[len(_ASIDE) :]
        try:
            if target.exists():
                shutil.rmtree(aside)
            else:
                aside.replace(target)
        except OSError:
            continue


def installed() -> dict[str, dict[str, Any]]:
    """Installed packs by folder name (manifest shape only; files are not re-hashed here)."""
    out: dict[str, dict[str, Any]] = {}
    root = packs_dir()
    if root.is_dir():
        for d in sorted(root.iterdir()):
            if not d.name.startswith(".") and (d / MANIFEST).is_file():
                try:
                    out[d.name] = read_manifest(d, verify=False, identity=True, pin=False)
                except ModelPackError:
                    continue
    return out


def active() -> str | None:
    root = packs_dir()
    marker = root / _ACTIVE
    if marker.is_file():
        name = marker.read_text(encoding="utf-8").strip()
        if name and _is_plain_name(name):
            if not (root / name).exists():
                _recover(root)
            if (root / name / MANIFEST).is_file():
                return name
    names = list(installed())
    return names[0] if len(names) == 1 else None


def _write_active(root: Path, name: str) -> None:
    """Replace active.txt in one step, so a reader never sees a half-written name."""
    fd, tmp = tempfile.mkstemp(dir=root, prefix=".active-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(name + "\n")
        os.replace(tmp, root / _ACTIVE)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def activate(name: str) -> None:
    if name not in installed():
        raise ModelPackError(f"no installed model pack named {name!r}")
    _write_active(packs_dir(), name)


def find_pack() -> Path | None:
    """The pack folder to load: PG_MODEL_PACK (or PII_MODEL_PACK) if set, otherwise the active installed pack."""
    env = _env("PG_MODEL_PACK", "PII_MODEL_PACK")
    if env:
        return Path(env)
    name = active()
    return packs_dir() / name if name else None


def _is_plain_name(name: str) -> bool:
    return bool(name) and not name.startswith(".") and all(c.isalnum() or c in "-._" for c in name)


def _installed_folder(name: str) -> Path:
    if not _is_plain_name(name) or name not in installed():
        raise ModelPackError(f"no installed model pack named {name!r}")
    return packs_dir() / name


def verify(name: str | None = None) -> str:
    """Re-hash every file of the named pack, or of the pack that would load, and return its id."""
    if name is None:
        found = find_pack()
        if found is None:
            raise ModelPackError("no model pack is installed or set: nothing to verify")
        folder = found
    else:
        folder = _installed_folder(name)
    return pack_id(read_manifest(folder, verify=True, identity=True))


def remove(name: str, *, force: bool = False) -> None:
    """Delete an installed pack. The pack in use is refused unless `force` is given."""
    folder = _installed_folder(name)
    root = packs_dir()
    if active() == name:
        if not force:
            raise ModelPackError(
                f"{name} is the model pack in use: switch with `privacy-gateway pack use <name>` first, "
                "or remove it anyway with --force"
            )
        (root / _ACTIVE).unlink(missing_ok=True)
    shutil.rmtree(folder)


# ---------------------------------------------------------------- copying with a size limit
class _Budget:
    """Bytes the pack may still take: the manifest's size per file, and MAX_PACK_BYTES in total."""

    def __init__(self) -> None:
        self.left = MAX_PACK_BYTES

    def copy(self, src: IO[bytes], dest: Path, name: str, limit: int | None) -> None:
        """Copy src to dest, stopping with ModelPackError at the first byte over the limit."""
        allowed = self.left if limit is None else min(limit, self.left)
        written = 0
        with dest.open("wb") as out:
            while True:
                block = src.read(min(_CHUNK, allowed - written + 1))
                if not block:
                    break
                if written + len(block) > allowed:
                    out.close()
                    dest.unlink(missing_ok=True)
                    if limit is not None and limit <= self.left:
                        raise ModelPackError(f"{name} is larger than the {limit} bytes allowed for it")
                    raise ModelPackError(f"model pack is larger than the {MAX_PACK_BYTES} byte limit")
                out.write(block)
                written += len(block)
        self.left -= written


def _limit(manifest: dict[str, Any] | None, name: str) -> int | None:
    if name == MANIFEST:
        return MAX_MANIFEST_BYTES
    if name in OPTIONAL_FILES:
        return MAX_TEXT_BYTES
    size = manifest["files"][name].get("bytes") if manifest else None
    return int(size) if size is not None else None


def _check_stated_size(manifest: dict[str, Any]) -> None:
    stated = sum(int(manifest["files"][f].get("bytes") or 0) for f in HASHED_FILES)
    if stated > MAX_PACK_BYTES:
        raise ModelPackError(f"model pack is larger than the {MAX_PACK_BYTES} byte limit")


def _member_name(member_name: str) -> str | None:
    """The pack file an archive member stands for, or None. The path inside the archive is never used."""
    parts = Path(member_name.replace("\\", "/")).parts
    if not parts or len(parts) > 2 or ".." in parts or parts[0] == "/":
        return None
    return parts[-1] if parts[-1] in PACK_FILES or parts[-1] in OPTIONAL_FILES else None


def _once(seen: set[str], name: str) -> None:
    if name in seen:
        raise ModelPackError(f"archive holds {name} more than once")
    seen.add(name)


def _unpack_zip(archive: Path, dest: Path, budget: _Budget) -> None:
    with zipfile.ZipFile(archive) as z:
        members: dict[str, zipfile.ZipInfo] = {}
        seen: set[str] = set()
        for info in z.infolist():
            name = None if info.is_dir() else _member_name(info.filename)
            if name:
                _once(seen, name)
                members[name] = info
        if MANIFEST not in members:
            raise ModelPackError(f"no {MANIFEST} in {archive.name}")
        with z.open(members[MANIFEST]) as src:
            budget.copy(src, dest / MANIFEST, MANIFEST, MAX_MANIFEST_BYTES)
        manifest = load_manifest(dest / MANIFEST)
        _check_stated_size(manifest)
        for name, info in members.items():
            if name == MANIFEST:
                continue
            limit = _limit(manifest, name)
            if limit is not None and info.file_size > limit:  # the stated size: refuse before writing a byte
                raise ModelPackError(f"{name} is larger than the {limit} bytes allowed for it")
            with z.open(info) as src:
                budget.copy(src, dest / name, name, limit)


def _unpack_tar(archive: Path, dest: Path, budget: _Budget) -> None:
    # A tar is a stream, and the manifest may come after the model. Read the manifest in a first pass
    # (archives written by archive() have it first, so that pass stops at once), then copy with limits.
    manifest: dict[str, Any] | None = None
    with tarfile.open(archive) as t:
        for member in t:
            if member.isfile() and _member_name(member.name) == MANIFEST:
                data = t.extractfile(member)
                if data is not None:
                    with data:
                        budget.copy(data, dest / MANIFEST, MANIFEST, MAX_MANIFEST_BYTES)
                    manifest = load_manifest(dest / MANIFEST)
                break
    if manifest is None:
        raise ModelPackError(f"no {MANIFEST} in {archive.name}")
    _check_stated_size(manifest)
    seen: set[str] = set()
    with tarfile.open(archive) as t:
        for member in t:
            name = _member_name(member.name) if member.isfile() else None
            if not name:
                continue
            _once(seen, name)
            if name == MANIFEST:
                continue
            limit = _limit(manifest, name)
            if limit is not None and member.size > limit:
                raise ModelPackError(f"{name} is larger than the {limit} bytes allowed for it")
            data = t.extractfile(member)
            if data is not None:
                with data:
                    budget.copy(data, dest / name, name, limit)


def _copy_folder(src: Path, dest: Path, budget: _Budget) -> None:
    if not (src / MANIFEST).is_file():
        raise ModelPackError(f"no {MANIFEST} in model pack {src}")
    with (src / MANIFEST).open("rb") as f:
        budget.copy(f, dest / MANIFEST, MANIFEST, MAX_MANIFEST_BYTES)
    manifest = load_manifest(dest / MANIFEST)
    _check_stated_size(manifest)
    for name in (*HASHED_FILES, *OPTIONAL_FILES):
        if (src / name).is_file():
            with (src / name).open("rb") as f:
                budget.copy(f, dest / name, name, _limit(manifest, name))


def _stage(src: Path, staging: Path) -> None:
    budget = _Budget()
    try:
        if src.is_dir():
            _copy_folder(src, staging, budget)
        elif zipfile.is_zipfile(src):
            _unpack_zip(src, staging, budget)
        elif tarfile.is_tarfile(src):
            _unpack_tar(src, staging, budget)
        else:
            raise ModelPackError(f"not a model pack folder, .tar.gz or .zip: {src}")
    except (tarfile.TarError, zipfile.BadZipFile, EOFError, gzip.BadGzipFile) as e:
        raise ModelPackError(f"cannot read the archive {src.name}: {type(e).__name__}") from None


def _swap_in(staging: Path, target: Path) -> None:
    """Put the staged pack at `target`. An existing pack there keeps working if this fails."""
    if not target.exists():
        staging.replace(target)
        return
    aside = target.with_name(_ASIDE + target.name)
    if aside.exists():
        shutil.rmtree(aside)
    target.replace(aside)
    try:
        staging.replace(target)
    except BaseException:
        aside.replace(target)  # the old pack is back in place
        raise
    shutil.rmtree(aside, ignore_errors=True)


def install(source: str | os.PathLike[str], make_active: bool = True, expect_sha256: str | None = None) -> Path:
    """Install a pack from a folder or archive; returns its installed folder. Verifies every file.

    `expect_sha256` is the manifest digest you were given for this pack (docs/component/model-packs.md):
    a pack with any other manifest is refused. PG_MODEL_PACK_SHA256, when set, is checked as well.
    """
    src = Path(source)
    if not src.exists():
        raise ModelPackError(f"no such file or folder: {src}")
    want = normalise_digest(expect_sha256) if expect_sha256 else None
    root = packs_dir()
    root.mkdir(parents=True, exist_ok=True)
    _recover(root)
    with tempfile.TemporaryDirectory(dir=root, prefix=".incoming-") as tmp:
        staging = Path(tmp) / "pack"
        staging.mkdir()
        _stage(src, staging)
        if want is not None and manifest_digest(staging) != want:
            raise ModelPackError(
                f"this is not the expected model pack: its manifest digest is {manifest_digest(staging)}"
            )
        manifest = read_manifest(staging, verify=True, identity=True)
        name = pack_id(manifest)
        if not _is_plain_name(name):
            raise ModelPackError(f"model pack has an unusable name: {name!r}")
        target = root / name
        _swap_in(staging, target)
    if make_active:
        activate(name)
    return target


# ---------------------------------------------------------------- handing a pack out
def _add(t: tarfile.TarFile, path: Path, arcname: str) -> None:
    """Add one file with nothing of this machine in its header: no owner, no group, no time."""
    info = tarfile.TarInfo(arcname)
    info.size = path.stat().st_size
    info.mode = 0o644
    info.mtime = 0
    info.uid = info.gid = 0
    info.uname = info.gname = ""
    with path.open("rb") as f:
        t.addfile(info, f)


def archive(pack_dir: str | os.PathLike[str], out: str | os.PathLike[str]) -> Path:
    """Write a pack folder as one .tar.gz, after checking it against its manifest.

    The same pack always gives the same bytes (fixed order, owner, group and time), so the archive's
    SHA-256 can be published. It is written to `<out>.sha256` in the format `sha256sum -c` reads.
    """
    pack = Path(pack_dir)
    manifest = read_manifest(pack, verify=True, identity=True)
    out_path = Path(out)
    prefix = pack_id(manifest)
    names = [MANIFEST, *(f for f in OPTIONAL_FILES if (pack / f).is_file()), *reversed(HASHED_FILES)]
    with (
        out_path.open("wb") as raw,
        gzip.GzipFile(filename="", mode="wb", fileobj=raw, compresslevel=1, mtime=0) as gz,
        tarfile.open(fileobj=gz, mode="w", format=tarfile.PAX_FORMAT) as t,
    ):
        for name in names:
            _add(t, pack / name, f"{prefix}/{name}")
    sidecar = out_path.with_name(out_path.name + ".sha256")
    sidecar.write_text(f"{sha256_file(out_path)}  {out_path.name}\n", encoding="utf-8")
    return out_path
