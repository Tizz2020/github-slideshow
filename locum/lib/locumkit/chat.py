"""A plain terminal chat with the assistant. No tools: for agent work use `locum code`."""
from __future__ import annotations

import sys

from . import friction
from .client import Ollama, OllamaError
from .compose import compose
from .config import Kit

HELP = """Commands:  /new  start a fresh conversation     /friction <note>  log something that went wrong
           /help                                  /exit"""


def run(kit: Kit, client: Ollama) -> int:
    name = kit.cfg["model_name"]
    if client.has_model(name):
        model, history = name, []
    else:
        # Not built yet: talk to the base model with the instructions supplied directly.
        model, history = kit.cfg["base_model"], [{"role": "system", "content": compose(kit)}]
        print("(`%s` has not been built; using %s with the current instructions.)" % (name, model))
    base = list(history)
    print("Chatting with %s. %s" % (model, "Type /help for commands."))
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
        history.append({"role": "user", "content": line})
        reply, thinking = [], False
        try:
            for chunk in client.chat_stream(model, history, options={"num_ctx": int(kit.cfg["num_ctx"])},
                                            keep_alive="30m"):
                message = chunk.get("message") or {}
                if message.get("thinking") and not thinking:
                    thinking = True
                    sys.stdout.write("(thinking...)\n")
                    sys.stdout.flush()
                if message.get("content"):
                    reply.append(message["content"])
                    sys.stdout.write(message["content"])
                    sys.stdout.flush()
        except OllamaError as exc:
            print("\n[error] %s" % exc)
            history.pop()
            continue
        except KeyboardInterrupt:
            print("\n(stopped)")
        print()
        history.append({"role": "assistant", "content": "".join(reply)})
