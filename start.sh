#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

NEED_SETUP=0
[ -x ".venv/bin/python" ] || NEED_SETUP=1
[ -f "models/vi-streaming-zipformer/encoder.onnx" ] || NEED_SETUP=1
[ -f "models/vi-streaming-zipformer/decoder.onnx" ] || NEED_SETUP=1
[ -f "models/vi-streaming-zipformer/joiner.onnx" ] || NEED_SETUP=1
[ -f "models/vi-streaming-zipformer/tokens.txt" ] || NEED_SETUP=1

if [ "$NEED_SETUP" -eq 1 ]; then
  echo "[INFO] First-time setup required. Running setup.sh ..."
  bash "./setup.sh"
fi

echo "[INFO] Starting Vietnamese Offline Teleprompter ..."
exec ".venv/bin/python" -m backend.main "$@"
