"""A plain terminal chat with the assistant.

It has no file tools (for agent work use `locum code`), but when look-ups are switched on
it can search PubMed and check citations. It starts in a second or two because it sends
only the kit's own short instructions, so it is the quick route for a question.
"""
from __future__ import annotations

import sys

from . import friction, pubmed
from .client import Ollama, OllamaError
from .compose import compose
from .config import Kit

HELP = """Commands:  /new  start a fresh conversation     /friction <note>  log something that went wrong
           /help                                  /exit"""
MAX_TOOL_ROUNDS = 4


def _one_reply(client, model, history, options, tools):
    """Stream one reply. Returns (text, tool_calls)."""
    reply, calls, thinking = [], [], False
    for chunk in client.chat_stream(model, history, options=options, keep_alive="30m", tools=tools):
        message = chunk.get("message") or {}
        if message.get("thinking") and not thinking:
            thinking = True
            sys.stdout.write("(thinking...)\n")
            sys.stdout.flush()
        if message.get("content"):
            reply.append(message["content"])
            sys.stdout.write(message["content"])
            sys.stdout.flush()
        calls += message.get("tool_calls") or []
    return "".join(reply), calls


def _look_up(source: "pubmed.PubMed", call) -> str:
    function = call.get("function") or {}
    name = str(function.get("name", ""))
    print("\n(PubMed %s: %s)" % (name.replace("pubmed_", ""), " ".join(
        str(v) for v in (function.get("arguments") or {}).values())[:100]))
    try:
        return pubmed.call_tool(source, name.replace("pubmed_", "", 1), function.get("arguments"))
    except pubmed.PubMedError as exc:
        return str(exc)


def run(kit: Kit, client: Ollama, lookups: bool = True) -> int:
    name = kit.cfg["model_name"]
    if client.has_model(name):
        model, history = name, []
    else:
        # Not built yet: talk to the base model with the instructions supplied directly.
        model, history = kit.cfg["base_model"], [{"role": "system", "content": compose(kit)}]
        print("(`%s` has not been built; using %s with the current instructions.)" % (name, model))
    settings = kit.cfg.get("pubmed", {})
    tools = pubmed.ollama_tools() if lookups and settings.get("enabled", True) else None
    source = pubmed.PubMed(email=str(settings.get("email") or ""), api_key=str(settings.get("api_key") or ""))
    base = list(history)
    options = {"num_ctx": int(kit.cfg["num_ctx"])}
    print("Chatting with %s%s. Type /help for commands."
          % (model, " (PubMed look-ups on: search words leave this computer, so no patient details)"
             if tools else ""))
    while True:
        try:
            line = input("\nyou> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if not line:
            continue
        if line in ("/exit", "/quit"):
            return 0
        if line == "/help":
            print(HELP)
            continue
        if line == "/new":
            history = list(base)
            print("(new conversation)")
            continue
        if line.startswith("/friction"):
            note = line[len("/friction"):].strip()
            if note:
                print("(logged as %s)" % friction.add(kit, note, source="chat")["id"])
            else:
                print("Usage: /friction <one sentence about what went wrong>")
            continue
        mark = len(history)
        history.append({"role": "user", "content": line})
        try:
            for _round in range(MAX_TOOL_ROUNDS + 1):
                try:
                    text, calls = _one_reply(client, model, history, options,
                                             tools if _round < MAX_TOOL_ROUNDS else None)
                except OllamaError as exc:
                    if tools and "tool" in str(exc).lower():
                        print("(this model cannot use tools; look-ups are off for this chat)")
                        tools = None
                        text, calls = _one_reply(client, model, history, options, None)
                    else:
                        raise
                message = {"role": "assistant", "content": text}
                if calls:
                    message["tool_calls"] = calls
                history.append(message)
                if not calls:
                    break
                for call in calls:
                    history.append({"role": "tool", "content": _look_up(source, call),
                                    "tool_name": str((call.get("function") or {}).get("name", ""))})
        except OllamaError as exc:
            print("\n[error] %s" % exc)
            del history[mark:]
            continue
        except KeyboardInterrupt:
            print("\n(stopped)")
        print()
