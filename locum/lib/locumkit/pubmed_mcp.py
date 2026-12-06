"""A small MCP server that offers the PubMed look-ups to Claude Code (or any MCP client).

It speaks JSON-RPC over standard input and output, one message per line, which is the
"stdio" transport of the Model Context Protocol. `./locum code` registers it for you.

It implements the handshake used by protocol revisions up to 2025-11-25. The 2026-07-28
revision replaced that handshake with `server/discover`; this server answers that with
"method not found", which is the signal for a client to fall back to the earlier
handshake. Nothing is ever written to standard output except protocol messages.
"""
from __future__ import annotations

import json
import os
import sys
from typing import Any, Dict, IO, Optional

from . import __version__
from .pubmed import PubMed, PubMedError, TOOLS, call_tool

PROTOCOLS = ["2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05"]
SERVER_NAME = "pubmed"

INSTRUCTIONS = (
    "PubMed look-ups. Use `search` to find papers, `fetch` to read an abstract, and `check_citation` "
    "to confirm that a PMID or DOI is real before presenting it. Identifiers returned by these tools "
    "may be quoted exactly; never write one from memory. The search words leave this computer, so "
    "never include anything that could identify a patient.")


def _tool_list():
    return [{"name": t["name"], "description": t["description"], "inputSchema": t["schema"],
             "annotations": {"readOnlyHint": True, "openWorldHint": True}} for t in TOOLS]


class Server:
    def __init__(self, client: PubMed):
        self.client = client

    # One request in, one response out (or None for a notification) ----------------------
    def handle(self, message: Any) -> Optional[Dict[str, Any]]:
        if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
            return _error(None, -32600, "Invalid request")
        method, ident = message.get("method"), message.get("id")
        if method is None:
            return None  # a response to something we never asked; ignore it
        if ident is None:
            return None  # a notification (for example notifications/initialized)
        params = message.get("params") if isinstance(message.get("params"), dict) else {}
        if method == "initialize":
            asked = str(params.get("protocolVersion", ""))
            return _result(ident, {
                "protocolVersion": asked if asked in PROTOCOLS else PROTOCOLS[0],
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "locum-pubmed", "title": "PubMed look-ups (Locum)",
                               "version": __version__},
                "instructions": INSTRUCTIONS,
            })
        if method == "ping":
            return _result(ident, {})
        if method == "tools/list":
            return _result(ident, {"tools": _tool_list()})
        if method == "tools/call":
            name = str(params.get("name", ""))
            if name not in {t["name"] for t in TOOLS}:
                return _error(ident, -32602, "Unknown tool: %s" % name)
            try:
                text, failed = call_tool(self.client, name, params.get("arguments")), False
            except PubMedError as exc:
                text, failed = str(exc), True
            except Exception as exc:  # never let one bad reply take the server down
                text, failed = "The look-up failed unexpectedly (%s). Treat the reference as unchecked." % exc, True
            return _result(ident, {"content": [{"type": "text", "text": text}], "isError": failed})
        return _error(ident, -32601, "Method not found: %s" % method)

    def serve(self, source: IO[str], sink: IO[str]) -> int:
        log = os.environ.get("LOCUM_MCP_LOG")  # set to a file path to record the conversation
        for line in source:
            line = line.strip()
            if not line:
                continue
            if log:
                with open(log, "a", encoding="utf-8") as fh:
                    fh.write(line[:2000] + "\n")
            try:
                message = json.loads(line)
            except ValueError:
                reply: Any = _error(None, -32700, "Parse error")
            else:
                if isinstance(message, list):  # a batch, allowed by one older revision
                    reply = [r for r in (self.handle(m) for m in message) if r is not None] or None
                else:
                    reply = self.handle(message)
            if reply is not None:
                sink.write(json.dumps(reply, ensure_ascii=False) + "\n")
                sink.flush()
        return 0


def _result(ident: Any, result: Dict[str, Any]) -> Dict[str, Any]:
    # `resultType` is required by the 2026-07-28 revision and ignored by earlier clients.
    return {"jsonrpc": "2.0", "id": ident, "result": dict(result, resultType="complete")}


def _error(ident: Any, code: int, text: str) -> Dict[str, Any]:
    return {"jsonrpc": "2.0", "id": ident, "error": {"code": code, "message": text}}


def main(kit) -> int:
    settings = kit.cfg.get("pubmed", {})
    client = PubMed(email=str(settings.get("email", "") or ""), api_key=str(settings.get("api_key", "") or ""))
    return Server(client).serve(sys.stdin, sys.stdout)
