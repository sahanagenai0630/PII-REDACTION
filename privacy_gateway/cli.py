"""Command line: try the component, manage model packs, check an installation, run the service.

    privacy-gateway demo                                   built-in made-up samples through mask, reply, restore
    privacy-gateway redact "text" | --file PATH | < file   masked text on standard output
    privacy-gateway guard "text"                           exit 4 if an ID is still visible
    privacy-gateway restore --request-id ID "text"         real values back (needs a file vault)
    privacy-gateway pack install|list|use|verify|remove    model packs
    privacy-gateway doctor [--verify] [--self-test]        what is installed and what would load
    privacy-gateway init --env-file PATH                   new gateway key and vault key in a 0600 file
    privacy-gateway serve [--env-file PATH] [--check]      the HTTP service

Exit codes: 0 ok, 1 not ready, 2 usage or configuration error, 3 held, 4 blocked.

Every expected failure is one line starting "error:" on standard error, never a traceback. Nothing
here prints a key, the value of an environment variable or a detected value; the one exception is
`restore`, whose whole purpose is to print the real values, and `demo`, whose values are made up.
Full reference with examples: docs/component/cli.md.
"""

from __future__ import annotations

import argparse
import importlib.util
import inspect
import json
import os
import platform
import re
import secrets
import sys
from collections import Counter
from pathlib import Path
from typing import Any, NoReturn

from privacy_gateway import __version__, packs
from privacy_gateway.engine import model
from privacy_gateway.engine.pack_format import PIN_ENV, ModelPackError, manifest_digest, read_manifest
from privacy_gateway.engine.vault import VaultConfigError

EXIT_OK, EXIT_NOT_READY, EXIT_ERROR, EXIT_HELD, EXIT_BLOCKED = 0, 1, 2, 3, 4
LANGS = ("en", "hi", "hi-Latn", "de", "fr", "es")
HOLDS_DOC = "docs/component/holds-and-errors.md"

_EXIT_CODES = """\
exit codes:
  0  ok
  1  not ready (doctor: the hybrid detector cannot load, or the self-test failed)
  2  usage or configuration error (one line starting "error:")
  3  held: the text was masked, but a person should look before it is sent
  4  blocked: an ID is still visible in the text
"""

# Why a text is held, in one line each. The keys are the hold reasons the engine reports.
_HOLD_WHY = {
    "uncertain_band": "the name model was unsure about at least one detail",
    "leftover_scan": "something that still looks private is visible after masking",
    "hinglish_low_confidence": "a Hinglish text in which no name was found with confidence",
    "unvalidated_shape_no_cue": "a number shaped like an ID failed its checksum and has no cue word nearby",
}

# Settings of the service, by name only (the meaning of each: docs/component/configuration.md).
_SERVE_VARIABLES = """\
environment variables read by the service (names only; see docs/component/configuration.md):
  callers    PG_API_KEYS  PG_API_KEYS_FILE  PG_NO_AUTH
  upstream   PG_UPSTREAM_URL  PG_UPSTREAM_API_KEY  PG_UPSTREAM_API_KEY_FILE  PG_UPSTREAM_MODEL
             PG_UPSTREAM_TIMEOUT  PG_FORWARD_FIELDS
  masking    PG_DETECTOR  PG_SYSTEM_MESSAGES  PG_HOLD_PROFILE  PG_DEFAULT_LANG  PG_ALLOW_VALUES
             PG_ALLOW_HELD  PG_KEEP_MAPS  PG_REMASK_KNOWN
  checker    PG_CHECKER  PG_CHECKER_URL  PG_CHECKER_MODEL  PG_CHECKER_ALLOW_REMOTE
  limits     PG_MAX_BODY_BYTES  PG_MAX_TEXT_CHARS  PG_MAX_CONCURRENCY
  model      PG_HOME  PG_MODEL_PACK  PG_MODEL_PACK_SHA256  PG_MODEL_BACKEND
  vault      PG_VAULT_PATH  PG_VAULT_KEY  PG_VAULT_KEY_FILE  PG_VAULT_TTL_SECONDS  PG_VAULT_MAX_ENTRIES
             (older names still read: VAULT_PATH  VAULT_KEY  VAULT_TTL_SECONDS  VAULT_MAX_ENTRIES)

--env-file reads KEY=VALUE lines into the environment before the service starts. Nothing is expanded
($VAR stays as written), and a variable that is already set keeps its value.
"""

