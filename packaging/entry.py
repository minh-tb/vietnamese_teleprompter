"""Standalone frozen entrypoint for Windows (.exe) and macOS (.app)."""

from __future__ import annotations

import multiprocessing

from backend.main import run_server


def main() -> None:
    multiprocessing.freeze_support()
    run_server()


if __name__ == "__main__":
    main()
