"""Vercel build step: build the web app, then migrate the production database.

Runs after Vercel installs the Python dependencies. Node and npm are part of the build image.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def run(cmd: list[str], cwd: Path) -> None:
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, cwd=cwd, check=True)


def main() -> None:
    npm = shutil.which("npm")
    if npm is None:
        sys.exit("npm not found on PATH")
    run([npm, "ci", "--no-audit", "--no-fund"], ROOT / "web")
    run([npm, "run", "build"], ROOT / "web")

    if os.environ.get("VERCEL_ENV") == "production" and os.environ.get("DATABASE_URL"):
        run([sys.executable, "-m", "alembic", "upgrade", "head"], ROOT)
    else:
        print("Skipping migrations (not a production build or no DATABASE_URL).")


if __name__ == "__main__":
    main()