# Other variables the component reads. `doctor` lists which are set, by name, never by value.
_RELATED_VARIABLES = (
    "VAULT_PATH",
    "VAULT_KEY",
    "VAULT_TTL_SECONDS",
    "VAULT_MAX_ENTRIES",
    "PII_MODEL_PACK",
    "PII_MODEL_BACKEND",
    "PRIVACY_GATEWAY_HOME",
    "OLLAMA_URL",
    "OLLAMA_MODEL",
)

# Read once, when the package is imported, which is before an env file can be read. Setting one of
# these in an env file would be ignored without a word, so `serve --env-file` refuses it instead.
_READ_AT_IMPORT = frozenset(
    {
        "PG_MODEL_BACKEND",
        "PII_MODEL_BACKEND",
        "PII_MODEL_ID",
        "PII_MODEL_THRESHOLD",
        "HOLD_LOW",
        "HOLD_HIGH",
        "HINGLISH_NAME_MIN",
        "ESCALATE_LOW",
        "ESCALATE_HIGH",
        "ESCALATE_TIMEOUT",
    }
)

# Made-up people and numbers (valid checksums, reserved example domains). (label, name sentence, text)
_DEMO = (
    (
        "India",
        "This is Priya Nair. ",
        "Please update my KYC. My PAN is ABCPN1234F and my mobile is +91 98765 43210. Write to priya.nair@example.com.",
    ),
    (
        "EU",
        "Mein Name ist Anna Schmidt. ",
        "Bitte die Lastschrift ändern. IBAN DE89 3704 0044 0532 0130 00, E-Mail anna.schmidt@example.de, "
        "Telefon +49 30 901820.",
    ),
    (
        "US",
        "My name is Sam Carter. ",
        "Please reissue my card. SSN 536-90-4399, phone (415) 555-0132, email sam.carter@example.com.",
    ),
)
_SELF_TEST_RULES = ("My PAN is ABCPN1234F.", ("ABCPN1234F",))
_SELF_TEST_HYBRID = ("Please call Eleanor Whitfield about PAN ABCPN1234F.", ("ABCPN1234F", "Whitfield"))


class _Usage(Exception):
    """A command-line mistake that has already been reported."""


class _Parser(argparse.ArgumentParser):
    """argparse that reports a mistake as one "error:" line and lets main() return 2."""

    def error(self, message: str) -> NoReturn:
        print(f"error: {message} (try `{self.prog} --help`)", file=sys.stderr)
        raise _Usage


def _one_line(value: object) -> str:
    return " ".join(str(value).split())


def _memory_vault() -> Any:
    """A throwaway in-memory vault, for commands that must not touch the configured vault file."""
    from privacy_gateway.engine.vault import Vault

    return Vault(key=os.urandom(32))


# ---------------------------------------------------------------- input
def _read_input(args: argparse.Namespace) -> str:
    """The text to work on: the argument, --file, or standard input (exactly one)."""
    text: str | None = getattr(args, "text", None)
    file: str | None = getattr(args, "file", None)
    if text is not None and file is not None:
        raise ValueError("give the text as an argument or with --file, not both")
    if text is not None:
        return text
    if file is not None:
        return Path(file).read_bytes().decode("utf-8")
    stream = sys.stdin
    isatty = getattr(stream, "isatty", None)
    if callable(isatty) and isatty():
        print("reading standard input; finish with Ctrl-D (Ctrl-Z then Enter on Windows)", file=sys.stderr)
    buffer = getattr(stream, "buffer", None)
    # bytes decoded here, so the result does not depend on the terminal's locale
    return buffer.read().decode("utf-8") if buffer is not None else stream.read()


def _load_env_file(path: str) -> list[str]:
    """Read KEY=VALUE lines into the environment; returns the names it set. Existing variables win.

    Blank lines and lines starting with # are skipped, a leading "export " is allowed and one pair of
    matching quotes around the value is removed. Nothing is expanded. A bad line is reported by its
    number only, because the line may hold a key.
    """
    added: list[str] = []
    lines = Path(path).read_bytes().decode("utf-8").splitlines()
    for number, raw in enumerate(lines, 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        key, sep, value = line.removeprefix("export ").partition("=")
        key, value = key.strip(), value.strip()
        if not sep or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key):
            raise ValueError(f"{path}: line {number} is not KEY=VALUE")
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        if key not in os.environ:
            os.environ[key] = value
            added.append(key)
    return added


