import json
import re
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from backend.main import create_app, parse_args

PROJECT_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    path = tmp_path_factory.mktemp("library") / "data" / "scripts.json"
    with TestClient(create_app(path)) as test_client:
        yield test_client
    assert len(json.loads(path.read_text(encoding="utf-8"))) == 1


def test_health_static_and_tokenization(client):
    health = client.get("/api/health").json()
    assert health["offline"] and health["model_loaded"] and health["status"] == "ok"
    assert Path(health["model_dir"]).is_dir()
    assert client.get("/").status_code == 200
    pcm_res = client.get("/js/pcm-processor.js")
    assert "javascript" in pcm_res.headers["content-type"]
    assert pcm_res.headers.get("cache-control") == "no-cache"
    result = client.post("/api/tokenize", json={"text": "Đạt — 100%\n\nmục tiêu."}).json()
    assert [t["raw"] for t in result["tokens"]] == ["Đạt", "—", "100%", "mục", "tiêu."]
    assert result["stats"] == {"word_count": 4, "syllable_count": 7, "estimated_seconds_at_150wpm": 1.6}


def test_script_crud(client):
    base = "/api/scripts"
    demo, = client.get(base).json()
    assert all(s in demo["text"] for s in ("2026", "100%", "AI", "Content Marketing", "livestream", "\n\n"))
    data = {"title": "Tin sáng", "text": "Xin chào"}
    new = client.post(base, json=data).json()
    assert new["title"] == data["title"]
    url = base + "/" + new["id"]
    assert client.put(url, json={**data, "text": "Xin chào!"}).json()["text"] == "Xin chào!"
    assert any(s["text"] == "Xin chào!" for s in client.get(base).json())
    assert client.delete(url).is_success
    assert client.get(base).json() == [demo]
    assert client.put(url, json=data).status_code == 404
    assert client.delete(url).status_code == 404


def test_websocket_and_resets(client):
    with client.websocket_connect("/ws/speech") as ws:
        ws.send_json({"type": "init_script", "text": "Xin — chào mọi người"})
        ready = ws.receive_json()
        assert ready["type"] == "tokens_ready" and len(ready["tokens"]) == 5
        initial = ws.receive_json()
        assert initial["cursor_index"] == -1 and initial["active_index"] == 0
        segment = initial["segment_id"]
        ws.send_json({"type": "ping", "t0": 42})
        assert ws.receive_json() == {"type": "pong", "t0": 42}
        for message, cursor in [({"type": "seek_token", "index": 0}, 1),
                                ({"type": "pause"}, 1), ({"type": "reset"}, -1)]:
            ws.send_json(message)
            state = ws.receive_json()
            segment += 1
            assert state["segment_id"] == segment and state["cursor_index"] == cursor
            assert not state["on_script"]
        ws.send_bytes(bytes(1024))
        frame = ws.receive_json()
        assert frame["type"] == "alignment" and frame["segment_id"] == segment
        assert not frame["vad_speech"] and frame["rms"] == 0
        assert {"partial_text", "confidence", "speaking_rate_sps", "active_index"} <= frame.keys()


def test_cli_and_env(monkeypatch):
    monkeypatch.setenv("TELEPROMPTER_NO_BROWSER", "1")
    monkeypatch.setenv("TELEPROMPTER_PORT", "9876")
    assert parse_args([]).port == 9876 and parse_args([]).no_browser
    args = parse_args(["--host", "localhost", "--port", "8888", "--ssl-certfile", "cert",
                       "--ssl-keyfile", "key", "--no-browser"])
    assert (args.host, args.port, args.ssl_certfile, args.ssl_keyfile) == ("localhost", 8888, "cert", "key")


def test_offline_privacy_and_portability():
    frontend = PROJECT_ROOT / "frontend"
    assert (frontend / "index.html").is_file()
    files = [PROJECT_ROOT / name for name in ("start.bat", "setup.bat")]
    files.extend((PROJECT_ROOT / "backend").rglob("*.py"))
    for path in frontend.rglob("*"):
        if path.is_file():
            source = path.read_text(encoding="utf-8")
            assert not re.search(r"https?://|MediaRecorder|video\s*:\s*true", source, re.I), path
            if "getUserMedia(" in source:
                assert re.search(r"video\s*:\s*false", source), path
            files.append(path)
    for path in files:
        assert not re.search(r"(?i)(?:c:[\\/]+users[\\/]+|d:[\\/]+teleprompter)", path.read_text(encoding="utf-8")), path


def test_websocket_origin_and_malformed_controls(client):
    with pytest.raises(WebSocketDisconnect) as exc_info:
        with client.websocket_connect("/ws/speech", headers={"origin": "http://evil.example"}):
            pass
    assert exc_info.value.code == 1008

    with client.websocket_connect("/ws/speech", headers={"origin": "http://TESTSERVER"}) as ws:
        ws.send_text("{not-json")
        assert ws.receive_json() == {"type": "error", "message": "Invalid speech control"}
        ws.send_json([1, 2, 3])
        assert ws.receive_json() == {"type": "error", "message": "Invalid speech control"}
        ws.send_json({"type": "ping", "t0": 99})
        assert ws.receive_json() == {"type": "pong", "t0": 99}


def test_download_model_cli_standalone_help():
    res = subprocess.run(
        [sys.executable, str(PROJECT_ROOT / "scripts" / "download_model.py"), "--help"],
        cwd=str(PROJECT_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, res.stderr
    assert "--model-dir" in res.stdout
