# Cue Studio

A local Vietnamese teleprompter with voice tracking and manual scrolling.

## Start on Windows

1. Install native 64-bit CPython 3.10 or newer. Run `setup.bat` once with internet access to install dependencies and verify the Vietnamese Zipformer model.
2. Run `start.bat`. The default address is [127.0.0.1:8765](http://127.0.0.1:8765/). Keep the server window open during use. Press Ctrl+C in that window to stop it.
3. Open the demo, create a script, or import UTF-8 text from a `.txt` or `.md` file. Use **Save** or Ctrl+S to keep edits.
4. For Voice Follow, select your input under **Prompter settings → Microphone** and click **Test Microphone**. Allow microphone access if prompted. You can run the test with an empty script.
5. Choose **Voice Follow** or **Manual**. Select **Start Teleprompter** to check framing, then press **Space** or **Play**. Manual playback works without a microphone.

## Check the microphone

The Studio test analyzes PCM in the browser without recording or sending audio to the speech server. Check the device name, look for **running** beside AudioContext and watch the PCM frame count rise by about 31 per second. Speak normally. The RMS meter should move and VAD should show **Speech** when the level reaches 0.004.

If the count rises while RMS stays at zero, check the microphone mute switch and the selected Windows input. If the count stays at zero, check browser microphone access and retry. **Stop Test** releases the microphone. Changing inputs, hiding the tab or starting the prompter also ends the test.

The launcher runs setup automatically if the virtual environment or model files are missing. After setup the application runs offline. If a download was damaged, run `.venv\Scripts\python.exe scripts\download_model.py --force` with internet access to replace the model files.

## Reading

In Voice Follow, read the underlined word. Matched words dim as you speak. Pause or go off script and the scrolling brakes. Click any word to pick up there. Speech only tracks reading position.

In Manual, set a speed in pixels per second. The syllable and word rates are estimates based on the script and layout. Hold the jog control to shuttle in either direction, then release it to return to normal playback or pause. The wheel and left/right arrows nudge the script.

| Key | Action |
| --- | --- |
| Space | Play or pause |
| V | Switch playback mode |
| ↑ / ↓ | Raise or lower manual speed |
| [ / ] | Decrease or increase font size |
| M | Mirror horizontally |
| R | Return to the beginning |
| D | Toggle speech diagnostics |
| F | Toggle fullscreen |
| Esc | Return to the editor |

## Local data and configuration

The default server listens only on this computer. Scripts live in `data/scripts.json`. The first launch creates a Vietnamese sample if this file is absent. Use **Export** to save a separate text copy. Display settings stay in browser local storage.

During Voice Follow playback, audio passes from the browser to the configured server in memory. The application has no audio recording or camera feature. Pause, switching to Manual, hiding the tab, or leaving the prompter releases the microphone. Diagnostics display the current transcript in memory.

Use `start.bat --no-browser --port 8766` to change the port and open the page yourself. Equivalent options are available via `.venv\Scripts\python.exe -m backend.main`.

| Argument | Environment variable | Default |
| --- | --- | --- |
| `--host` | `TELEPROMPTER_HOST` | `127.0.0.1` |
| `--port` | `TELEPROMPTER_PORT` | `8765` |
| `--ssl-certfile` | `TELEPROMPTER_SSL_CERTFILE` | unset |
| `--ssl-keyfile` | `TELEPROMPTER_SSL_KEYFILE` | unset |
| `--no-browser` | `TELEPROMPTER_NO_BROWSER=1` | open browser |

Keep the default host for single-computer use. Binding a network interface makes the script library available to other clients without authentication. For a trusted network deployment, use both TLS options with a certificate trusted by the reading device. Voice Follow needs a secure browser context such as localhost or HTTPS.

## Verification

- Run `.venv\Scripts\pytest.exe -v` after setup. The model smoke test uses real local inference and the API tests use a temporary script store.
- With a recent Node.js installation, run `node --test tests/frontend.test.mjs` for resampling and scroll physics.
- For optional browser checks, run the server on the default port and use a Python environment with Playwright and installed Chrome to run `python tests/browser_check.py`. The test uses a disposable browser context, an unsaved draft and a synthesized tone. To test another address, set `CUE_TEST_URL`.

Node.js and Playwright are only needed for their respective developer tests.
