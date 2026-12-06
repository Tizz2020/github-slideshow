"""A small client for the Ollama HTTP API (http://localhost:11434 by default)."""
from __future__ import annotations

import json
import socket
import urllib.error
import urllib.request
from typing import Any, Dict, Iterator, List, Optional


class OllamaError(RuntimeError):
    pass


class Ollama:
    def __init__(self, host: str, timeout: float = 900.0):
        self.host = host.rstrip("/")
        self.timeout = timeout

    # Transport ---------------------------------------------------------------
    def _open(self, path: str, payload: Optional[Dict[str, Any]], timeout: Optional[float]):
        data = None if payload is None else json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            self.host + path,
            data=data,
            headers={"Content-Type": "application/json"},
            method="GET" if payload is None else "POST",
        )
        try:
            return urllib.request.urlopen(req, timeout=timeout or self.timeout)
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", "replace")
            try:
                message = json.loads(body).get("error", body)
            except (ValueError, AttributeError):
                message = body
            raise OllamaError("Ollama returned HTTP %s for %s: %s" % (exc.code, path, message)) from None
        except (urllib.error.URLError, socket.timeout, ConnectionError, TimeoutError) as exc:
            raise OllamaError(
                "Cannot reach Ollama at %s (%s). Is the Ollama app running?" % (self.host, exc)
            ) from None

    def _json(self, path: str, payload: Optional[Dict[str, Any]] = None, timeout: Optional[float] = None) -> Dict[str, Any]:
        with self._open(path, payload, timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def _lines(self, path: str, payload: Dict[str, Any], timeout: Optional[float] = None) -> Iterator[Dict[str, Any]]:
        with self._open(path, payload, timeout) as resp:
            for raw in resp:
                raw = raw.strip()
                if not raw:
                    continue
                item = json.loads(raw.decode("utf-8"))
                if isinstance(item, dict) and item.get("error"):
                    raise OllamaError(str(item["error"]))
                yield item

    # Server ------------------------------------------------------------------
    def version(self) -> str:
        return str(self._json("/api/version", timeout=10).get("version", "unknown"))

    def models(self) -> List[str]:
        return [m.get("name", "") for m in self._json("/api/tags", timeout=30).get("models", [])]

    def has_model(self, name: str) -> bool:
        wanted = name if ":" in name else name + ":latest"
        return any(m == wanted for m in self.models())

    def show(self, name: str) -> Dict[str, Any]:
        return self._json("/api/show", {"model": name}, timeout=30)

    def running(self) -> List[Dict[str, Any]]:
        return self._json("/api/ps", timeout=30).get("models", [])

    def pull(self, name: str) -> Iterator[Dict[str, Any]]:
        return self._lines("/api/pull", {"model": name, "stream": True}, timeout=None)

    def create(self, name: str, base: str, system: str, parameters: Dict[str, Any]) -> None:
        payload = {"model": name, "from": base, "system": system, "parameters": parameters, "stream": True}
        for _ in self._lines("/api/create", payload, timeout=600):
            pass

    # Loading -----------------------------------------------------------------
    def load(self, model: str, keep_alive: Any = "30m", options: Optional[Dict[str, Any]] = None,
             timeout: Optional[float] = None) -> Dict[str, Any]:
        """Load a model into memory without asking it anything."""
        return self._json("/api/chat", self._chat_payload(model, [], options, None, None, None, keep_alive, False),
                          timeout)

    def unload(self, model: str) -> None:
        try:
            self._json("/api/chat", {"model": model, "messages": [], "keep_alive": 0, "stream": False}, 60)
        except OllamaError:
            pass

    def messages(self, body: Dict[str, Any], timeout: Optional[float] = None) -> Dict[str, Any]:
        """One request in the Anthropic message format, which is what Claude Code sends."""
        return self._json("/v1/messages", body, timeout)

    # Chat --------------------------------------------------------------------
    def _chat_payload(self, model, messages, options, tools, fmt, think, keep_alive, stream):
        payload: Dict[str, Any] = {"model": model, "messages": messages, "stream": stream}
        if options:
            payload["options"] = options
        if tools:
            payload["tools"] = tools
        if fmt is not None:
            payload["format"] = fmt
        if think is not None:
            payload["think"] = think
        if keep_alive is not None:
            payload["keep_alive"] = keep_alive
        return payload

    def chat(
        self,
        model: str,
        messages: List[Dict[str, Any]],
        options: Optional[Dict[str, Any]] = None,
        tools: Optional[List[Dict[str, Any]]] = None,
        fmt: Any = None,
        think: Optional[bool] = None,
        keep_alive: Optional[str] = None,
        timeout: Optional[float] = None,
    ) -> Dict[str, Any]:
        """One complete reply. Returns the raw Ollama response dictionary."""
        payload = self._chat_payload(model, messages, options, tools, fmt, think, keep_alive, False)
        try:
            return self._json("/api/chat", payload, timeout)
        except OllamaError as exc:
            # A model without a thinking mode rejects the `think` field; retry without it.
            if think is not None and "think" in str(exc).lower():
                payload.pop("think", None)
                return self._json("/api/chat", payload, timeout)
            raise

    def chat_stream(
        self,
        model: str,
        messages: List[Dict[str, Any]],
        options: Optional[Dict[str, Any]] = None,
        think: Optional[bool] = None,
        keep_alive: Optional[str] = None,
        tools: Optional[List[Dict[str, Any]]] = None,
    ) -> Iterator[Dict[str, Any]]:
        payload = self._chat_payload(model, messages, options, tools, None, think, keep_alive, True)
        return self._lines("/api/chat", payload, timeout=None)


def reply_text(response: Dict[str, Any]) -> str:
    return str((response.get("message") or {}).get("content") or "")


def reply_tool_calls(response: Dict[str, Any]) -> List[Dict[str, Any]]:
    return list((response.get("message") or {}).get("tool_calls") or [])


def speeds(response: Dict[str, Any]) -> Dict[str, float]:
    """Tokens per second for reading the prompt and for writing the reply."""
    out: Dict[str, float] = {}
    if response.get("prompt_eval_duration") and response.get("prompt_eval_count"):
        out["prompt_tok_s"] = response["prompt_eval_count"] / (response["prompt_eval_duration"] / 1e9)
    if response.get("eval_duration") and response.get("eval_count"):
        out["reply_tok_s"] = response["eval_count"] / (response["eval_duration"] / 1e9)
    return out
