"""FastAPI application and portable local launcher."""

import argparse
import asyncio
import json
import logging
import os
import socket
import ssl
import sys
import threading
import urllib.request
import webbrowser
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

import uvicorn
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .asr_engine import StreamingASRSession, load_recognizer
from .paths import frontend_dir, model_dir
from .script_store import ScriptStore
from .vi_aligner import VietnameseAligner, token_payload, tokenize


class Text(BaseModel):
    text: str


class Script(Text):
    title: str


class NoCacheStaticFiles(StaticFiles):
    async def get_response(self, path: str, scope):
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-cache"
        return response


async def speech_socket(ws: WebSocket):
    origin = ws.headers.get("origin")
    if origin and urlsplit(origin).netloc.lower() != (ws.headers.get("host") or "").lower():
        await ws.close(code=1008)
        return
    await ws.accept()
    recognizer = ws.app.state.recognizer
    if recognizer is None:
        await ws.send_json({
            "type": "error",
            "message": "Model unavailable. Run setup.bat (Windows) or ./setup.sh (macOS/Linux).",
        })
        await ws.close(code=1011)
        return
    session = StreamingASRSession(recognizer)
    aligner = VietnameseAligner()
    try:
        while True:
            packet = await ws.receive()
            if packet["type"] == "websocket.disconnect":
                break
            if packet.get("bytes") is not None:
                frame = packet["bytes"]
                if not frame or len(frame) % 2 or len(frame) > 32000:
                    await ws.send_json({"type": "error", "message": "Invalid PCM16 frame"})
                    continue
                segment, text, endpoint, rms, speech = await asyncio.to_thread(
                    session.accept_pcm16, frame)
                del frame, packet
                aligner.process_asr_update(text, segment, endpoint, speech)
                reply = {}
            else:
                try:
                    text_payload = packet.get("text")
                    if text_payload is None:
                        raise ValueError
                    msg = json.loads(text_payload)
                    if not isinstance(msg, dict):
                        raise ValueError
                    kind = msg["type"]
                    if kind == "ping":
                        await ws.send_json({"type": "pong", "t0": msg.get("t0")})
                        continue
                    if kind == "init_script" and isinstance(msg.get("text"), str):
                        session.hard_reset()
                        aligner.load_script(msg["text"])
                        await ws.send_json({"type": "tokens_ready", **token_payload(aligner.tokens)})
                    elif kind == "seek_token" and type(msg.get("index")) is int:
                        session.hard_reset()
                        aligner.seek(msg["index"])
                    elif kind == "pause":
                        session.hard_reset()
                        aligner.reset_asr_history()
                    elif kind == "reset":
                        session.hard_reset()
                        aligner.reset()
                    else:
                        raise ValueError
                except (KeyError, ValueError, TypeError):
                    await ws.send_json({"type": "error", "message": "Invalid speech control"})
                    continue
                segment, text, rms, speech = session.segment_id, "", 0.0, False
                reply = {"ack": kind}
            await ws.send_json({"type": "alignment", **aligner.state(), **reply,
                                "rms": rms, "vad_speech": speech,
                                "segment_id": segment, "partial_text": text})
    except (WebSocketDisconnect, RuntimeError):
        pass