# ---------------------------------------------------------------- pack
def _pack(args: argparse.Namespace) -> int:
    if args.action == "install":
        target = packs.install(args.source, make_active=not args.no_activate, expect_sha256=args.sha256)
        print(f"installed{'' if args.no_activate else ' and in use'}: {target.name}\n{target}")
        print(f"manifest sha256: {manifest_digest(target)}")
    elif args.action == "use":
        packs.activate(args.name)
        print(f"in use: {args.name}")
    elif args.action == "verify":
        name = packs.verify(args.name)
        folder = packs.packs_dir() / args.name if args.name else packs.find_pack()
        print(f"ok: {name} (every file matches its manifest)")
        if folder is not None:
            print(f"manifest sha256: {manifest_digest(folder)}")
    elif args.action == "remove":
        packs.remove(args.name, force=args.force)
        print(f"removed: {args.name}")
    else:
        current = packs.active()
        found = packs.installed()
        if args.json:
            rows = [
                {
                    "name": name,
                    "active": name == current,
                    "version": manifest["version"],
                    "precision": manifest.get("precision", "fp32"),
                    "bytes": sum(int(f.get("bytes") or 0) for f in manifest["files"].values()),
                    "source": (manifest.get("source") or {}).get("model"),
                    "manifest_sha256": manifest_digest(packs.packs_dir() / name),
                }
                for name, manifest in found.items()
            ]
            print(json.dumps(rows, indent=2))
            return EXIT_OK
        for name, manifest in found.items():
            size = sum(int(f.get("bytes") or 0) for f in manifest["files"].values()) / 1e6
            source = (manifest.get("source") or {}).get("model", "?")
            print(f"{'*' if name == current else ' '} {name}  {size:.0f} MB  from {source}")
        if not found:
            print(f"no model packs in {packs.packs_dir()}")
    return EXIT_OK


# ---------------------------------------------------------------- redact / guard / restore
def _hold_line(reasons: list[str], leftovers: list[str]) -> str:
    why = "; ".join(f"{r}: {_HOLD_WHY.get(r, 'see the documentation')}" for r in reasons)
    seen = f" (still visible: {', '.join(leftovers)})" if leftovers else ""
    return f"held for review: {why}{seen}. A person should look before this text is sent. See {HOLDS_DOC}"


def _span_rows(result: Any) -> list[dict[str, Any]]:
    """Each masked detail as type, placeholder and offsets into the original text. Never the value."""
    return [
        {"type": str(getattr(s.type, "value", s.type)), "placeholder": p, "start": s.start, "end": s.end}
        for s, p in zip(result.spans, result.placeholders, strict=False)
    ]


def _redact(args: argparse.Namespace) -> int:
    from privacy_gateway import Gateway

    text = _read_input(args)
    gw = Gateway("rules" if args.rules else "hybrid")
    result = gw.redact(text, lang=args.lang)
    rows = _span_rows(result)
    if args.json:
        out = {
            "text": result.text,
            "request_id": result.request_id,
            "held": result.held,
            "hold_reasons": list(result.hold_reasons),
            "leftovers": list(result.leftovers),
            "lang": result.lang,
            "counts": dict(sorted(Counter(r["type"] for r in rows).items())),
            "spans": rows,
        }
        print(json.dumps(out, indent=2))
    else:
        sys.stdout.write(result.text)
    sys.stdout.flush()  # the masked text is complete on standard output before any notice is written
    if args.show_spans and not args.json:
        if not result.text.endswith("\n"):
            print(file=sys.stderr)
        for r in rows:
            print(f"{r['type']:16s} {r['placeholder']:18s} {r['start']:>6}-{r['end']}", file=sys.stderr)
        if not rows:
            print("nothing was masked", file=sys.stderr)
    if getattr(gw.vault, "persistent", False) and not args.json:
        print(f"\nrequest id: {result.request_id}", file=sys.stderr)
    if result.held:
        lead = "" if args.json or args.show_spans else "\n"
        print(lead + _hold_line(list(result.hold_reasons), list(result.leftovers)), file=sys.stderr)
        return EXIT_HELD
    return EXIT_OK


