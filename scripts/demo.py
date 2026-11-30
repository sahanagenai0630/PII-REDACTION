"""Start the product: the gateway on the real pipeline, serving the built UI on http://localhost:8000.

    python scripts/demo.py            # builds ui/dist first if it is missing
    python scripts/demo.py --rebuild  # always rebuild the UI

Works on Windows without make. Demo keys for the two roles are generated at every start and handed
to the page only on localhost (DEMO_MODE). Synthetic data only.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def ensure_vault_key() -> str:
    """The persistent vault's AES-256 key: VAULT_KEY from the environment or .env.secrets, else a new one
    written to .env.secrets (git-ignored, owner-only). The key is never printed."""
    import secrets

    if os.environ.get("VAULT_KEY"):
        return os.environ["VAULT_KEY"]
    path = ROOT / ".env.secrets"
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("VAULT_KEY="):
                return line.split("=", 1)[1].strip()
    key = secrets.token_hex(32)
    existing = path.read_text(encoding="utf-8") if path.exists() else ""
    sep = "" if not existing or existing.endswith("\n") else "\n"
    path.write_text(existing + sep + f"VAULT_KEY={key}\n", encoding="utf-8")
    os.chmod(path, 0o600)
    print("Created a vault key in .env.secrets (keep it out of git; losing it makes stored maps unreadable)")
    return key


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rebuild", action="store_true", help="rebuild the UI even if ui/dist exists")
    ap.add_argument("--port", default="8000")
    args = ap.parse_args()

    npm = shutil.which("npm")
    if args.rebuild or not (ROOT / "ui" / "dist" / "index.html").exists():
        if npm is None:
            print("npm not found: install Node 20+ to build the UI", file=sys.stderr)
            return 1
        if not (ROOT / "ui" / "node_modules").exists():
            subprocess.run([npm, "ci"], cwd=ROOT / "ui", check=True)
        subprocess.run([npm, "run", "build"], cwd=ROOT / "ui", check=True)

    vault_key = ensure_vault_key()
    env = os.environ | {
        "VAULT_PATH": os.environ.get("VAULT_PATH", str(ROOT / "data" / "vault" / "vault.db")),
        "VAULT_KEY": vault_key,
        "DETECTOR_MODE": "pipeline",
        "PROXY_MODE": "pipeline",
        "DEMO_MODE": "true",
        "SYNTHETIC_ONLY": os.environ.get("SYNTHETIC_ONLY", "true"),
        "HF_HUB_OFFLINE": "1",
        "TRANSFORMERS_OFFLINE": "1",
        "PYTHONIOENCODING": "utf-8",
    }
    print(f"Privacy Gateway on http://localhost:{args.port}  (Ctrl+C to stop)")
    cmd = [sys.executable, "-m", "uvicorn", "api.app:app", "--host", "127.0.0.1", "--port", args.port]
    return subprocess.call(cmd, cwd=ROOT, env=env)


if __name__ == "__main__":
    raise SystemExit(main())
