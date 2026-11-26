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

    env = os.environ | {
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
