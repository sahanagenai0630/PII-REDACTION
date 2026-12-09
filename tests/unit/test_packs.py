"""Model packs: the manifest is read strictly, installs are size-bounded and never leave a broken pack.

Every pack here is a tiny fake in tmp_path; no model is loaded. Every value is made up.
"""

from __future__ import annotations

import io
import json
import tarfile
import zipfile
from pathlib import Path
from typing import Any

import pytest

from privacy_gateway import packs
from privacy_gateway.engine import model
from privacy_gateway.engine.pack_format import (
    ModelPackError,
    load_manifest,
    manifest_digest,
    read_manifest,
    sha256_file,
)

ROOT = Path(__file__).resolve().parents[2]
PACK_ID = "test-model-fp16-1.0.0"


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for name in ("PRIVACY_GATEWAY_HOME", "PII_MODEL_PACK", "PG_MODEL_PACK", "PG_MODEL_PACK_SHA256"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("PG_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(model, "_pack_override", None, raising=False)
    return tmp_path


def _pack(root: Path, version: str = "1.0.0", weights: bytes = b"weights") -> Path:
    d = root / f"src-{version}-{len(list(root.iterdir()))}"
    d.mkdir()
    (d / "model.onnx").write_bytes(weights)
    (d / "tokenizer.json").write_text("{}", encoding="utf-8")
    _write_manifest(d)
    return d


def _write_manifest(d: Path, **changes: Any) -> dict[str, Any]:
    manifest: dict[str, Any] = {
        "format": "privacy-gateway-model-pack/1",
        "name": "test-model",
        "version": d.name.split("-")[1],
        "precision": "fp16",
        "model": {},
        "files": {
            f: {"sha256": sha256_file(d / f), "bytes": (d / f).stat().st_size} for f in ("model.onnx", "tokenizer.json")
        },
    }
    manifest.update(changes)
    for key in [k for k, v in manifest.items() if v is ...]:
        del manifest[key]
    (d / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return manifest


# ---------------------------------------------------------------- the manifest is read strictly
def test_a_manifest_that_lists_no_files_is_refused(home: Path) -> None:
    src = _pack(home)
    _write_manifest(src, files={})
    with pytest.raises(ModelPackError, match="does not list model.onnx"):
        read_manifest(src)
    with pytest.raises(ModelPackError):
        packs.install(src)
    assert packs.installed() == {}


def test_a_manifest_may_list_only_the_two_pack_files(home: Path) -> None:
    src = _pack(home)
    files = _write_manifest(src)["files"]
    (src / "extra.bin").write_bytes(b"x")
    _write_manifest(src, files={**files, "extra.bin": {"sha256": sha256_file(src / "extra.bin")}})
    with pytest.raises(ModelPackError, match="unexpected file"):
        read_manifest(src)
    _write_manifest(src, files={**files, "../outside.txt": {"sha256": "0" * 64}})
    with pytest.raises(ModelPackError, match="path in it"):
        read_manifest(src)
    _write_manifest(src, files={"model.onnx": files["model.onnx"], "tokenizer.json": {"bytes": 2}})
    with pytest.raises(ModelPackError, match="no sha256 for tokenizer.json"):
        read_manifest(src)


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"name": ...}, "no name"),
        ({"version": ...}, "no version"),
        ({"name": "../../etc"}, "unusable name"),
        ({"name": "x" * 65}, "unusable name"),
        ({"version": "1.0/../2"}, "unusable version"),
        ({"precision": "fp 16"}, "unusable precision"),
        ({"model": []}, "no model settings"),
        ({"files": []}, "no file list"),
    ],
)
def test_bad_manifest_fields_are_one_plain_error(home: Path, changes: dict[str, Any], message: str) -> None:
    src = _pack(home)
    _write_manifest(src, **changes)
    with pytest.raises(ModelPackError, match=message):
        read_manifest(src, identity=True)
    with pytest.raises(ModelPackError, match=message):
        packs.install(src)