def _guard(args: argparse.Namespace) -> int:
    from privacy_gateway import EgressBlocked, Gateway

    text = _read_input(args)
    try:
        Gateway("rules", vault=_memory_vault()).guard(text)
    except EgressBlocked as e:
        types = ", ".join(str(t) for t in getattr(e, "types", []) or []) or "unknown type"
        print(f"blocked: an ID is still visible ({types}). Mask the text with `redact` first.", file=sys.stderr)
        return EXIT_BLOCKED
    print("ok: the rules see no ID in this text")
    return EXIT_OK


def _restore(args: argparse.Namespace) -> int:
    from privacy_gateway import Gateway, UnknownRequest

    text = _read_input(args)
    gw = Gateway("rules")
    if not getattr(gw.vault, "persistent", False):
        raise ValueError(
            "restore needs a file vault: set PG_VAULT_PATH and PG_VAULT_KEY to the values used when the text was "
            "masked (an in-memory vault ends with the process that masked it)"
        )
    try:
        back = gw.restore(args.request_id, text)
    except UnknownRequest:
        raise ValueError("no placeholder map for this request id: never stored here, forgotten or expired") from None
    sys.stdout.write(back.text)
    sys.stdout.flush()
    for label, attr in (("not in this request's map, left as written", "invented"), ("no number", "ambiguous")):
        found = list(getattr(back, attr, []) or [])
        if found:
            print(f"\nleft unchanged ({label}): {', '.join(found)}", file=sys.stderr)
    return EXIT_OK


# ---------------------------------------------------------------- demo
def _demo(args: argparse.Namespace) -> int:
    from privacy_gateway import Gateway

    rules = bool(args.rules)
    note = "asked for with --rules"
    if not rules:
        ready, _, why = _hybrid_state(verify=False)
        if not ready:
            rules, note = True, f"the hybrid detector is not ready: {why}"
    gw = Gateway("rules" if rules else "hybrid", vault=_memory_vault())
    print(f"Privacy Gateway {__version__} demo. Every value below is made up.")
    if rules:
        print(f"Detector: rules only ({note}).")
        print("The rules find IDs, phone numbers and emails. Names and addresses need a model pack,")
        print("so these samples carry none.")
    else:
        print("Detector: hybrid (rules for IDs, the name model for names, addresses and dates of birth).")
    for label, name_sentence, body in _DEMO:
        original = body if rules else name_sentence + body
        r = gw.redact(original)
        placeholders = list(dict.fromkeys(r.placeholders))
        print(f"\n--- {label}")
        print(f"original   {original}")
        print(f"masked     {r.text}")
        if r.held:
            print(f"held       yes ({', '.join(r.hold_reasons)}): a person would look before this is sent")
        gw.guard(r.text)
        reply = "Noted. On file: " + ", ".join(placeholders) + "." if placeholders else "Noted."
        print(f"LLM reply  {reply}   (a stand-in: this demo calls no LLM)")
        print(f"restored   {gw.restore(r.request_id, reply).text}")
        gw.forget(r.request_id)
    print('\nNext: privacy-gateway redact --rules "your text"   or   privacy-gateway doctor')
    return EXIT_OK


# ---------------------------------------------------------------- init
def _init(args: argparse.Namespace) -> int:
    path = Path(args.env_file)
    lines = [
        "# Privacy Gateway service settings. This file holds keys: keep it private.",
        "# The key callers send as: Authorization: Bearer <key>",
        f"PG_API_KEYS={secrets.token_urlsafe(32)}",
        "# The key that encrypts placeholder maps (64 hex characters). Losing it loses the stored maps.",
        f"PG_VAULT_KEY={secrets.token_hex(32)}",
        "# Uncomment to keep placeholder maps in an encrypted file instead of memory:",
        "# PG_VAULT_PATH=/var/lib/privacy-gateway/vault.db",
        "# The answering LLM (needed for /v1/chat/completions only):",
        "# PG_UPSTREAM_URL=https://llm.example/v1",
        "# PG_UPSTREAM_API_KEY=",
        "",
    ]
    try:
        # O_EXCL: never write over an existing file, which may hold the only copy of a vault key
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        raise ValueError(f"{path} already exists: not overwritten (it may hold the only copy of a vault key)") from None
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    if os.name == "posix":
        os.chmod(path, 0o600)  # whatever the umask was
    print(f"wrote {path} (readable by you only) with new values for: PG_API_KEYS, PG_VAULT_KEY")
    print("The values are not shown here. Open the file to copy the key your callers need.")
    print(f"Next: privacy-gateway serve --env-file {path} --check")
    return EXIT_OK


