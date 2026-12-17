"""Cross-platform path resolution for source and frozen (PC/Mac) runs."""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping
from pathlib import Path

APP_DIR_NAME = "CueStudio"


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def resource_root() -> Path:
    if is_frozen():
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            return Path(meipass).resolve()
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def user_data_root(
    platform: str | None = None,
    env: Mapping[str, str] | None = None,
    home: Path | None = None,
    frozen: bool | None = None,
) -> Path:
    env_map = os.environ if env is None else env
    override = env_map.get("TELEPROMPTER_DATA_DIR")
    if override:
        return Path(override).expanduser()

    is_app_frozen = is_frozen() if frozen is None else frozen
    if not is_app_frozen and platform is None:
        return resource_root()

    plat = sys.platform if platform is None else platform
    home_dir = Path.home() if home is None else home
    if plat == "darwin":
        return home_dir / "Library" / "Application Support" / APP_DIR_NAME
    if plat.startswith("win"):
        base = env_map.get("LOCALAPPDATA")
        return (Path(base) if base else home_dir / "AppData" / "Local") / APP_DIR_NAME
    xdg = env_map.get("XDG_DATA_HOME")
    return (Path(xdg) if xdg else home_dir / ".local" / "share") / APP_DIR_NAME


def frontend_dir() -> Path:
    return resource_root() / "frontend"


def model_dir(env: Mapping[str, str] | None = None) -> Path:
    env_map = os.environ if env is None else env
    override = env_map.get("TELEPROMPTER_MODEL_DIR")
    if override:
        return Path(override).expanduser()
    bundled = resource_root() / "models" / "vi-streaming-zipformer"
    if (bundled / "encoder.onnx").is_file() or not is_frozen():
        return bundled
    return user_data_root(env=env_map) / "models" / "vi-streaming-zipformer"


def script_path(env: Mapping[str, str] | None = None) -> Path:
    return user_data_root(env=env) / "data" / "scripts.json"
