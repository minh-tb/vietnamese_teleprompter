"""Download and verify the offline Vietnamese streaming Zipformer model."""

from __future__ import annotations

import argparse
import json
import ssl
import sys
import urllib.request
from pathlib import Path

from backend.paths import model_dir

MODEL_DIR = model_dir()
REPO_BASE_URL = "https://huggingface.co/hynt/Zipformer-30M-RNNT-Streaming-6000h/resolve/main"

MODEL_FILES = [
    {
        "remote": "encoder-epoch-31-avg-11-chunk-16-left-128.fp16.onnx",
        "local": "encoder.onnx",
        "min_bytes": 40_000_000,
    },
    {
        "remote": "decoder-epoch-31-avg-11-chunk-16-left-128.fp16.onnx",
        "local": "decoder.onnx",
        "min_bytes": 2_000_000,
    },
    {
        "remote": "joiner-epoch-31-avg-11-chunk-16-left-128.fp16.onnx",
        "local": "joiner.onnx",
        "min_bytes": 1_500_000,
    },
    {
        "remote": "config.json",
        "local": "tokens.txt",
        "min_bytes": 10_000,
    },
]


def _ssl_context() -> ssl.SSLContext:
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


def _download_with_progress(url: str, dest: Path) -> None:
    part_path = dest.with_suffix(dest.suffix + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": "vi-teleprompter-setup/1.0"})
    with urllib.request.urlopen(req, timeout=120, context=_ssl_context()) as resp:
        total = int(resp.headers.get("Content-Length") or 0)
        downloaded = 0
        last_pct = -10
        with part_path.open("wb") as fh:
            while True:
                chunk = resp.read(1024 * 256)
                if not chunk:
                    break
                fh.write(chunk)
                downloaded += len(chunk)
                if total > 0:
                    pct = int((downloaded * 100) / total)
                    if pct >= last_pct + 10 or downloaded == total:
                        last_pct = pct
                        mb_done = downloaded / (1024 * 1024)
                        mb_total = total / (1024 * 1024)
                        print(f"  -> {dest.name}: {pct}% ({mb_done:.1f}/{mb_total:.1f} MB)", flush=True)
    part_path.replace(dest)


def _normalize_tokens_file(tokens_path: Path) -> None:
    raw = tokens_path.read_text(encoding="utf-8")
    stripped = raw.lstrip()
    if stripped.startswith('"'):
        decoded = json.loads(stripped)
        if not isinstance(decoded, str):
            raise ValueError("Unexpected config.json token format")
        tokens_path.write_text(decoded, encoding="utf-8")
        raw = decoded
    if "<blk> 0" not in raw:
        raise ValueError("tokens.txt validation failed: '<blk> 0' header missing")


def verify_model_load(model_dir: Path) -> None:
    import sherpa_onnx

    recognizer = sherpa_onnx.OnlineRecognizer.from_transducer(
        tokens=str(model_dir / "tokens.txt"),
        encoder=str(model_dir / "encoder.onnx"),
        decoder=str(model_dir / "decoder.onnx"),
        joiner=str(model_dir / "joiner.onnx"),
        num_threads=2,
        sample_rate=16000,
        feature_dim=80,
        blank_penalty=0.25,
        decoding_method="greedy_search",
        enable_endpoint_detection=True,
        rule1_min_trailing_silence=1.4,
        rule2_min_trailing_silence=0.8,
        rule3_min_utterance_length=15.0,
    )
    stream = recognizer.create_stream()
    recognizer.reset(stream)
    print("[OK] sherpa-onnx OnlineRecognizer loaded Vietnamese Zipformer model offline.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Download offline Vietnamese streaming ASR model.")
    parser.add_argument("--force", action="store_true", help="Re-download all files even if present.")
    parser.add_argument("--model-dir", type=Path, default=MODEL_DIR, help="Target model directory.")
    args = parser.parse_args()

    target_dir = args.model_dir
    target_dir.mkdir(parents=True, exist_ok=True)
    print(f"Target model directory: {target_dir}")

    for spec in MODEL_FILES:
        dest = target_dir / spec["local"]
        if not args.force and dest.exists() and dest.stat().st_size >= spec["min_bytes"]:
            print(f"[SKIP] {dest.name} already present ({dest.stat().st_size / (1024 * 1024):.2f} MB)")
            continue
        url = f"{REPO_BASE_URL}/{spec['remote']}"
        print(f"[GET] {url}")
        _download_with_progress(url, dest)
        if dest.stat().st_size < spec["min_bytes"]:
            raise RuntimeError(
                f"Downloaded {dest.name} is unexpectedly small ({dest.stat().st_size} bytes)"
            )
        if spec["local"] == "tokens.txt":
            _normalize_tokens_file(dest)

    _normalize_tokens_file(target_dir / "tokens.txt")
    verify_model_load(target_dir)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"[ERROR] Model setup failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
