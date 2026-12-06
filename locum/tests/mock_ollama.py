"""A stand-in for the Ollama server, for tests. It imitates the shape of the HTTP API
(/api/chat, /api/tags, /api/create ...) with scripted replies. It does not run a model."""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable, Dict, List


class MockOllama:
    def __init__(self, brain: Callable[[Dict[str, Any]], Dict[str, Any]], models: List[str]):
        self.brain = brain
        self.models = list(models)
        self.created: Dict[str, Dict[str, Any]] = {}
        self.requests: List[Dict[str, Any]] = []
        self.queue: List[Any] = []  # scripted JSON replies for structured-output requests
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _send(self, code: int, body: Any, lines: bool = False):
                payload = ("\n".join(json.dumps(b) for b in body) + "\n") if lines else json.dumps(body)
                data = payload.encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/x-ndjson" if lines else "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                if self.path == "/api/version":
                    return self._send(200, {"version": "0.0.0-mock"})
                if self.path == "/api/tags":
                    names = [m if ":" in m else m + ":latest" for m in owner.models]
                    return self._send(200, {"models": [{"name": n} for n in names]})
                if self.path == "/api/ps":
                    return self._send(200, {"models": [
                        {"name": n + ":latest", "size": 22_000_000_000, "size_vram": 22_000_000_000,
                         "context_length": c["parameters"].get("num_ctx")} for n, c in owner.created.items()]})
                return self._send(404, {"error": "not found"})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
                owner.requests.append({"path": self.path, "body": body})
                if self.path == "/api/create":
                    owner.created[body["model"]] = body
                    if body["model"] not in owner.models:
                        owner.models.append(body["model"])
                    return self._send(200, [{"status": "creating"}, {"status": "success"}], lines=True)
                if self.path == "/api/pull":
                    if body["model"].startswith("missing"):
                        return self._send(200, [{"status": "pulling manifest"},
                                                {"error": "pull model manifest: file does not exist"}], lines=True)
                    owner.models.append(body["model"])
                    return self._send(200, [{"status": "pulling manifest"},
                                            {"status": "downloading", "total": 100, "completed": 100},
                                            {"status": "success"}], lines=True)
                if self.path == "/api/show":
                    return self._send(200, {"details": {"parameter_size": "27B"}})
                if self.path == "/v1/messages":
                    size = len(json.dumps(body)) // 4
                    return self._send(200, {"id": "msg_mock", "type": "message", "role": "assistant",
                                            "model": body.get("model"), "stop_reason": "end_turn",
                                            "content": [{"type": "text", "text": "ready"}],
                                            "usage": {"input_tokens": size, "output_tokens": 1}})
                if self.path == "/api/chat" and not body.get("messages"):
                    unload = body.get("keep_alive") == 0
                    return self._send(200, {"model": body["model"], "done": True, "load_duration": 3_000_000_000,
                                            "done_reason": "unload" if unload else "load"})
                if self.path == "/api/chat":
                    if body.get("tools") and "notools" in body["model"]:
                        return self._send(400, {"error": "%s does not support tools" % body["model"]})
                    if body.get("think") is not None and "nothink" in body["model"]:
                        return self._send(400, {"error": '"%s" does not support thinking' % body["model"]})
                    if body.get("format") is not None:
                        scripted = owner.queue.pop(0) if owner.queue else {"action": "none"}
                        message = {"role": "assistant",
                                   "content": scripted if isinstance(scripted, str) else json.dumps(scripted)}
                    else:
                        message = dict({"role": "assistant", "content": ""}, **owner.brain(body))
                    size = sum(len(str(m.get("content", ""))) for m in body["messages"]) // 4
                    done = {"model": body["model"], "message": message, "done": True,
                            "prompt_eval_count": 50, "prompt_eval_duration": 250_000_000,
                            "eval_count": 40, "eval_duration": 2_000_000_000}
                    if size > 1000:  # a long prompt: 200 tokens a second, so tests can check the sums
                        done.update(prompt_eval_count=size, prompt_eval_duration=size * 5_000_000)
                    if body.get("stream") and message.get("tool_calls"):
                        parts = [{"message": message, "done": False},
                                 dict(done, message={"role": "assistant", "content": ""})]
                        return self._send(200, parts, lines=True)
                    if body.get("stream"):
                        text = message.get("content", "")
                        half = len(text) // 2
                        parts = [{"message": {"role": "assistant", "content": text[:half]}, "done": False},
                                 {"message": {"role": "assistant", "content": text[half:]}, "done": False},
                                 dict(done, message={"role": "assistant", "content": ""})]
                        return self._send(200, parts, lines=True)
                    return self._send(200, done)
                return self._send(404, {"error": "not found"})

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.host = "http://127.0.0.1:%d" % self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def start(self) -> "MockOllama":
        self.thread.start()
        return self

    def stop(self) -> None:
        self.server.shutdown()
        self.server.server_close()

    def chats(self) -> List[Dict[str, Any]]:
        return [r["body"] for r in self.requests if r["path"] == "/api/chat"]