# ---------------------------------------------------------------- doctor
def _wheel_install(extras: str) -> str:
    """The install command for an extra. It names the wheel file: the package is not on a public index."""
    return f'pip install "privacy_gateway-{__version__}-py3-none-any.whl[{extras}]"'


def _installed(module: str) -> bool:
    try:
        return importlib.util.find_spec(module) is not None
    except (ImportError, ValueError):
        return False


def _pack_report(verify: bool) -> dict[str, Any] | None:
    """The pack that would load: where it is, what it says it is and whether it holds together."""
    folder = packs.find_pack()
    override = getattr(model, "_pack_override", None)
    if override:
        folder = Path(override)
    if folder is None:
        return None
    from_env = bool(override) or any(os.environ.get(v, "").strip() for v in ("PG_MODEL_PACK", "PII_MODEL_PACK"))
    report: dict[str, Any] = {
        "path": str(folder),
        "chosen_by": "environment or code" if from_env else "installed, in use",
        "id": None,
        "version": None,
        "precision": None,
        "manifest_sha256": None,
        "pinned": bool(os.environ.get(PIN_ENV, "").strip()),
        "structure": "ok",
        "hashes": "not checked (run doctor --verify)",
    }
    try:
        manifest = read_manifest(folder, verify=False)
        report["version"] = manifest.get("version")
        report["precision"] = manifest.get("precision", "fp32")
        report["manifest_sha256"] = manifest_digest(folder)
        if isinstance(manifest.get("name"), str) and isinstance(manifest.get("version"), str):
            report["id"] = packs.pack_id(manifest)
    except ModelPackError as e:
        report["structure"] = f"error: {_one_line(e)}"
        report["hashes"] = "not checked"
        return report
    if verify:
        try:
            read_manifest(folder, verify=True)
            report["hashes"] = "verified"
        except ModelPackError as e:
            report["hashes"] = f"error: {_one_line(e)}"
    return report


def _hybrid_state(verify: bool) -> tuple[bool, dict[str, Any] | None, str]:
    """(ready, pack report, one line of detail) for the hybrid detector, without loading the model."""
    pack = _pack_report(verify)
    try:
        backend, _ = model.resolve_backend()
    except (model.ModelUnavailable, ValueError) as e:
        return False, pack, _one_line(e)
    if backend != "onnx":
        return True, pack, "PyTorch backend (gliner), no model pack"
    missing = [lib for lib in ("onnxruntime", "tokenizers", "numpy") if not _installed(lib)]
    if missing:
        return (
            False,
            pack,
            f"not installed: {', '.join(missing)}. Install the wheel with its [ner] extra: {_wheel_install('ner')}",
        )
    if pack is None:
        return False, pack, "no model pack"
    for check in ("structure", "hashes"):
        if str(pack[check]).startswith("error"):
            return False, pack, str(pack[check]).removeprefix("error: ")
    return True, pack, f"model pack {pack['id'] or pack['path']}"


def _vault_report() -> dict[str, str]:
    """Where placeholder maps would be kept, from the environment alone: the vault is not opened."""
    path_set = any(os.environ.get(v, "").strip() for v in ("PG_VAULT_PATH", "VAULT_PATH"))
    key = next((os.environ[v].strip() for v in ("PG_VAULT_KEY", "VAULT_KEY") if os.environ.get(v, "").strip()), "")
    key_file = bool(os.environ.get("PG_VAULT_KEY_FILE", "").strip())
    report = {"mode": "file" if path_set else "memory", "key": "set" if key or key_file else "not set"}
    if path_set and not (key or key_file):
        report["problem"] = "a vault file is set without a vault key: the gateway will refuse to start"
    elif key and not re.fullmatch(r"[0-9a-fA-F]{64}", key):
        report["problem"] = "the vault key is not 64 hex characters: the gateway will refuse to start"
    return report


def _checker_report() -> dict[str, str]:
    """The optional local checker LLM. Its status is asked only when it is switched on."""
    enabled = os.environ.get("PG_CHECKER", "").strip().lower() in ("1", "true", "yes")
    if not enabled:
        return {"enabled": "no", "status": "not asked (PG_CHECKER is not set)"}
    try:
        from privacy_gateway.engine import escalate

        import warnings

        with warnings.catch_warnings():
            # a refused endpoint is reported as the status below; the Python warning would only repeat it
            warnings.simplefilter("ignore", RuntimeWarning)
            return {"enabled": "yes", "status": _one_line(escalate.checker_status())[:80]}
    except Exception as e:  # doctor reports; it never fails because the checker is down
        return {"enabled": "yes", "status": f"could not be read ({type(e).__name__})"}