def test_invalid_json_and_non_objects_are_model_pack_errors(home: Path) -> None:
    src = _pack(home)
    for content in (b"{not json", b"\xff\xfe", b"[1, 2]", b'"text"'):
        (src / "manifest.json").write_bytes(content)
        with pytest.raises(ModelPackError):
            read_manifest(src)
        with pytest.raises(ModelPackError):
            packs.install(src)


def test_a_file_of_the_wrong_size_is_refused_without_hashing(home: Path) -> None:
    src = _pack(home)
    (src / "model.onnx").write_bytes(b"weights and more")
    with pytest.raises(ModelPackError, match="size differs"):
        read_manifest(src, verify=False)


def test_the_local_pack_still_validates() -> None:
    local = ROOT / "models" / "packs" / "gliner-multi-pii-v1-fp16"
    if not (local / "manifest.json").is_file():
        pytest.skip("model pack not built")
    assert read_manifest(local, verify=False, identity=True)["name"] == "gliner-multi-pii-v1"


# ---------------------------------------------------------------- the pin
def test_manifest_digest_is_the_sha256_of_the_manifest_file(home: Path) -> None:
    src = _pack(home)
    assert manifest_digest(src) == sha256_file(src / "manifest.json")
    with pytest.raises(ModelPackError, match="no manifest"):
        manifest_digest(home / "nowhere")


