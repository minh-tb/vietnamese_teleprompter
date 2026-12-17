#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

echo "============================================================"
echo "  Vietnamese Offline Teleprompter - Portable Setup"
echo "============================================================"

PYTHON_EXE=""
CANDIDATES=(
  python3.14
  python3.13
  python3.12
  python3.11
  python3.10
  /opt/homebrew/bin/python3
  /usr/local/bin/python3
  /Library/Frameworks/Python.framework/Versions/Current/bin/python3
  python3
)

for candidate in "${CANDIDATES[@]}"; do
  if command -v "$candidate" >/dev/null 2>&1; then
    resolved="$(command -v "$candidate")"
    if "$resolved" -c "import sys; assert sys.version_info >= (3, 10)" >/dev/null 2>&1; then
      PYTHON_EXE="$resolved"
      break
    fi
  fi
done

if [ -z "$PYTHON_EXE" ]; then
  echo "[ERROR] Could not locate Python 3.10 or newer."
  echo "Install Python from https://www.python.org/downloads/ (or 'brew install python' on macOS) and re-run ./setup.sh."
  exit 1
fi

echo "[INFO] Using Python: $PYTHON_EXE"

if [ ! -x ".venv/bin/python" ]; then
  echo "[INFO] Creating virtual environment in .venv ..."
  "$PYTHON_EXE" -m venv .venv
fi

echo "[INFO] Installing dependencies from requirements.txt ..."
".venv/bin/python" -m pip install --upgrade pip
".venv/bin/python" -m pip install -r requirements.txt

echo "[INFO] Downloading and verifying offline Vietnamese Zipformer model ..."
".venv/bin/python" scripts/download_model.py

echo ""
echo "[SUCCESS] Setup complete! Run ./start.sh (or double-click 'Start Teleprompter.command' on macOS) anytime (100% offline)."
