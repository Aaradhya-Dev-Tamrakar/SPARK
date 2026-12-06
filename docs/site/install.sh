#!/usr/bin/env bash
set -euo pipefail

MODE="${SPARK_MODE:-core}"
REF="${SPARK_REF:-main}"
REPO_URL="https://github.com/AaradhyaDT/SPARK"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --core)
      MODE="core"
      shift
      ;;
    --ml|--all)
      MODE="ml"
      shift
      ;;
    --ref)
      if [[ $# -lt 2 ]]; then
        echo "[ERROR] --ref requires a branch or ref argument." >&2
        exit 2
      fi
      REF="$2"
      shift 2
      ;;
    -h|--help)
      cat <<'EOF'
SPARK Remote Installer (macOS / Linux)

Usage:
  curl -LsSf <portal-url>/install.sh | bash
  curl -LsSf <portal-url>/install.sh | SPARK_MODE=ml bash
  curl -LsSf <portal-url>/install.sh | bash -s -- --ml --ref main

Options:
  --core        Lightweight gateway, wire-format parser, reports, and REST server
  --ml          Core + TensorFlow, XGBoost, and SHAP stack
  --ref <ref>   Git branch or ref name (default: main)
  -h, --help    Show this help message
EOF
      exit 0
      ;;
    *)
      echo "[ERROR] Unknown option: $1" >&2
      exit 2
      ;;
  esac
done

MODE="$(printf '%s' "$MODE" | tr '[:upper:]' '[:lower:]')"
if [[ "$MODE" != "core" && "$MODE" != "ml" ]]; then
  echo "[ERROR] Invalid mode '$MODE'. Expected 'core' or 'ml'." >&2
  exit 2
fi

if [[ "$REF" == refs/* ]]; then
  ARCHIVE_URL="${REPO_URL}/archive/${REF}.zip"
else
  HEAD_URL="${REPO_URL}/archive/refs/heads/${REF}.zip"
  TAG_URL="${REPO_URL}/archive/refs/tags/${REF}.zip"
  if command -v curl >/dev/null 2>&1; then
    if curl -fsSIL "${HEAD_URL}" >/dev/null 2>&1; then
      ARCHIVE_URL="${HEAD_URL}"
    elif curl -fsSIL "${TAG_URL}" >/dev/null 2>&1; then
      ARCHIVE_URL="${TAG_URL}"
    else
      echo "[ERROR] Ref '${REF}' was not found as a branch or tag in ${REPO_URL}." >&2
      exit 1
    fi
  else
    ARCHIVE_URL="${HEAD_URL}"
  fi
fi

echo "=================================================================="
echo " SPARK Remote Installer ($(uname -s)) - Mode: ${MODE} (Ref: ${REF})"
echo "=================================================================="

export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"

if ! command -v uv >/dev/null 2>&1; then
  echo "[*] uv not found. Installing Astral uv..."
  curl -LsSf https://astral.sh/uv/install.sh | sh
  export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"
  if ! command -v uv >/dev/null 2>&1; then
    echo "[ERROR] uv installation completed, but 'uv' is not on PATH." >&2
    exit 1
  fi
else
  echo "[*] Found uv: $(command -v uv)"
fi

install_spark() {
  local extras="$1"
  local pkg="spark"
  if [[ -n "$extras" ]]; then
    pkg="spark[${extras}]"
  fi
  local spec="${pkg} @ ${ARCHIVE_URL}"
  echo "[*] Installing ${spec} ..."
  uv tool install --force --python ">=3.11" "${spec}"
}

if [[ "$MODE" == "ml" ]]; then
  if ! install_spark "ml"; then
    echo "[ERROR] ML installation (spark[ml]) failed. Re-run with --core for gateway-only installation." >&2
    exit 1
  fi
else
  install_spark ""
fi

echo "[*] Updating shell PATH configuration via 'uv tool update-shell'..."
uv tool update-shell >/dev/null 2>&1 || true
export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"

echo "[*] Verifying spark CLI..."
spark --help >/dev/null

echo ""
echo "[OK] SPARK installed cleanly."
echo "     Check environment:    spark status"
echo "     Run replay gateway:   spark gateway --mode replay"
echo "     Launch REST server:   spark server"
