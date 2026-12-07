"""Command line: manage model packs and try the detector.

privacy-gateway pack install <folder | .tar.gz | .zip>    verify and install a model pack
privacy-gateway pack list                                 installed packs; * marks the one in use
privacy-gateway pack use <name>                           switch to another installed pack
privacy-gateway redact [--rules] [--lang en] < letter.txt masked text on stdout
privacy-gateway doctor                                    what would load, and what is missing
"""

from __future__ import annotations

import argparse
import importlib.util
import sys

from privacy_gateway import __version__, packs
from privacy_gateway.engine import model
from privacy_gateway.engine.pack_format import ModelPackError


def _pack(args: argparse.Namespace) -> int:
    if args.action == "install":
        target = packs.install(args.source)
        print(f"installed and in use: {target.name}\n{target}")
    elif args.action == "use":
        packs.activate(args.source)
        print(f"in use: {args.source}")
    else:
        current = packs.active()
        found = packs.installed()
        for name, manifest in found.items():
            size = sum(f.get("bytes", 0) for f in manifest["files"].values()) / 1e6
            print(
                f"{'*' if name == current else ' '} {name}  {size:.0f} MB  from {manifest.get('source', {}).get('model', '?')}"
            )
        if not found:
            print(f"no model packs in {packs.packs_dir()}")
    return 0


def _redact(args: argparse.Namespace) -> int:
    from privacy_gateway import Gateway

    result = Gateway("rules" if args.rules else "hybrid").redact(sys.stdin.read(), lang=args.lang)
    sys.stdout.write(result.text)
    if result.held:
        print("\nheld for review: " + ", ".join(result.hold_reasons), file=sys.stderr)
        return 3
    return 0


def _doctor(_: argparse.Namespace) -> int:
    print(f"privacy-gateway {__version__}")
    print(f"pack folder: {packs.packs_dir()}")
    for lib in ("onnxruntime", "tokenizers", "numpy", "gliner"):
        print(f"  {lib:12s} {'installed' if importlib.util.find_spec(lib) else 'not installed'}")
    try:
        backend, pack = model.resolve_backend()
        print(f"hybrid detector: ready ({backend}{', pack ' + pack if pack else ''})")
    except model.ModelUnavailable as e:
        print(f"hybrid detector: NOT ready. {e}")
        print("rules detector: ready")
        return 1
    return 0


def _serve(args: argparse.Namespace) -> int:
    if importlib.util.find_spec("fastapi") is None or importlib.util.find_spec("uvicorn") is None:
        print('error: the service needs `pip install "privacy-gateway[server]"`', file=sys.stderr)
        return 2
    from privacy_gateway import server

    try:
        server.serve(args.host, args.port)
    except server.ConfigError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="privacy-gateway")
    ap.add_argument("--version", action="version", version=__version__)
    sub = ap.add_subparsers(dest="command", required=True)
    p = sub.add_parser("pack", help="install, list or switch model packs")
    p.add_argument("action", choices=["install", "list", "use"])
    p.add_argument("source", nargs="?", help="pack folder or archive (install), or pack name (use)")
    p.set_defaults(run=_pack)
    r = sub.add_parser("redact", help="mask text from standard input")
    r.add_argument("--rules", action="store_true", help="rules only: no model, names are not found")
    r.add_argument("--lang", default=None)
    r.set_defaults(run=_redact)
    sub.add_parser("doctor", help="show what is installed and what would load").set_defaults(run=_doctor)
    v = sub.add_parser("serve", help="run the HTTP service")
    v.add_argument("--host", default="127.0.0.1")
    v.add_argument("--port", type=int, default=8000)
    v.set_defaults(run=_serve)
    args = ap.parse_args(argv)
    if args.command == "pack" and args.action in ("install", "use") and not args.source:
        ap.error(f"pack {args.action} needs an argument")
    try:
        return int(args.run(args))
    except (ModelPackError, model.ModelUnavailable) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