def create_app(script_path: Path | None = None, browser_url=None):
    store = ScriptStore(script_path)

    @asynccontextmanager
    async def lifespan(app):
        store.list()
        try:
            app.state.recognizer = await asyncio.to_thread(load_recognizer)
        except (OSError, RuntimeError):
            logging.exception("Voice model could not load. Manual mode is still available.")
            app.state.recognizer = None
        browser_timer = None
        if browser_url:
            browser_timer = threading.Timer(.6, webbrowser.open, args=(browser_url,))
            browser_timer.start()
        try:
            yield
        finally:
            if browser_timer is not None:
                browser_timer.cancel()
            app.state.recognizer = None

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.recognizer = None

    @app.get("/api/health")
    def health():
        return {"status": "ok", "offline": True, "model_dir": str(model_dir()),
                "model_loaded": app.state.recognizer is not None}

    @app.get("/api/scripts")
    def scripts():
        return store.list()

    @app.post("/api/scripts", status_code=201)
    def create(script: Script):
        return store.save(script.title, script.text)

    @app.put("/api/scripts/{script_id}")
    def update(script_id: str, script: Script):
        try:
            return store.save(script.title, script.text, script_id)
        except KeyError:
            raise HTTPException(404, "Script not found") from None

    @app.delete("/api/scripts/{script_id}", status_code=204)
    def remove(script_id: str):
        try:
            store.delete(script_id)
        except KeyError:
            raise HTTPException(404, "Script not found") from None

    @app.post("/api/tokenize")
    def analyze(body: Text):
        return token_payload(tokenize(body.text))

    app.websocket("/ws/speech")(speech_socket)
    app.mount("/", NoCacheStaticFiles(directory=frontend_dir(), html=True, check_dir=False))
    return app


def _can_bind(host: str, port: int) -> bool:
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    with socket.socket(family, socket.SOCK_STREAM) as sock:
        try:
            sock.bind((host, port))
            return True
        except OSError:
            return False


def _is_cue_studio_running(port: int, is_https: bool) -> bool:
    scheme = "https" if is_https else "http"
    url = f"{scheme}://127.0.0.1:{port}/api/health"
    ctx = ssl._create_unverified_context() if is_https else None
    try:
        with urllib.request.urlopen(url, timeout=0.6, context=ctx) as resp:
            if resp.status != 200:
                return False
            data = json.loads(resp.read().decode("utf-8"))
            return data.get("status") == "ok" and data.get("offline") is True
    except Exception:
        return False


def resolve_launch_port(
    host: str,
    requested_port: int,
    explicit_port: bool,
    is_https: bool = False,
) -> tuple[int, bool]:
    if _can_bind(host, requested_port):
        return requested_port, False
    if explicit_port:
        return requested_port, False
    if host in {"127.0.0.1", "localhost", "0.0.0.0"} and _is_cue_studio_running(requested_port, is_https):
        return requested_port, True
    for candidate in range(requested_port + 1, requested_port + 21):
        if _can_bind(host, candidate):
            return candidate, False
    return requested_port, False


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Offline Vietnamese teleprompter")
    parser.add_argument("--host", default=os.getenv("TELEPROMPTER_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=os.getenv("TELEPROMPTER_PORT", "8765"))
    parser.add_argument("--ssl-certfile", default=os.getenv("TELEPROMPTER_SSL_CERTFILE"))
    parser.add_argument("--ssl-keyfile", default=os.getenv("TELEPROMPTER_SSL_KEYFILE"))
    parser.add_argument("--no-browser", action="store_true",
                        default=os.getenv("TELEPROMPTER_NO_BROWSER") == "1")
    return parser.parse_args(argv)


def run_server(argv=None):
    argv_list = list(sys.argv[1:] if argv is None else argv)
    args = parse_args(argv_list)
    explicit_port = any(a == "--port" or a.startswith("--port=") for a in argv_list) or bool(
        os.getenv("TELEPROMPTER_PORT")
    )
    port, already_running = resolve_launch_port(
        args.host, args.port, explicit_port, bool(args.ssl_certfile)
    )
    host = "127.0.0.1" if args.host in {"0.0.0.0", "::"} else args.host
    if ":" in host:
        host = f"[{host}]"
    url = f"{'https' if args.ssl_certfile else 'http'}://{host}:{port}/"
    if already_running:
        logging.info("Cue Studio is already running at %s", url)
        if not args.no_browser:
            webbrowser.open(url)
        return
    use_colors = bool(sys.stderr and getattr(sys.stderr, "isatty", lambda: False)())
    uvicorn.run(
        app if args.no_browser else create_app(browser_url=url),
        host=args.host,
        port=port,
        ssl_certfile=args.ssl_certfile,
        ssl_keyfile=args.ssl_keyfile,
        use_colors=use_colors,
    )


app = create_app()

if __name__ == "__main__":
    run_server()
