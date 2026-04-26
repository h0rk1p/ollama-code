#!/usr/bin/env bash
# ollama-code install script (Linux / macOS)
#
# Usage:
#   curl -fsSL https://raw.githubusercontent.com/h0rk1p/ollama-code/main/install.sh | bash

set -euo pipefail

REPO_URL="${OLLAMA_CODE_REPO:-https://github.com/h0rk1p/ollama-code.git}"
INSTALL_DIR="${OLLAMA_CODE_DIR:-$HOME/.ollama-code}"
BIN_DIR="${OLLAMA_CODE_BIN:-$HOME/.local/bin}"

bold() { printf "\033[1m%s\033[0m\n" "$*"; }
info() { printf "  %s\n" "$*"; }
warn() { printf "\033[33m!  %s\033[0m\n" "$*"; }
fail() { printf "\033[31m✗  %s\033[0m\n" "$*" >&2; exit 1; }

bold "ollama-code installer"

command -v python3 >/dev/null 2>&1 || fail "python3 not found. Install Python 3.9+ first."
command -v git >/dev/null 2>&1 || fail "git not found. Install git first."

PY_VERSION=$(python3 -c 'import sys; print("%d.%d" % sys.version_info[:2])')
info "python: $PY_VERSION"

if [ ! -d "$INSTALL_DIR/.git" ]; then
    info "cloning into $INSTALL_DIR"
    git clone --depth 1 "$REPO_URL" "$INSTALL_DIR"
else
    info "updating $INSTALL_DIR"
    git -C "$INSTALL_DIR" pull --ff-only
fi

info "creating venv"
python3 -m venv "$INSTALL_DIR/.venv"
# shellcheck disable=SC1091
. "$INSTALL_DIR/.venv/bin/activate"
pip install --quiet --upgrade pip
pip install --quiet "$INSTALL_DIR"

mkdir -p "$BIN_DIR"
cat > "$BIN_DIR/ollama-code" <<EOF
#!/usr/bin/env bash
exec "$INSTALL_DIR/.venv/bin/ollama-code" "\$@"
EOF
chmod +x "$BIN_DIR/ollama-code"

bold "installed!"
info "binary: $BIN_DIR/ollama-code"

case ":$PATH:" in
    *:"$BIN_DIR":*) ;;
    *) warn "$BIN_DIR is not on your PATH. Add this to your shell rc:"
       echo "    export PATH=\"$BIN_DIR:\$PATH\"" ;;
esac

if ! command -v ollama >/dev/null 2>&1; then
    warn "ollama not found. Install it from https://ollama.com to use this tool."
fi

bold "next: pull a tool-calling model and run"
echo "    ollama pull qwen2.5-coder:7b"
echo "    ollama-code"