def _self_test(hybrid_ready: bool) -> dict[str, str]:
    """Mask one made-up sentence per detector and check the private parts are gone."""
    from privacy_gateway import Gateway

    out: dict[str, str] = {}
    cases: list[tuple[str, tuple[str, tuple[str, ...]]]] = [("rules", _SELF_TEST_RULES)]
    if hybrid_ready:
        cases.append(("hybrid", _SELF_TEST_HYBRID))
    for detector, (sentence, private) in cases:
        try:
            masked = Gateway(detector, vault=_memory_vault()).redact(sentence, lang="en").text
            out[detector] = "pass" if not any(p in masked for p in private) else "FAIL: a made-up detail was not masked"
        except Exception as e:  # report the kind of failure, never text
            out[detector] = f"FAIL: {type(e).__name__}"
    if not hybrid_ready:
        out["hybrid"] = "skipped (not ready)"
    return out


def _next_step(ready: bool, pack: dict[str, Any] | None, detail: str, server_extra: bool) -> str:
    if not ready:
        # decided by what is installed, not by the wording of the model loader's message
        if not all(_installed(lib) for lib in ("onnxruntime", "tokenizers", "numpy")):
            return _wheel_install("ner")
        if pack is None:
            return "privacy-gateway pack install <pack folder or archive>   (rules only works now: privacy-gateway demo --rules)"
        return "fix the model pack (see the detail above), then run: privacy-gateway doctor --verify"
    if server_extra:
        return "privacy-gateway demo   then, for the service: privacy-gateway init --env-file gateway.env"
    return "privacy-gateway demo"


def _doctor(args: argparse.Namespace) -> int:
    ready, pack, detail = _hybrid_state(verify=args.verify)
    libraries = {lib: _installed(lib) for lib in ("onnxruntime", "tokenizers", "numpy", "gliner", "torch")}
    server_extra = _installed("fastapi") and _installed("uvicorn")
    variables = sorted(k for k in os.environ if k.startswith("PG_") or k in _RELATED_VARIABLES)
    report: dict[str, Any] = {
        "version": __version__,
        "python": platform.python_version(),
        "platform": f"{platform.system()} {platform.machine()}",
        "libraries": libraries,
        "server_extra": server_extra,
        "packs_folder": str(packs.packs_dir()),
        "pack": pack,
        "detectors": {"rules": "ready", "hybrid": "ready" if ready else "not ready", "hybrid_detail": detail},
        "vault": _vault_report(),
        "checker": _checker_report(),
        "variables_set": variables,
    }
    failed = False
    if args.self_test:
        report["self_test"] = _self_test(ready)
        failed = any(v.startswith("FAIL") for v in report["self_test"].values())
    report["next_step"] = _next_step(ready, pack, detail, server_extra)
    code = EXIT_OK if ready and not failed else EXIT_NOT_READY
    if args.json:
        print(json.dumps(report, indent=2))
        return code

    print(f"privacy-gateway {__version__}")
    print(f"python {report['python']} on {report['platform']}")
    print("libraries:")
    for lib, present in libraries.items():
        print(f"  {lib:12s} {'installed' if present else 'not installed'}")
    print(f"  {'[server]':12s} {'installed' if server_extra else 'not installed (fastapi, uvicorn)'}")
    print(f"pack folder: {report['packs_folder']}")
    if pack is None:
        print("model pack: none")
    else:
        print(f"model pack: {pack['id'] or '(no id)'}  ({pack['chosen_by']})")
        print(f"  path        {pack['path']}")
        print(f"  version     {pack['version'] or '?'}   precision {pack['precision'] or '?'}")
        print(f"  manifest    sha256 {pack['manifest_sha256'] or '?'}{'  (pinned)' if pack['pinned'] else ''}")
        print(f"  structure   {pack['structure']}")
        print(f"  hashes      {pack['hashes']}")
    print("rules detector: ready")
    print(f"hybrid detector: {'ready' if ready else 'NOT ready'} ({detail})")
    vault = report["vault"]
    print(
        f"vault: {vault['mode']}, key {vault['key']}" + (f". PROBLEM: {vault['problem']}" if "problem" in vault else "")
    )
    print(f"checker: {report['checker']['status']}")
    print(f"variables set: {', '.join(variables) if variables else 'none'}")
    if args.self_test:
        for detector, outcome in report["self_test"].items():
            print(f"self-test {detector}: {outcome}")
    print(f"next: {report['next_step']}")
    return code


