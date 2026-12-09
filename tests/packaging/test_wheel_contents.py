"""What is inside the wheel a customer installs.

The wheel is built once from the working tree and opened as a zip file. These tests guard the
promises made about the package: it is typed, it has the command, it carries only the component
(not the POC around it), and it names no external LLM provider.
"""

from __future__ import annotations

import shutil
import subprocess
import tomllib
import zipfile
from pathlib import Path

import pytest

import privacy_gateway

ROOT = Path(__file__).resolve().parents[2]
PYPROJECT = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))

# Top-level folders of the repository that belong to the POC or to development, never to the wheel.
NOT_PACKAGED = ("api/", "app/", "eval/", "evaluation/", "datagen/", "tests/", "ui/", "scripts/", "examples/")
# Names that only the POC's own LLM providers use. The component ships no provider: the customer
# configures the answering LLM.
POC_ONLY_WORDS = ("genai", "GEMINI", "complete_baseline")


@pytest.fixture(scope="module")
def wheel(tmp_path_factory: pytest.TempPathFactory) -> zipfile.ZipFile:
    uv = shutil.which("uv")
    if uv is None:
        pytest.skip("uv is not installed, so the wheel cannot be built here")
    out = tmp_path_factory.mktemp("wheel")
    done = subprocess.run(
        [uv, "build", "--wheel", "--out-dir", str(out), str(ROOT)],
        capture_output=True,
        text=True,
        timeout=600,
    )
    assert done.returncode == 0, f"uv build failed:\n{done.stderr[-2000:]}"
    built = list(out.glob("privacy_gateway-*.whl"))
    assert len(built) == 1, f"expected one wheel, found {[p.name for p in built]}"
    return zipfile.ZipFile(built[0])


def _dist_info(wheel: zipfile.ZipFile, name: str) -> str:
    matches = [n for n in wheel.namelist() if n.endswith(f".dist-info/{name}")]
    assert len(matches) == 1, f"{name}: {matches}"
    return wheel.read(matches[0]).decode("utf-8")


def test_wheel_is_typed(wheel: zipfile.ZipFile) -> None:
    assert "privacy_gateway/py.typed" in wheel.namelist()


def test_wheel_has_the_command(wheel: zipfile.ZipFile) -> None:
    entry_points = _dist_info(wheel, "entry_points.txt")
    assert "[console_scripts]" in entry_points
    assert "privacy-gateway = privacy_gateway.cli:main" in entry_points


def test_wheel_holds_only_the_component(wheel: zipfile.ZipFile) -> None:
    names = wheel.namelist()
    stray = [n for n in names if n.startswith(NOT_PACKAGED)]
    assert stray == []
    outside = [n for n in names if not n.startswith("privacy_gateway/") and ".dist-info/" not in n]
    assert outside == []


def test_wheel_holds_no_model_weights(wheel: zipfile.ZipFile) -> None:
    heavy = [i.filename for i in wheel.infolist() if i.filename.endswith((".onnx", ".safetensors", ".gguf", ".bin"))]
    assert heavy == []
    assert sum(i.file_size for i in wheel.infolist()) < 2_000_000


def test_wheel_names_no_poc_llm_provider(wheel: zipfile.ZipFile) -> None:
    """The POC's Gemini and Ollama-baseline providers live in api/, outside the package."""
    found = []
    for name in wheel.namelist():
        if not name.startswith("privacy_gateway/"):
            continue  # the third-party notices in dist-info list POC-only items on purpose
        text = wheel.read(name).decode("utf-8", errors="replace")
        found += [(name, word) for word in POC_ONLY_WORDS if word in text]
    assert found == []


def test_metadata_python_versions(wheel: zipfile.ZipFile) -> None:
    metadata = _dist_info(wheel, "METADATA")
    wanted = PYPROJECT["project"]["requires-python"]
    line = next(line for line in metadata.splitlines() if line.startswith("Requires-Python:"))
    declared = {part.strip() for part in line.split(":", 1)[1].split(",")}
    assert declared == {part.strip() for part in wanted.split(",")}
    assert declared == {">=3.11", "<3.15"}


def test_metadata_core_dependencies_stay_small(wheel: zipfile.ZipFile) -> None:
    """The plain install is three libraries. Everything else is behind an extra."""
    metadata = _dist_info(wheel, "METADATA")
    core = set()
    for line in metadata.splitlines():
        if line.startswith("Requires-Dist:") and "extra ==" not in line:
            requirement = line.split(":", 1)[1].strip()
            core.add(requirement.split("<")[0].split(">")[0].split("=")[0].split(";")[0].strip())
    assert core == {"pydantic", "cryptography", "httpx"}


