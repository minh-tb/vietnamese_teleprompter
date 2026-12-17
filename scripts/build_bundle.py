"""Build, smoke-test, and zip a standalone Cue Studio bundle for this OS/arch."""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SPEC_PATH = PROJECT_ROOT / "packaging" / "cue_studio.spec"
MODEL_DIR = PROJECT_ROOT / "models" / "vi-streaming-zipformer"
DIST_DIR = PROJECT_ROOT / "dist"


def _arch_tag() -> str:
    machine = platform.machine().lower()
    if machine in {"amd64", "x86_64", "x64"}:
        return "x64"
    if machine in {"arm64", "aarch64"}:
        return "arm64"
    return machine


def _os_tag() -> str:
    if sys.platform.startswith("win"):
        return "windows"
    if sys.platform == "darwin":
        return "macos"
    return "linux"


def _bundle_binary() -> tuple[Path, Path]:
    if sys.platform == "darwin":
        bundle = DIST_DIR / "Cue Studio.app"
        exe = bundle / "Contents" / "MacOS" / "CueStudio"
        return bundle, exe
    bundle = DIST_DIR / "CueStudio"
    exe = bundle / ("CueStudio.exe" if sys.platform.startswith("win") else "CueStudio")
    return bundle, exe


def _smoke_test_binary(exe: Path, port: int = 18765) -> None:
    if not exe.is_file():
        raise FileNotFoundError(f"Expected built executable missing: {exe}")

    with tempfile.TemporaryDirectory(prefix="cue_bundle_smoke_") as tmpdir:
        env = os.environ.copy()
        env["TELEPROMPTER_DATA_DIR"] = tmpdir
        env.pop("TELEPROMPTER_MODEL_DIR", None)
        proc = subprocess.Popen(
            [str(exe), "--no-browser", "--host", "127.0.0.1", "--port", str(port)],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            env=env,
        )
        health_url = f"http://127.0.0.1:{port}/api/health"
        try:
            deadline = time.monotonic() + 25.0
            last_err = None
            while time.monotonic() < deadline:
                if proc.poll() is not None:
                    out = proc.stdout.read() if proc.stdout else ""
                    raise RuntimeError(f"Bundle exited early ({proc.returncode}):\n{out}")
                try:
                    with urllib.request.urlopen(health_url, timeout=1.0) as resp:
                        data = json.loads(resp.read().decode("utf-8"))
                        if data.get("status") == "ok" and data.get("offline") is True and data.get("model_loaded") is True:
                            with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=1.0) as root_resp:
                                assert root_resp.status == 200
                            print(f"[OK] Frozen bundle smoke test passed: {data}")
                            return
                except Exception as exc:
                    last_err = exc
                    time.sleep(0.3)
            raise RuntimeError(f"Frozen bundle failed health check within 25s: {last_err}")
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)


def _archive_bundle(bundle: Path, archive_path: Path) -> None:
    if archive_path.exists():
        archive_path.unlink()
    if sys.platform == "darwin":
        # Preserve macOS .app symlinks and executable permissions cleanly via ditto.
        subprocess.run(
            ["ditto", "-c", "-k", "--sequesterRsrc", "--keepParent", str(bundle), str(archive_path)],
            check=True,
        )
        return
    with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(bundle.rglob("*")):
            if path.is_file():
                zf.write(path, path.relative_to(bundle.parent))


def main() -> int:
    parser = argparse.ArgumentParser(description="Build & smoke-test standalone Cue Studio bundle.")
    parser.add_argument("--download-model", action="store_true", help="Download model if missing.")
    parser.add_argument("--skip-smoke", action="store_true", help="Skip frozen executable smoke test.")
    args = parser.parse_args()

    if not (MODEL_DIR / "encoder.onnx").is_file():
        if args.download_model:
            subprocess.run([sys.executable, str(PROJECT_ROOT / "scripts" / "download_model.py")], check=True)
        else:
            raise FileNotFoundError(
                f"Model files not found at {MODEL_DIR}. Run scripts/download_model.py or pass --download-model."
            )

    for folder in (PROJECT_ROOT / "build", DIST_DIR):
        if folder.exists():
            shutil.rmtree(folder)

    subprocess.run(
        [sys.executable, "-m", "PyInstaller", str(SPEC_PATH), "--noconfirm", "--clean"],
        cwd=str(PROJECT_ROOT),
        check=True,
    )

    bundle, exe = _bundle_binary()
    if not args.skip_smoke:
        _smoke_test_binary(exe)

    archive = DIST_DIR / f"CueStudio-{_os_tag()}-{_arch_tag()}.zip"
    _archive_bundle(bundle, archive)
    print(f"[SUCCESS] Packaged standalone archive: {archive} ({archive.stat().st_size / (1024 * 1024):.1f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
