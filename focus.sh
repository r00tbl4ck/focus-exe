#!/usr/bin/env bash
# Launch Focus.exe from this checkout (uses the virtual environment created by install.sh).
set -euo pipefail
DIR="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
PY="$DIR/.venv/bin/python"
if [[ ! -x "$PY" ]]; then
    echo "Focus.exe is not installed yet. Run: $DIR/scripts/install.sh" >&2
    exit 1
fi
exec "$PY" "$DIR/focus.py" "$@"