def test_the_environment_pin_refuses_any_other_pack(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    src = _pack(home)
    monkeypatch.setenv("PG_MODEL_PACK_SHA256", "0" * 64)
    with pytest.raises(ModelPackError, match="not the pinned one"):
        read_manifest(src, verify=False)
    with pytest.raises(ModelPackError, match="not the pinned one"):
        packs.install(src)
    monkeypatch.setenv("PG_MODEL_PACK_SHA256", "not-a-digest")
    with pytest.raises(ModelPackError, match="no model pack is accepted"):
        read_manifest(src, verify=False)
    monkeypatch.setenv("PG_MODEL_PACK_SHA256", "sha256:" + manifest_digest(src).upper())
    assert packs.install(src).name == PACK_ID


def test_install_checks_the_expected_digest(home: Path) -> None:
    src = _pack(home)
    with pytest.raises(ModelPackError, match="not the expected model pack"):
        packs.install(src, expect_sha256="1" * 64)
    with pytest.raises(ModelPackError, match="64 hex"):
        packs.install(src, expect_sha256="abc")
    assert packs.installed() == {}
    target = packs.install(src, expect_sha256=manifest_digest(src))
    assert manifest_digest(target) == manifest_digest(src)


# ---------------------------------------------------------------- size limits
def _zip(out: Path, src: Path, **replace: bytes) -> Path:
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name in ("manifest.json", "model.onnx", "tokenizer.json"):
            z.writestr(f"pack/{name}", replace.get(name.split(".")[0], (src / name).read_bytes()))
    return out


def test_a_zip_whose_model_is_larger_than_stated_is_refused(home: Path) -> None:
    src = _pack(home)
    bomb = _zip(home / "bomb.zip", src, model=b"\0" * 5_000_000)
    assert bomb.stat().st_size < 50_000  # small on disk, large when unpacked
    with pytest.raises(ModelPackError, match="larger than"):
        packs.install(bomb)
    assert packs.installed() == {}
    assert list(packs.packs_dir().iterdir()) == []  # nothing staged is left behind


def test_copying_stops_at_the_first_byte_over_the_limit(tmp_path: Path) -> None:
    class Endless(io.RawIOBase):
        served = 0

        def read(self, size: int = -1) -> bytes:
            self.served += size
            return b"\0" * size

    stream = Endless()
    with pytest.raises(ModelPackError, match="larger than the 1000 bytes"):
        packs._Budget().copy(stream, tmp_path / "model.onnx", "model.onnx", 1000)  # type: ignore[arg-type]
    assert stream.served == 1001  # one byte past the limit, then it stopped
    assert not (tmp_path / "model.onnx").exists()


def test_a_tar_whose_member_is_larger_than_stated_is_refused(home: Path) -> None:
    src = _pack(home)
    out = home / "big.tar.gz"
    (src / "model.onnx").write_bytes(b"\0" * 100_000)  # the manifest still states 7 bytes
    with tarfile.open(out, "w:gz") as t:
        for name in ("model.onnx", "tokenizer.json", "manifest.json"):  # manifest last on purpose
            t.add(src / name, arcname=f"p/{name}")
    with pytest.raises(ModelPackError, match="larger than"):
        packs.install(out)


def test_the_whole_pack_has_a_cap(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    src = _pack(home, weights=b"w" * 4000)
    monkeypatch.setattr(packs, "MAX_PACK_BYTES", 1000)
    with pytest.raises(ModelPackError, match="1000 byte limit"):
        packs.install(src)
    manifest = _write_manifest(src)
    del manifest["files"]["model.onnx"]["bytes"]  # no stated size: only the cap can stop it
    (src / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ModelPackError, match="1000 byte limit"):
        packs.install(src)


def test_an_archive_with_a_file_twice_or_no_manifest_is_refused(home: Path) -> None:
    src = _pack(home)
    twice = home / "twice.zip"
    with zipfile.ZipFile(twice, "w") as z:
        for folder in ("a", "b"):
            z.write(src / "model.onnx", f"{folder}/model.onnx")
        z.write(src / "manifest.json", "a/manifest.json")
        z.write(src / "tokenizer.json", "a/tokenizer.json")
    with pytest.raises(ModelPackError, match="more than once"):
        packs.install(twice)
    empty = home / "empty.zip"
    with zipfile.ZipFile(empty, "w") as z:
        z.writestr("readme.txt", "nothing here")
    with pytest.raises(ModelPackError, match="no manifest.json"):
        packs.install(empty)
    (home / "notes.txt").write_text("not an archive", encoding="utf-8")
    with pytest.raises(ModelPackError, match="not a model pack"):
        packs.install(home / "notes.txt")


# ---------------------------------------------------------------- reinstall, verify, remove
def test_a_failed_reinstall_leaves_the_old_pack_working(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = packs.install(_pack(home, weights=b"old one"))
    real_replace = Path.replace

    def failing(self: Path, dest: Any) -> Path:
        if self.name == "pack":  # the staged folder moving into place
            raise OSError(28, "No space left on device", str(dest))
        return real_replace(self, dest)

    with monkeypatch.context() as patched:
        patched.setattr(Path, "replace", failing)
        with pytest.raises(OSError, match="No space"):
            packs.install(_pack(home, weights=b"new one"))
    assert (target / "model.onnx").read_bytes() == b"old one"
    assert packs.verify() == PACK_ID
    assert sorted(p.name for p in packs.packs_dir().iterdir()) == ["active.txt", PACK_ID]

    packs.install(_pack(home, weights=b"new one"))
    assert (target / "model.onnx").read_bytes() == b"new one"
    assert packs.verify(PACK_ID) == PACK_ID
    assert sorted(p.name for p in packs.packs_dir().iterdir()) == ["active.txt", PACK_ID]


def test_an_interrupted_reinstall_is_recovered(home: Path) -> None:
    target = packs.install(_pack(home))
    aside = target.with_name(".replaced-" + target.name)
    target.replace(aside)  # as if the process died between "old moved aside" and "new in place"
    assert list(packs.installed()) == []  # the copy set aside is not listed as a pack
    assert packs.active() == PACK_ID and target.is_dir() and not aside.exists()
    assert packs.find_pack() == target


def test_a_tampered_reinstall_does_not_replace_the_pack(home: Path) -> None:
    target = packs.install(_pack(home, weights=b"good"))
    bad = _pack(home, weights=b"good")
    (bad / "model.onnx").write_bytes(b"evil")
    with pytest.raises(ModelPackError, match="does not match"):
        packs.install(bad)
    assert (target / "model.onnx").read_bytes() == b"good"


def test_verify_detects_a_changed_file(home: Path) -> None:
    target = packs.install(_pack(home))
    assert packs.verify() == PACK_ID == packs.verify(PACK_ID)
    (target / "model.onnx").write_bytes(b"WEIGHTS")  # same size, other bytes
    with pytest.raises(ModelPackError, match="does not match its manifest: model.onnx"):
        packs.verify()
    with pytest.raises(ModelPackError, match="no installed model pack"):
        packs.verify("no-such-pack")
    with pytest.raises(ModelPackError, match="no installed model pack"):
        packs.verify("../" + PACK_ID)


def test_verify_without_any_pack_says_so(home: Path) -> None:
    with pytest.raises(ModelPackError, match="nothing to verify"):
        packs.verify()


def test_remove_refuses_the_pack_in_use_and_unknown_names(home: Path) -> None:
    packs.install(_pack(home, "1.0.0"))
    packs.install(_pack(home, "2.0.0"))
    assert packs.active() == "test-model-fp16-2.0.0"
    with pytest.raises(ModelPackError, match="in use"):
        packs.remove("test-model-fp16-2.0.0")
    with pytest.raises(ModelPackError, match="no installed model pack"):
        packs.remove("no-such-pack")
    with pytest.raises(ModelPackError, match="no installed model pack"):
        packs.remove("..")
    packs.remove(PACK_ID)
    assert list(packs.installed()) == ["test-model-fp16-2.0.0"]
    packs.remove("test-model-fp16-2.0.0", force=True)
    assert packs.installed() == {} and packs.find_pack() is None


def test_install_without_activating_keeps_the_pack_in_use(home: Path) -> None:
    packs.install(_pack(home, "1.0.0"))
    packs.install(_pack(home, "2.0.0"), make_active=False)
    assert packs.active() == PACK_ID
    assert (packs.packs_dir() / "active.txt").read_text(encoding="utf-8") == PACK_ID + "\n"
    assert not [p for p in packs.packs_dir().iterdir() if p.name.startswith(".")]  # no temporary file left


# ---------------------------------------------------------------- environment names
def test_new_variable_names_win_over_the_old_ones(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PRIVACY_GATEWAY_HOME", str(tmp_path / "old"))
    monkeypatch.delenv("PG_HOME", raising=False)
    assert packs.home() == tmp_path / "old"
    monkeypatch.setenv("PG_HOME", str(tmp_path / "new"))
    assert packs.home() == tmp_path / "new"
    monkeypatch.setenv("PII_MODEL_PACK", "/packs/old")
    monkeypatch.delenv("PG_MODEL_PACK", raising=False)
    assert packs.find_pack() == Path("/packs/old")
    monkeypatch.setenv("PG_MODEL_PACK", "/packs/new")
    assert packs.find_pack() == Path("/packs/new")


# ---------------------------------------------------------------- licence files and the archive
def _with_licences(src: Path) -> Path:
    (src / "LICENSE").write_text("made-up licence text\n", encoding="utf-8")
    (src / "LICENSE.backbone").write_text("made-up backbone licence\n", encoding="utf-8")
    (src / "NOTICE").write_text("made-up notice\n", encoding="utf-8")
    return src


def test_licence_files_survive_install_and_archive(home: Path) -> None:
    src = _with_licences(_pack(home))
    (src / "stray.txt").write_text("not part of a pack", encoding="utf-8")
    target = packs.install(src)
    assert sorted(p.name for p in target.iterdir()) == [
        "LICENSE",
        "LICENSE.backbone",
        "NOTICE",
        "manifest.json",
        "model.onnx",
        "tokenizer.json",
    ]
    out = packs.archive(target, home / "out.tar.gz")
    with tarfile.open(out) as t:
        names = t.getnames()
        assert names[0] == f"{PACK_ID}/manifest.json"  # first, so an install finds it at once
        assert {n.split("/")[1] for n in names} == {p.name for p in target.iterdir()}
        assert all(m.uid == 0 and m.gid == 0 and m.mtime == 0 and not m.uname and not m.gname for m in t.getmembers())
    packs.remove(PACK_ID, force=True)
    again = packs.install(out)
    assert (again / "NOTICE").read_text(encoding="utf-8") == "made-up notice\n"
    assert (again / "LICENSE.backbone").is_file() and manifest_digest(again) == manifest_digest(src)


def test_licence_files_are_not_hashed_but_are_size_limited(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    src = _with_licences(_pack(home))
    before = manifest_digest(src)
    (src / "NOTICE").write_text("another made-up notice\n", encoding="utf-8")
    assert manifest_digest(src) == before and read_manifest(src)["name"] == "test-model"
    monkeypatch.setattr(packs, "MAX_TEXT_BYTES", 10)
    with pytest.raises(ModelPackError, match="LICENSE is larger than the 10 bytes"):
        packs.install(src)


def test_the_archive_is_the_same_bytes_every_time_and_has_a_checksum_file(home: Path) -> None:
    src = _with_licences(_pack(home))
    first = packs.archive(src, home / "a.tar.gz").read_bytes()
    (src / "model.onnx").touch()  # a new modification time must not change the archive
    second = packs.archive(src, home / "b.tar.gz").read_bytes()
    assert first == second
    sidecar = (home / "a.tar.gz.sha256").read_text(encoding="utf-8")
    assert sidecar == f"{sha256_file(home / 'a.tar.gz')}  a.tar.gz\n"


def test_archive_refuses_a_pack_that_does_not_match_its_manifest(home: Path) -> None:
    src = _pack(home)
    (src / "model.onnx").write_bytes(b"WEIGHTS")
    with pytest.raises(ModelPackError, match="does not match"):
        packs.archive(src, home / "out.tar.gz")


def test_load_manifest_reads_the_shape_without_the_files(tmp_path: Path) -> None:
    src = _pack(tmp_path)
    (src / "model.onnx").unlink()
    assert load_manifest(src / "manifest.json")["version"] == "1.0.0"


# ---------------------------------------------------------------- the build script's licence step
def test_add_licenses_writes_three_files_and_nothing_else(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import importlib.util
    import sys

    spec = importlib.util.spec_from_file_location("build_model_pack", ROOT / "scripts" / "build_model_pack.py")
    assert spec is not None and spec.loader is not None
    build = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build)
    src = _pack(home)
    _write_manifest(src, source={"model": "made-up/model", "revision": "abc123", "backbone": "made-up/backbone"})
    before = {p.name: p.read_bytes() for p in src.iterdir()}
    monkeypatch.setattr(sys, "argv", ["build_model_pack.py", "--add-licenses", str(src)])
    build.main()
    assert {p.name for p in src.iterdir()} == {*before, "LICENSE", "LICENSE.backbone", "NOTICE"}
    assert all((src / name).read_bytes() == content for name, content in before.items())
    licences = ROOT / "scripts" / "pack_licenses"
    assert (src / "LICENSE").read_bytes() == (licences / "Apache-2.0.txt").read_bytes()
    assert (src / "LICENSE.backbone").read_bytes() == (licences / "MIT-Microsoft.txt").read_bytes()
    assert (
        b"Apache License" in (src / "LICENSE").read_bytes()
        and b"MIT License" in (src / "LICENSE.backbone").read_bytes()
    )
    notice = (src / "NOTICE").read_text(encoding="utf-8")
    for expected in (
        "made-up/model",
        "abc123",
        "converted to ONNX",
        "Precision: fp16",
        "made-up/backbone",
        "copied from",
    ):
        assert expected in notice
    assert packs.install(src).name == PACK_ID  # still a valid pack, licence files included
