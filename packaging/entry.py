"""Standalone frozen entrypoint for Windows (.exe) and macOS (.app)."""

from __future__ import annotations

import multiprocessing
import os
import sys

from backend.main import run_server


def main() -> None:
    multiprocessing.freeze_support()
    # Windowed macOS .app bundles may start with stdout/stderr as None.
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")
    run_server()


if __name__ == "__main__":
    main()
