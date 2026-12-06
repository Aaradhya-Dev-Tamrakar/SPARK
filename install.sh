#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

MODE="core"
for arg in "$@"; do
  case "$arg" in
    --core) MODE="core" ;;
    --ml) MODE="ml" ;;
    --dev) MODE="dev" ;;
    --all) MODE="all" ;;
    -h|--help)
      cat <<'EOF'
SPARK Installer (Linux / macOS)

Usage: ./install.sh [--core | --ml | --dev | --all]
  --core   Gateway, wire-format parser, ReportLab PDF/HTML reports, REST server
  --ml     Core + TensorFlow, XGBoost, and SHAP stack
  --dev    Core + pytest, ruff, pre-commit, and nbformat
  --all    Full environment (dev + ml)
EOF
      exit 0
      ;;
    *)
      echo "[ERROR] Unknown option: $arg" >&2
      exit 2
      ;;
  esac
done

echo "=================================================================="
echo " SPARK Installer ($(uname -s)) - Mode: $MODE"
echo "=================================================================="

if command -v uv >/dev/null 2>&1; then
  echo "[*] Found uv package manager."
  case "$MODE" in
    all) uv sync --extra dev --extra ml ;;
    dev) uv sync --extra dev ;;
    ml) uv sync --extra ml ;;
    *) uv sync ;;
  esac
  echo "[*] Verifying CLI entrypoint..."
  uv run --no-sync spark --help >/dev/null
  echo "[OK] Installed via uv. Run 'uv run spark status' or 'make help'."
  exit 0
fi

echo "[*] uv not found; falling back to Python .venv + pip..."
PY_BIN=""
for candidate in python3.13 python3.12 python3.11 python3 python; do
  if command -v "$candidate" >/dev/null 2>&1; then
    if "$candidate" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)'; then
      PY_BIN="$candidate"
      break
    fi
  fi
done

if [[ -z "$PY_BIN" ]]; then
  echo "[ERROR] Python 3.11+ or uv is required." >&2
  exit 1
fi

if [[ ! -x ".venv/bin/python" ]]; then
  echo "[*] Creating virtual environment in .venv using $PY_BIN..."
  "$PY_BIN" -m venv .venv
fi

# shellcheck disable=SC1091
source .venv/bin/activate
python -m pip install --upgrade pip
case "$MODE" in
  all) pip install -e ".[dev,ml]" ;;
  dev) pip install -e ".[dev]" ;;
  ml) pip install -e ".[ml]" ;;
  *) pip install -e . ;;
esac

spark --help >/dev/null
echo "[OK] Installed into .venv. Run 'spark status' or 'make help'."
