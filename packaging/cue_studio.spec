# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for Cue Studio (Windows .exe & macOS .app)."""

from __future__ import annotations

import sys
from pathlib import Path
from PyInstaller.utils.hooks import collect_all

ROOT = Path(SPECPATH).resolve().parent
MODEL_DIR = ROOT / "models" / "vi-streaming-zipformer"

datas = [(str(ROOT / "frontend"), "frontend")]
binaries = []
hiddenimports = [
    "backend.main",
    "uvicorn.logging",
    "uvicorn.loops",
    "uvicorn.loops.auto",
    "uvicorn.protocols",
    "uvicorn.protocols.http",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.http.h11_impl",
    "uvicorn.protocols.websockets",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.protocols.websockets.websockets_impl",
    "uvicorn.lifespan",
    "uvicorn.lifespan.on",
    "websockets",
]

for pkg in ("sherpa_onnx", "sherpa_onnx_core"):
    try:
        pkg_datas, pkg_bins, pkg_hidden = collect_all(pkg)
        datas += pkg_datas
        binaries += pkg_bins
        hiddenimports += pkg_hidden
    except Exception:
        pass

if (MODEL_DIR / "encoder.onnx").is_file():
    datas.append((str(MODEL_DIR), "models/vi-streaming-zipformer"))

a = Analysis(
    [str(ROOT / "packaging" / "entry.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "PIL", "pytest"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="CueStudio",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=sys.platform != "darwin",
    disable_windowed_traceback=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="CueStudio",
)

if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="Cue Studio.app",
        bundle_identifier="com.cuestudio.vietnameseteleprompter",
        info_plist={
            "CFBundleDisplayName": "Cue Studio",
            "CFBundleShortVersionString": "1.0.0",
            "LSBackgroundOnly": False,
            "NSHighResolutionCapable": True,
            "NSMicrophoneUsageDescription": (
                "Cue Studio processes live microphone audio locally in memory "
                "to track your Vietnamese reading pace."
            ),
        },
    )
