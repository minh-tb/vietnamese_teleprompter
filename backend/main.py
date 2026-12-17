"""FastAPI application and portable local launcher."""

import argparse
import asyncio
import json
import logging
import os
import threading
import webbrowser
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

import uvicorn
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .asr_engine import MODEL_DIR, StreamingASRSession, load_recognizer
from .script_store import SCRIPT_PATH, ScriptStore
from .vi_aligner import VietnameseAligner, token_payload, tokenize

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Text(BaseModel):
    text: str


class Script(Text):
    title: str


async def speech_socket(ws: WebSocket):
    origin = ws.headers.get("origin")
    if origin and urlsplit(origin).netloc != ws.headers.get("host"):
        await ws.close(code=1008)
        return
    await ws.accept()
    recognizer = ws.app.state.recognizer
    if recognizer is None:
        await ws.send_json({"type": "error", "message": "Model unavailable. Run setup.bat."})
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
                    msg = json.loads(packet["text"])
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
                except (KeyError, ValueError):
                    await ws.send_json({"type": "error", "message": "Invalid speech control"})
                    continue
                segment, text, rms, speech = session.segment_id, "", 0.0, False
                reply = {"ack": kind}
            await ws.send_json({"type": "alignment", **aligner.state(), **reply,
                                "rms": rms, "vad_speech": speech,
                                "segment_id": segment, "partial_text": text})
    except WebSocketDisconnect:
        pass


def create_app(script_path: Path = SCRIPT_PATH, browser_url=None):
    store = ScriptStore(script_path)

    @asynccontextmanager
    async def lifespan(app):
        store.list()
        try:
            app.state.recognizer = await asyncio.to_thread(load_recognizer)
        except (OSError, RuntimeError):
            logging.exception("Voice model could not load. Manual mode is still available.")
            app.state.recognizer = None
        if browser_url:
            threading.Timer(.6, webbrowser.open, args=(browser_url,)).start()
        yield
        app.state.recognizer = None

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.recognizer = None

    @app.get("/api/health")
    def health():
        return {"status": "ok", "offline": True, "model_dir": str(MODEL_DIR),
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
    app.mount("/", StaticFiles(directory=PROJECT_ROOT / "frontend", html=True, check_dir=False))
    return app


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Offline Vietnamese teleprompter")
    parser.add_argument("--host", default=os.getenv("TELEPROMPTER_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=os.getenv("TELEPROMPTER_PORT", "8765"))
    parser.add_argument("--ssl-certfile", default=os.getenv("TELEPROMPTER_SSL_CERTFILE"))
    parser.add_argument("--ssl-keyfile", default=os.getenv("TELEPROMPTER_SSL_KEYFILE"))
    parser.add_argument("--no-browser", action="store_true",
                        default=os.getenv("TELEPROMPTER_NO_BROWSER") == "1")
    return parser.parse_args(argv)


app = create_app()

if __name__ == "__main__":
    args = parse_args()
    host = "127.0.0.1" if args.host in {"0.0.0.0", "::"} else args.host
    if ":" in host:
        host = f"[{host}]"
    url = f"{'https' if args.ssl_certfile else 'http'}://{host}:{args.port}/"
    uvicorn.run(app if args.no_browser else create_app(browser_url=url),
                host=args.host, port=args.port, ssl_certfile=args.ssl_certfile,
                ssl_keyfile=args.ssl_keyfile)
