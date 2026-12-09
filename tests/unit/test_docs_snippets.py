"""The documents must tell the truth: every example marked as runnable is run, and its output compared.

A reader's first minutes with the component are spent copying an example from PACKAGE.md (the wheel
readme) or docs/component/quickstart.md. An example that no longer works is worse than none, so the
ones that need only the rules detector are executed here and must print exactly what the document
says they print.

How an example is marked, in the Markdown source (HTML comments are not shown when it is rendered):

    <!-- runnable: rules -->
    ```python
    ...
    ```

    <!-- output -->
    ```text
    ...
    ```

The second half of the file checks wording that must not creep back in: an install command that
would fetch an unrelated project from a public index, and the word "firewall" used for a product
that is a component.
"""

from __future__ import annotations

import contextlib
import io
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]

SNIPPET_DOCS = ("PACKAGE.md", "docs/component/quickstart.md")

# The documents this work package owns. Component documents written by other packages (http-api.md,
# cli.md, model-packs.md, container.md, chat-profile.md) are theirs to check.
OWNED_DOCS = (
    "README.md",
    "PACKAGE.md",
    "docs/poc/README.md",
    "docs/component/index.md",
    "docs/component/quickstart.md",
    "docs/component/python-api.md",
    "docs/component/configuration.md",
    "docs/component/entities.md",
    "docs/component/holds-and-errors.md",
    "docs/component/security.md",
    "docs/component/troubleshooting.md",
    "docs/component/faq.md",
    "docs/component/limits.md",
    "docs/component/glossary.md",
    "docs/component/versioning.md",
    "docs/product/one_pager.md",
    "docs/product/delivery.md",
    "docs/product/comparison.md",
    "docs/product/open_decisions.md",
    "docs/product/security_review_answers.md",
    "docs/product/evaluation_kit.md",
    "docs/security.md",
    "docs/deployment.md",
    "docs/findings_summary.md",
)

_SNIPPET = re.compile(
    r"<!-- runnable: rules -->\s*\n```python\n(?P<code>.*?)\n```\s*\n\s*<!-- output -->\s*\n```text\n(?P<output>.*?)\n```",
    re.DOTALL,
)
_MARKER = "<!-- runnable: rules -->"


def _snippets(doc: str) -> list[tuple[str, str]]:
    return [(m.group("code"), m.group("output")) for m in _SNIPPET.finditer((ROOT / doc).read_text(encoding="utf-8"))]


def _cases() -> list[object]:
    cases: list[object] = []
    for doc in SNIPPET_DOCS:
        for n, (code, output) in enumerate(_snippets(doc), start=1):
            cases.append(pytest.param(code, output, id=f"{doc}#{n}"))
    return cases


@pytest.mark.parametrize("doc", SNIPPET_DOCS)
def test_every_marked_snippet_has_an_expected_output(doc: str) -> None:
    """A marker without its output block would be skipped silently by the pattern above."""
    text = (ROOT / doc).read_text(encoding="utf-8")
    assert text.count(_MARKER) == len(_snippets(doc))
    assert text.count(_MARKER) >= 2, f"{doc} should show at least two runnable rules-detector examples"


@pytest.mark.parametrize(("code", "expected"), _cases())
def test_rules_snippet_prints_what_the_document_says(code: str, expected: str) -> None:
    printed = io.StringIO()
    with contextlib.redirect_stdout(printed):
        exec(compile(code, "<documentation example>", "exec"), {"__name__": "__docs__"})
    assert printed.getvalue().strip().splitlines() == expected.strip().splitlines()


def test_first_package_example_uses_the_rules_detector() -> None:
    """The first thing a reader runs must work on a plain install, so it cannot need a model pack."""
    code, _ = _snippets("PACKAGE.md")[0]
    assert 'Gateway("rules")' in code


def test_three_step_example_checks_before_sending() -> None:
    """The manual path only fails closed when the reader is shown the check and both ways it can stop."""
    examples = [code for code, _ in _snippets("PACKAGE.md") if "gw.restore(" in code]
    assert examples, "PACKAGE.md should show redact, check, restore around the reader's own LLM call"
    code = examples[0]
    assert "gw.guard(masked)" in code
    assert "except Held" in code
    assert code.index("gw.guard(masked)") < code.index("my_llm(masked.text)")


# ---------------------------------------------------------------- wording that must not come back
_BARE_INSTALL = re.compile(r"pip install\s+[\"']?privacy-gateway(?![\w-])")
_INSTALL_FROM_ELSEWHERE = ("--extra-index-url", "--index-url", "--find-links", ".whl")
_NOT_A_FIREWALL = re.compile(r"not\s+a\s+firewall", re.IGNORECASE)


@pytest.mark.parametrize("doc", OWNED_DOCS)
def test_no_bare_install_from_a_public_index(doc: str) -> None:
    """`pip install privacy-gateway` would install an unrelated project of that name from the public index."""
    path = ROOT / doc
    if not path.exists():  # a document that has not been written yet has nothing to check
        pytest.skip(f"{doc} does not exist")
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if _BARE_INSTALL.search(line):
            assert any(word in line for word in _INSTALL_FROM_ELSEWHERE), (
                f"{doc}:{number} installs by name without a wheel file or an index: "
                "the public package of that name is a different project"
            )


@pytest.mark.parametrize("doc", OWNED_DOCS)
def test_firewall_is_only_used_to_say_what_it_is_not(doc: str) -> None:
    """The product is a component inside the customer's pipeline. Calling it a firewall misdescribes it."""
    path = ROOT / doc
    if not path.exists():
        pytest.skip(f"{doc} does not exist")
    text = path.read_text(encoding="utf-8")
    remaining = _NOT_A_FIREWALL.sub("", text)
    assert "firewall" not in remaining.lower(), f'{doc} uses "firewall" outside the phrase "not a firewall"'


def test_snippet_documents_install_from_a_wheel_file() -> None:
    for doc in SNIPPET_DOCS:
        text = (ROOT / doc).read_text(encoding="utf-8")
        assert re.search(r"pip install \"?privacy_gateway-[\w.]+-py3-none-any\.whl", text), doc
