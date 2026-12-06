"""Measure what Claude Code sends before your first word.

A local model has to read every instruction and tool description Claude Code sends before it
can start writing, so the size of that opening request decides how long a new session takes
to start. Anthropic does not publish the size, and it changes between versions. This module
finds out for the version installed on this computer: it starts a stand-in server on this
machine, runs `claude` once against it with exactly the settings `./locum code` uses, and
records what arrives. No model is involved and nothing leaves the computer.
"""
from __future__ import annotations

import json
import subprocess
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, List

from . import launch
from .config import Kit

PROMPT = "Reply with the single word: ready"


def _events(model: str, text: str) -> bytes:
    """A complete streamed reply in the Anthropic message format."""
    steps = [
        ("message_start", {"type": "message_start", "message": {
            "id": "msg_probe", "type": "message", "role": "assistant", "model": model, "content": [],
            "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}}}),
        ("content_block_start", {"type": "content_block_start", "index": 0,
                                 "content_block": {"type": "text", "text": ""}}),
        ("content_block_delta", {"type": "content_block_delta", "index": 0,
                                 "delta": {"type": "text_delta", "text": text}}),
        ("content_block_stop", {"type": "content_block_stop", "index": 0}),
        ("message_delta", {"type": "message_delta", "delta": {"stop_reason": "end_turn", "stop_sequence": None},
                           "usage": {"output_tokens": 1}}),
        ("message_stop", {"type": "message_stop"}),
    ]
    return "".join("event: %s\ndata: %s\n\n" % (name, json.dumps(data)) for name, data in steps).encode("utf-8")


class Recorder:
    """A stand-in for the model server that writes down every request it receives."""

    def __init__(self):
        self.requests: List[Dict[str, Any]] = []
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _send(self, code: int, data: bytes, kind: str = "application/json"):
                self.send_response(code)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                owner.requests.append({"method": "GET", "path": self.path, "body": None})
                self._send(404, b'{"type":"error","error":{"type":"not_found_error","message":"probe"}}')

            def do_HEAD(self):
                owner.requests.append({"method": "HEAD", "path": self.path, "body": None})
                self._send(200, b"")

            def do_POST(self):
                raw = self.rfile.read(int(self.headers.get("Content-Length", 0)) or 0)
                try:
                    body = json.loads(raw or b"{}")
                except ValueError:
                    body = {}
                path = self.path.split("?")[0]
                owner.requests.append({"method": "POST", "path": path, "body": body, "bytes": len(raw)})
                if path.endswith("/count_tokens"):
                    return self._send(200, json.dumps({"input_tokens": len(raw) // 4}).encode("utf-8"))
                if path.endswith("/v1/messages"):
                    model = str(body.get("model", "probe"))
                    if body.get("stream"):
                        return self._send(200, _events(model, "ready"), "text/event-stream")
                    return self._send(200, json.dumps({
                        "id": "msg_probe", "type": "message", "role": "assistant", "model": model,
                        "content": [{"type": "text", "text": "ready"}], "stop_reason": "end_turn",
                        "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}}).encode("utf-8"))
                self._send(404, b'{"type":"error","error":{"type":"not_found_error","message":"probe"}}')

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.host = "http://127.0.0.1:%d" % self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self) -> "Recorder":
        self.thread.start()
        return self

    def __exit__(self, *exc) -> None:
        self.server.shutdown()
        self.server.server_close()


def _size(value: Any) -> int:
    if value is None:
        return 0
    return len(value) if isinstance(value, str) else len(json.dumps(value, ensure_ascii=False))


def describe(body: Dict[str, Any]) -> Dict[str, Any]:
    """Sizes, in characters, of the parts of one request."""
    tools = body.get("tools") or []
    system = body.get("system")
    system_text = system if isinstance(system, str) else "".join(
        part.get("text", "") for part in (system or []) if isinstance(part, dict))
    return {
        "system_chars": len(system_text),
        "tools_chars": _size(tools),
        "messages_chars": _size(body.get("messages")),
        "total_chars": len(system_text) + _size(tools) + _size(body.get("messages")),
        "tool_names": [t.get("name", "?") for t in tools],
        "tool_sizes": {t.get("name", "?"): _size(t) for t in tools},
    }


def measure(kit: Kit, mode: str, timeout: float = 180.0) -> Dict[str, Any]:
    """Run Claude Code once against the recorder. Returns the opening request and its sizes."""
    launch.sync_profile(kit)
    cmd = launch.command(kit, ["-p", PROMPT], mode)
    with Recorder() as recorder:
        env = launch.child_environment(kit, mode)
        env["ANTHROPIC_BASE_URL"] = recorder.host
        with tempfile.TemporaryDirectory() as empty_folder:
            try:
                done = subprocess.run(cmd, env=env, cwd=empty_folder, stdin=subprocess.DEVNULL,
                                      capture_output=True, text=True, timeout=timeout)
                output, code = (done.stdout + done.stderr).strip(), done.returncode
            except subprocess.TimeoutExpired:
                output, code = "timed out after %d s" % timeout, -1
        calls = [r for r in recorder.requests if r["method"] == "POST" and r["path"].endswith("/v1/messages")]
        others = sorted({"%s %s" % (r["method"], r["path"]) for r in recorder.requests
                         if not (r["method"] == "POST" and r["path"].endswith("/v1/messages"))})
    if not calls:
        return {"mode": mode, "ok": False, "exit_code": code, "output": output[-600:], "other_requests": others}
    main = max(calls, key=lambda r: r.get("bytes", 0))
    result = dict(describe(main["body"]), mode=mode, ok=True, exit_code=code, output=output[-200:],
                  model_calls=len(calls), other_requests=others, body=main["body"],
                  side_calls=[describe(c["body"])["total_chars"] for c in calls if c is not main])
    return result
