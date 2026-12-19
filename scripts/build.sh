#!/usr/bin/env bash
# Build a standalone Linux bundle in dist/focus-exe/ (and a tarball) with PyInstaller.
set -euo pipefail
ROOT="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/.." && pwd)"
cd "$ROOT"
[[ -x .venv/bin/python ]] || { echo "Run scripts/install.sh first." >&2; exit 1; }
.venv/bin/python -m pip install --quiet -r requirements-dev.txt
.venv/bin/python -m pytest -q
.venv/bin/pyinstaller --noconfirm --clean focus-exe.spec
VERSION="$(.venv/bin/python -c 'import focus_exe; print(focus_exe.__version__)')"
tar -C dist -czf "dist/focus-exe-$VERSION-linux-x86_64.tar.gz" focus-exe
echo "Built dist/focus-exe/focus-exe and dist/focus-exe-$VERSION-linux-x86_64.tar.gz"