def test_metadata_carries_the_third_party_notices(wheel: zipfile.ZipFile) -> None:
    assert "License-File: THIRD_PARTY_LICENSES.md" in _dist_info(wheel, "METADATA")
    assert any(n.endswith(".dist-info/licenses/THIRD_PARTY_LICENSES.md") for n in wheel.namelist())


def test_version_is_the_same_everywhere(wheel: zipfile.ZipFile) -> None:
    version = PYPROJECT["project"]["version"]
    assert privacy_gateway.__version__ == version
    assert f"Version: {version}" in _dist_info(wheel, "METADATA").splitlines()


# ---------------------------------------------------------------- the source archive
# What the wheel's readme, the error messages and the CLI point to. A customer who gets the wheel and
# the source archive must find each of these in the archive.
SDIST_MUST_HAVE = (
    "PACKAGE.md",
    "CHANGELOG.md",
    "SECURITY.md",
    "THIRD_PARTY_LICENSES.md",
    "pyproject.toml",
    "uv.lock",
    "Dockerfile.component",
    "privacy_gateway/gateway.py",
    "docs/component/index.md",
    "docs/component/model-packs.md",
    "docs/component/holds-and-errors.md",
    "docs/component/cli.md",
    "docs/component/openapi.yaml",
    "docs/product/delivery.md",
    "docs/results/test_results.md",
    "examples/README.md",
    "examples/01_rules_quickstart.py",
    "deploy/component/README.md",
    "deploy/component/env.example",
    "scripts/check_no_egress.sh",
)
# The POC, the tests, the data and the model stay in the repository.
SDIST_MUST_NOT_HAVE = ("api/", "app/", "eval/", "evaluation/", "datagen/", "tests/", "ui/", "data/", "models/", "runs/")


def test_source_archive_carries_the_documents_the_wheel_points_to(tmp_path_factory: pytest.TempPathFactory) -> None:
    import tarfile

    uv = shutil.which("uv")
    if uv is None:
        pytest.skip("uv is not installed, so the source archive cannot be built here")
    out = tmp_path_factory.mktemp("sdist")
    done = subprocess.run(
        [uv, "build", "--sdist", "--out-dir", str(out), str(ROOT)], capture_output=True, text=True, timeout=600
    )
    assert done.returncode == 0, f"uv build failed:\n{done.stderr[-2000:]}"
    built = list(out.glob("privacy_gateway-*.tar.gz"))
    assert len(built) == 1, f"expected one source archive, found {[p.name for p in built]}"
    with tarfile.open(built[0]) as archive:
        names = {name.split("/", 1)[1] for name in archive.getnames() if "/" in name}
        sizes = sum(member.size for member in archive.getmembers())
    assert [name for name in SDIST_MUST_HAVE if name not in names] == []
    assert sorted(name for name in names if name.startswith(SDIST_MUST_NOT_HAVE)) == []
    assert not any(name.endswith((".onnx", ".safetensors", ".gguf", ".env")) for name in names)
    assert sizes < 5_000_000

    # every docs/component page that PACKAGE.md names is in the archive
    import re

    package_md = (ROOT / "PACKAGE.md").read_text(encoding="utf-8")
    named = set(re.findall(r"`(docs/component/[A-Za-z0-9_.-]+\.(?:md|yaml))`", package_md))
    assert named, "PACKAGE.md no longer names its reference documents"
    assert sorted(name for name in named if name not in names) == []

    # a link from one delivered document to another file must not lead out of the archive, except
    # where the page says the target is in the source repository only
    repository_only = ("../security.md", "../poc/README.md", "../findings.md", "../results/")
    broken = []
    for name in sorted(n for n in names if n.endswith(".md")):
        text = re.sub(r"```.*?```", "", (ROOT / name).read_text(encoding="utf-8"), flags=re.S)
        for target in re.findall(r"\]\(([^)\s]+)\)", text):
            if target.startswith(("http://", "https://", "mailto:", "#")) or target in repository_only:
                continue
            resolved = (Path(name).parent / target.split("#")[0]).as_posix()
            parts: list[str] = []
            for part in resolved.split("/"):
                if part == "..":
                    parts.pop()
                elif part not in (".", ""):
                    parts.append(part)
            if "/".join(parts) not in names:
                broken.append((name, target))
    assert broken == []
