# Cue Studio

A 100% offline Vietnamese teleprompter with voice tracking, reverse karaoke, and smooth manual scrolling for Windows PC and Mac.

## Option 1: Standalone App (Zero Python Required)

Download the release archive for your computer from **GitHub Releases**:

- **Windows PC (64-bit):** `CueStudio-windows-x64.zip` — extract and double-click `CueStudio.exe`.
- **Mac (Apple Silicon M1–M4):** `CueStudio-macos-arm64.zip` — unzip and open `Cue Studio.app`.
- **Mac (Intel):** `CueStudio-macos-x64.zip` — unzip and open `Cue Studio.app`.

Both bundles already include the local Vietnamese Zipformer speech model and work **100% offline** with no internet connection or Python installation.

> **macOS first-launch note:** Unsigned open-source builds trigger a one-time Gatekeeper warning. Control-click (right-click) `Cue Studio.app` -> **Open**, or run:
> ```bash
> xattr -dr com.apple.quarantine "Cue Studio.app"
> ```

## Option 2: Run from Source (Windows, macOS, or Linux)

Requires Python 3.10 or newer (64-bit).

- **Windows:** Double-click `start.bat`. First launch runs `setup.bat` automatically, creates `.venv`, installs dependencies, and downloads the ~48.5 MB Vietnamese Zipformer model once.
- **macOS (Finder):** Double-click `Start Teleprompter.command` (or run `./start.sh` in Terminal). First launch runs `./setup.sh` automatically.
- **Linux:** Run `./start.sh` in a terminal.

After setup finishes, the app opens [http://127.0.0.1:8765/](http://127.0.0.1:8765/) and runs **100% offline**. If a model download is damaged, run `.venv/bin/python scripts/download_model.py --force` (or `.venv\Scripts\python.exe scripts\download_model.py --force` on Windows).

## Reading & Shortcuts

- **Voice Follow:** Read the underlined word. Matched Vietnamese syllables dim smoothly behind you (`60 ms` fade). Pause or ad-lib off-script and scrolling brakes automatically; click any word to jump and re-anchor.
- **Manual:** Set continuous speed (`5–650 px/s`). Hold the spring-return **Jog** shuttle (`-3×` to `+3×`) to scrub in either direction; use mouse wheel or Left/Right arrows to nudge.

| Key | Action |
| --- | --- |
| Space | Play or pause |
| V | Switch Voice Follow / Manual |
| ↑ / ↓ | Raise or lower manual speed |
| [ / ] | Decrease or increase font size (`18–180 px`) |
| M | Mirror horizontally |
| R | Return to the beginning |
| D | Toggle diagnostic HUD |
| F | Toggle fullscreen |
| Esc | Return to the studio editor |

## Local Data, Privacy & Configuration

- **Zero Webcam & Zero Recording:** Cue Studio never accesses any camera (`video: false`) and never writes audio to disk. Microphone PCM frames are processed strictly in RAM.
- **Script Storage:** Source runs store scripts in `data/scripts.json` (seeding a Vietnamese demo script if absent). Standalone bundles store scripts in:
  - **Windows:** `%LOCALAPPDATA%\CueStudio\data\scripts.json`
  - **macOS:** `~/Library/Application Support/CueStudio/data/scripts.json`
  - **Linux:** `~/.local/share/CueStudio/data/scripts.json`
- **CLI / Environment Options:** Pass flags to `start.bat`, `./start.sh`, or `CueStudio`:

| Argument | Environment variable | Default |
| --- | --- | --- |
| `--host` | `TELEPROMPTER_HOST` | `127.0.0.1` |
| `--port` | `TELEPROMPTER_PORT` | `8765` |
| `--ssl-certfile` | `TELEPROMPTER_SSL_CERTFILE` | unset |
| `--ssl-keyfile` | `TELEPROMPTER_SSL_KEYFILE` | unset |
| `--no-browser` | `TELEPROMPTER_NO_BROWSER=1` | open browser |
| — | `TELEPROMPTER_DATA_DIR` | OS app data / repo root |
| — | `TELEPROMPTER_MODEL_DIR` | bundled / `models/` |

## Building a Standalone Bundle Locally & Testing

- **Run Python tests:** `.venv\Scripts\pytest.exe -v` (Windows) or `.venv/bin/pytest -v` (macOS/Linux).
- **Run JS unit tests:** `node --test tests/frontend.test.mjs`.
- **Build standalone OS bundle:**
  ```bash
  pip install pyinstaller
  python scripts/build_bundle.py
  ```
  This builds, smoke-tests the frozen executable offline, and writes `dist/CueStudio-<os>-<arch>.zip`.