# ---------------------------------------------------------------- serve
def _check_service(server: Any) -> str:
    """Read the settings and build the app and its Gateway as the service would: no model, no port."""
    cfg = server.Settings.from_env()
    server.create_app(cfg)  # checks the settings and builds the Gateway, without loading the model
    detector = str(getattr(cfg, "detector", "hybrid"))
    if detector == "hybrid":
        backend, pack = model.resolve_backend()
        if backend == "onnx" and pack:
            read_manifest(pack, verify=False)  # the shape now; the hashes are checked when the model loads
    return detector


def _serve(args: argparse.Namespace) -> int:
    if not (_installed("fastapi") and _installed("uvicorn")):
        print(f"error: the service needs the wheel's [server] extra: {_wheel_install('ner,server')}", file=sys.stderr)
        return EXIT_ERROR
    if bool(args.ssl_certfile) != bool(args.ssl_keyfile):
        raise ValueError("--ssl-certfile and --ssl-keyfile go together")
    if args.env_file:
        added = _load_env_file(args.env_file)  # before the service is imported: it reads the environment
        late = sorted(_READ_AT_IMPORT.intersection(added))
        if late:
            raise ValueError(
                f"{', '.join(late)} cannot be set in an env file: it is read when the program starts. "
                "Set it in the environment instead"
            )
    from privacy_gateway import server

    if args.check:
        detector = _check_service(server)
        print(f"ok: the settings are valid (detector: {detector}). Nothing was started.")
        return EXIT_OK
    tls: dict[str, str] = {}
    if args.ssl_certfile:
        tls = {"ssl_certfile": args.ssl_certfile, "ssl_keyfile": args.ssl_keyfile}
        accepted = inspect.signature(server.serve).parameters
        if not all(name in accepted for name in tls):
            raise ValueError("this version of the service does not take TLS options: end TLS in front of it")
    server.serve(args.host, args.port, **tls)
    return EXIT_OK


# ---------------------------------------------------------------- entry
def _text_arguments(p: argparse.ArgumentParser) -> None:
    p.add_argument("text", nargs="?", metavar="TEXT", help="the text; left out: read --file or standard input")
    p.add_argument("--file", metavar="PATH", help="read the text from this UTF-8 file")


