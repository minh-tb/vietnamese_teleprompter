# 100% Offline Vietnamese Voice-Controlled Teleprompter — Implementation Plan

## Goal Description

Build a **100% Offline, Vietnamese Voice-Controlled Teleprompter** modeled after [CuePrompter.com](https://cueprompter.com/teleprompter.php), powered by a local **Python FastAPI + WebSocket backend** (`sherpa-onnx` streaming Vietnamese Zipformer ASR) and a **zero-CDN Browser Studio & Fullscreen Prompter UI**.

### Strict Privacy & Non-Goals
- **NO Webcam / Camera Access:** Never request `video: true` (`getUserMedia` uses `video: false` strictly).
- **NO Audio or Video Recording:** Never use `MediaRecorder` or write microphone audio to disk. Audio frames are processed strictly in volatile RAM for real-time word alignment and immediately discarded.
- **100% Offline Operation:** Zero external `http://` or `https://` assets, CDNs, or cloud APIs in the frontend or runtime.
- **Pure Voice-Tracking Pacing Only:** No spoken voice commands (avoiding accidental misfires mid-speech). Playback controls use keyboard, mouse, or touch.

---

## Core Features & Approved Design

1. **Dim-Behind Reverse Karaoke (Vietnamese):**
   - Upcoming unread script remains 100% bright & high-contrast for effortless look-ahead reading.
   - Spoken Vietnamese syllables smoothly dim/fade behind an active-word reading indicator (`10%–60%` configurable dim opacity).
2. **Dual-Mode 60/120Hz Smooth Scroll Physics Controller:**
   - **Voice-Follow Mode:** Sub-pixel GPU transform (`translate3d`) combining critically-damped spring tracking toward the eye-line marker with live syllable-velocity feed-forward; auto-pauses smoothly on silence or off-script ad-libs and supports **click-any-word** to jump and re-anchor.
   - **Manual Smooth-Cruise Mode:** Expanded continuous speed range (`5–650 px/s` / `0.1x–20.0x` + WPM/SPM readout), exponential inertia easing on start/stop/speed changes, and a spring-return **Jog / Shuttle** paddle (`-3x` to `+3x`).
3. **Expanded Studio Settings & Offline Script Library:**
   - Expanded Font Sizes (`18px–180px`, `1px` precision), Line Height (`1.1–2.4`), Letter Spacing, Column Width / Margin (`25%–100%`), Horizontal & Vertical Mirror Flip (script stage only; operator HUD stays un-mirrored), 6 High-Contrast Themes + Custom Color Pickers, Eye-Line Marker, Start Countdown (`Off / 3s / 5s / 10s`), and local `.txt`/`.md` import & export.
4. **Approved 5 Adjustments:**
   1. **Portable Setup & GitHub Hygiene:** Auto-detect native Windows CPython via `py -3` / `where python` (skipping MSYS2/mingw) with `%LOCALAPPDATA%\Python\...` fallback only if needed; `start.bat` auto-invokes `setup.bat` if `.venv` or model files are missing; `.gitignore` ignores `.venv/`, `models/`, `__pycache__/`, `data/scripts.json`; all code paths are relative to project root; demo script is seeded from code when `data/scripts.json` is absent.
   2. **ASR Stream Reset & Endpoint Handling:** Explicit `recognizer.reset(stream)` + stream recreation and aligner ASR history clear on `seek_token`, `pause`, `reset`, and `init_script` / script switch, plus clean `segment_id` tracking across `sherpa-onnx` endpoint resets.
   3. **Mixed English / OOV Tolerance:** Bridge over 1–2 unmatched English words/acronyms in Vietnamese scripts when subsequent Vietnamese syllables match with high confidence, preventing cursor stalls.
   4. **Toggleable Debug HUD:** Diagnostic overlay (`D` key or `🐞` toggle, off by default) showing raw live ASR text, cursor token index, `on_script` state, RMS/VAD indicator, and WebSocket RTT latency.
   5. **Configurable Host/Port/SSL:** Defaults to `127.0.0.1:8765`, configurable via `--host`, `--port`, `--ssl-certfile`, `--ssl-keyfile` (and matching `TELEPROMPTER_*` environment variables).

---

## System Architecture

```mermaid
flowchart LR
    subgraph Browser["Browser UI (100% Local Assets, Zero CDN)"]
        Mic["Mic Capture (AudioWorklet 16kHz PCM, RAM Only)"]
        UI["Studio Editor & Offline Script Library"]
        Prompter["Fullscreen Prompter (Dim-Behind Reverse Karaoke)"]
        Physics["60/120Hz Sub-Pixel Physics Scroll Controller"]
    end

    subgraph Backend["Local Python FastAPI Server (127.0.0.1:8765)"]
        WS["WebSocket /ws/speech"]
        ASR["sherpa-onnx OnlineRecognizer (Vietnamese Zipformer chunk-16)"]
        Aligner["Vietnamese Fuzzy, Phonetic & OOV-Bridging Aligner"]
        Store["Local JSON Script Store (/api/scripts)"]
    end

    Mic -->|"32ms Int16 PCM"| WS
    WS --> ASR
    ASR -->|"Streaming VI Syllables + Segment ID"| Aligner
    Aligner -->|"cursor_index, speaking_rate_sps, on_script"| WS
    WS --> Physics
    WS --> Prompter
    Prompter -->|"seek_token (click any word)"| WS
    UI <-->|"REST CRUD"| Store
```

---

## Project Layout

```text
.
├── .gitignore
├── plan.md
├── setup.bat
├── start.bat
├── requirements.txt
├── scripts/
│   └── download_model.py
├── models/
│   └── vi-streaming-zipformer/
├── data/
│   └── scripts.json
├── backend/
│   ├── __init__.py
│   ├── main.py
│   ├── vi_numbers.py
│   ├── vi_aligner.py
│   ├── asr_engine.py
│   └── script_store.py
├── frontend/
│   ├── index.html
│   ├── css/
│   │   └── styles.css
│   └── js/
│       ├── app.js
│       ├── pcm-processor.js
│       ├── speech_client.js
│       ├── scroll_controller.js
│       ├── karaoke_renderer.js
│       └── script_library.js
└── tests/
    ├── test_vi_numbers.py
    ├── test_vi_aligner.py
    ├── test_api_and_offline.py
    └── test_asr_smoke.py
```

---

## WebSocket & REST API Contract

- `GET /api/health` → `{ status, model_loaded, model_dir, offline }`
- `GET /api/scripts`, `POST /api/scripts`, `PUT /api/scripts/{id}`, `DELETE /api/scripts/{id}`
- `POST /api/tokenize` → `{ tokens: ScriptToken[], stats: { word_count, syllable_count, estimated_seconds_at_150wpm } }`
- `WS /ws/speech`:
  - **Client JSON:** `init_script`, `seek_token`, `pause`, `reset`, `ping`
  - **Client Binary:** 16kHz mono `Int16` PCM chunks (RAM-only)
  - **Server JSON:** `tokens_ready`, `alignment` (`cursor_index`, `active_index`, `speaking_rate_sps`, `on_script`, `confidence`, `rms`, `vad_speech`, `segment_id`, `partial_text`), `pong`

---

## Verification Plan

1. **Automated Suite (`pytest -v`):**
   - `tests/test_vi_numbers.py`: Vietnamese numbers, years, percentages, dates, and OOV/English tagging.
   - `tests/test_vi_aligner.py`: Syllable progression, regional accents, spoken numbers, 1–2 OOV English word bridging, endpoint segment resets, `seek`/`pause` ASR clear, duplicate-phrase safety, and ad-lib freeze/resume.
   - `tests/test_api_and_offline.py`: FastAPI CRUD, WebSocket protocol, CLI args (`--host`, `--port`, `--ssl-*`), and static scan proving zero external URLs, zero webcam/recording calls, and zero hardcoded user/workspace paths.
   - `tests/test_asr_smoke.py`: Real `sherpa-onnx` Vietnamese Zipformer offline model load, decode, and `hard_reset()`.
2. **Live Browser Verification:**
   - Verify Studio Editor, expanded font sizes (`18–180px`) & speeds (`5–650 px/s`), mirror modes with un-mirrored HUD, click-to-seek, Manual Smooth-Cruise + Jog/Shuttle, and toggleable Debug HUD (`D`).
