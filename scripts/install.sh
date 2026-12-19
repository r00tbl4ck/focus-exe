#!/usr/bin/env bash
# Focus.exe installer for Linux (tested on Arch Linux; works on any distro with Python 3.12+).
#
#   scripts/install.sh              install / update for the current user
#   scripts/install.sh --uninstall  remove menu entry, icon, launcher and autostart entry
#   scripts/install.sh --uninstall --purge   ...and delete all focus data
#
# Nothing is installed system-wide and sudo is never used.
set -euo pipefail

ROOT="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/.." && pwd)"
APP_ID="focus-exe"
DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
CONFIG_HOME="${XDG_CONFIG_HOME:-$HOME/.config}"
DESKTOP_FILE="$DATA_HOME/applications/$APP_ID.desktop"
ICON_FILE="$DATA_HOME/icons/hicolor/scalable/apps/$APP_ID.svg"
BIN_LINK="$HOME/.local/bin/$APP_ID"

info()  { printf '\033[1;35m==>\033[0m %s\n' "$*"; }
warn()  { printf '\033[1;33m warning:\033[0m %s\n' "$*" >&2; }
fail()  { printf '\033[1;31m error:\033[0m %s\n' "$*" >&2; exit 1; }

uninstall() {
    info "Removing Focus.exe desktop integration"
    rm -f "$DESKTOP_FILE" "$ICON_FILE" "$CONFIG_HOME/autostart/$APP_ID.desktop"
    [[ -L "$BIN_LINK" ]] && rm -f "$BIN_LINK"
    command -v update-desktop-database >/dev/null && update-desktop-database -q "$DATA_HOME/applications" || true
    if [[ "${1:-}" == "--purge" ]]; then
        info "Deleting focus data in $DATA_HOME/$APP_ID"
        rm -rf "${DATA_HOME:?}/$APP_ID"
    else
        info "Your sessions are kept in $DATA_HOME/$APP_ID (use --purge to delete them)"
    fi
    info "Done. You can delete $ROOT to remove the program itself."
}

if [[ "${1:-}" == "--uninstall" ]]; then
    uninstall "${2:-}"
    exit 0
fi

# ---------------------------------------------------------------- Python
PYTHON="${PYTHON:-}"
if [[ -z "$PYTHON" ]]; then
    for candidate in python3.14 python3.13 python3.12 python3 python; do
        if command -v "$candidate" >/dev/null; then PYTHON="$candidate"; break; fi
    done
fi
[[ -n "$PYTHON" ]] || fail "Python 3.12+ not found. On Arch: sudo pacman -S python"
"$PYTHON" - <<'PY' || fail "Python 3.12 or newer is required (found $("$PYTHON" --version 2>&1))."
import sys
sys.exit(0 if sys.version_info >= (3, 12) else 1)
PY
info "Using $("$PYTHON" --version) ($(command -v "$PYTHON"))"

# ------------------------------------------------------- optional system deps
missing=()
command -v notify-send >/dev/null || missing+=("libnotify")
if [[ -n "${WAYLAND_DISPLAY:-}" ]]; then
    # (no grep -q: with pipefail an early grep exit would fail the pipeline via SIGPIPE)
    ldconfig -p 2>/dev/null | grep libxcb-cursor >/dev/null || missing+=("xcb-util-cursor")
fi
if ((${#missing[@]})); then
    if command -v pacman >/dev/null; then
        warn "Recommended packages are missing: ${missing[*]}"
        warn "Install them with: sudo pacman -S --needed ${missing[*]}"
    else
        warn "Recommended libraries are missing: ${missing[*]} (install them with your package manager)"
    fi
fi

# ------------------------------------------------------------------ venv
if [[ ! -x "$ROOT/.venv/bin/python" ]]; then
    info "Creating virtual environment in $ROOT/.venv"
    "$PYTHON" -m venv "$ROOT/.venv"
fi
info "Installing Python dependencies"
"$ROOT/.venv/bin/python" -m pip install --quiet --upgrade pip
"$ROOT/.venv/bin/python" -m pip install --quiet -r "$ROOT/requirements.txt"
"$ROOT/.venv/bin/python" -c "import PySide6; print('    PySide6', PySide6.__version__)"

# ---------------------------------------------------- desktop integration
info "Installing menu entry and icon"
mkdir -p "$(dirname "$DESKTOP_FILE")" "$(dirname "$ICON_FILE")" "$(dirname "$BIN_LINK")"
cp "$ROOT/assets/focus-exe.svg" "$ICON_FILE"
cat > "$DESKTOP_FILE" <<DESKTOP
[Desktop Entry]
Type=Application
Name=Focus.exe
GenericName=Focus Timer
Comment=Pomodoro timer and productivity tracker
Exec="$ROOT/focus.sh"
Icon=$APP_ID
Terminal=false
Categories=Utility;Office;ProjectManagement;Qt;
Keywords=pomodoro;timer;focus;productivity;
StartupNotify=true
DESKTOP
chmod +x "$ROOT/focus.sh" "$ROOT/focus.py"
ln -sf "$ROOT/focus.sh" "$BIN_LINK"
command -v update-desktop-database >/dev/null && update-desktop-database -q "$DATA_HOME/applications" || true
command -v gtk-update-icon-cache >/dev/null && gtk-update-icon-cache -q -t "$DATA_HOME/icons/hicolor" 2>/dev/null || true

info "Focus.exe is installed."
echo "    Start it from your application menu, or run: $APP_ID"
[[ ":$PATH:" == *":$HOME/.local/bin:"* ]] || warn "~/.local/bin is not on your PATH; use $ROOT/focus.sh instead."