def _parser() -> argparse.ArgumentParser:
    raw = argparse.RawDescriptionHelpFormatter
    ap = _Parser(
        prog="privacy-gateway",
        description="Hide private details in text before it reaches an LLM, and put them back after.",
        epilog=_EXIT_CODES + "\nfirst run: privacy-gateway demo        reference: docs/component/cli.md",
        formatter_class=raw,
    )
    ap.add_argument("--version", action="version", version=f"privacy-gateway {__version__}")
    sub = ap.add_subparsers(dest="command", required=True, metavar="COMMAND")

    p = sub.add_parser("pack", help="install, list, switch, verify or remove model packs")
    actions = p.add_subparsers(dest="action", required=True, metavar="ACTION")
    a = actions.add_parser(
        "install",
        help="verify and install a model pack from a folder, .tar.gz or .zip",
        description="Verify a model pack against its manifest and install it. Nothing is downloaded.",
    )
    a.add_argument("source", metavar="SOURCE", help="pack folder or archive on this machine")
    a.add_argument("--sha256", metavar="HEX", help="the manifest digest you were given: any other pack is refused")
    a.add_argument("--no-activate", action="store_true", help="install without switching to this pack")
    a = actions.add_parser("list", help="installed packs; * marks the one in use")
    a.add_argument("--json", action="store_true", help="machine-readable output")
    a = actions.add_parser("use", help="switch to another installed pack")
    a.add_argument("name", metavar="NAME")
    a = actions.add_parser("verify", help="re-hash every file of a pack against its manifest")
    a.add_argument("name", nargs="?", metavar="NAME", help="left out: the pack that would load")
    a = actions.add_parser("remove", help="delete an installed pack")
    a.add_argument("name", metavar="NAME")
    a.add_argument("--force", action="store_true", help="remove the pack even if it is the one in use")
    p.set_defaults(run=_pack)

    r = sub.add_parser(
        "redact",
        help="mask a text",
        description="Mask a text. The masked text goes to standard output; notices go to standard error.",
        epilog="exit code 3: the text was masked but is held for review (see " + HOLDS_DOC + ")",
    )
    _text_arguments(r)
    r.add_argument(
        "--rules",
        action="store_true",
        help="rules only: no model; names and addresses are found only next to a cue phrase",
    )
    r.add_argument("--lang", choices=LANGS, default=None, help="language of the text; guessed when left out")
    r.add_argument("--json", action="store_true", help="print text, request id, hold state and spans as JSON")
    r.add_argument("--show-spans", action="store_true", help="list type, placeholder and offsets on standard error")
    r.set_defaults(run=_redact)

    g = sub.add_parser(
        "guard",
        help="check that no ID is visible in a text about to be sent",
        epilog="exit code 4: an ID is still visible; the ID types are named, never the values",
    )
    _text_arguments(g)
    g.set_defaults(run=_guard)

    t = sub.add_parser(
        "restore",
        help="put the real values back into a text (needs a file vault)",
        description="Put the real values back. Needs PG_VAULT_PATH and PG_VAULT_KEY as they were when the text was masked.",
    )
    _text_arguments(t)
    t.add_argument("--request-id", required=True, metavar="ID", help="the request id `redact` reported")
    t.set_defaults(run=_restore)

    d = sub.add_parser("demo", help="run built-in made-up samples through mask, reply and restore")
    d.add_argument("--rules", action="store_true", help="rules only, even when a model pack is installed")
    d.set_defaults(run=_demo)

    i = sub.add_parser("init", help="write a new gateway key and vault key to a new private file")
    i.add_argument("--env-file", required=True, metavar="PATH", help="file to create (never overwritten)")
    i.set_defaults(run=_init)

    c = sub.add_parser("doctor", help="show what is installed and what would load", epilog="exit code 1: not ready")
    c.add_argument("--json", action="store_true", help="machine-readable output")
    c.add_argument("--verify", action="store_true", help="also re-hash the model pack (reads the whole pack)")
    c.add_argument("--self-test", action="store_true", help="mask one made-up sentence with each ready detector")
    c.set_defaults(run=_doctor)

    v = sub.add_parser("serve", help="run the HTTP service", epilog=_SERVE_VARIABLES, formatter_class=raw)
    v.add_argument("--host", default="127.0.0.1")
    v.add_argument("--port", type=int, default=8000)
    v.add_argument("--ssl-certfile", metavar="PATH", help="serve HTTPS with this certificate")
    v.add_argument("--ssl-keyfile", metavar="PATH", help="the certificate's private key")
    v.add_argument("--env-file", metavar="PATH", help="read KEY=VALUE settings from this file first")
    v.add_argument("--check", action="store_true", help="validate the settings and exit: no model, no port")
    v.set_defaults(run=_serve)
    return ap


def _expected_errors() -> tuple[type[BaseException], ...]:
    """Failures that are the user's to fix and are reported in one line.

    The service's ConfigError is looked up only if its module is already loaded: importing the
    service here would pull in the web framework for every command.
    """
    found: list[type[BaseException]] = [ModelPackError, model.ModelUnavailable, VaultConfigError, ValueError]
    for name in ("privacy_gateway.config", "privacy_gateway.server"):
        error = getattr(sys.modules.get(name), "ConfigError", None)
        if isinstance(error, type) and issubclass(error, BaseException):
            found.append(error)
    return tuple(found)


def main(argv: list[str] | None = None) -> int:
    try:
        args = _parser().parse_args(argv)
    except _Usage:
        return EXIT_ERROR
    try:
        return int(args.run(args))
    except _Usage:
        return EXIT_ERROR
    except UnicodeDecodeError:
        # no detail: the exception text shows bytes of the input
        print("error: the input is not UTF-8 text", file=sys.stderr)
    except OSError as e:
        where = f": {e.filename}" if e.filename else ""
        print(f"error: {e.strerror or type(e).__name__}{where}", file=sys.stderr)
    except _expected_errors() as e:
        # a pydantic error lists the input it refused, so only its kind is shown
        shown = "the input was refused" if hasattr(e, "errors") else _one_line(e)
        print(f"error: {shown}", file=sys.stderr)
    except KeyboardInterrupt:
        return 130
    return EXIT_ERROR


if __name__ == "__main__":
    raise SystemExit(main())
