"""Measure how fast the assistant is on this computer, and what that means in seconds.

Three numbers decide how a local model feels:

  loading   how long the model takes to come off the disk into memory (once, then it stays)
  reading   tokens per second while it reads what it has been sent
  writing   tokens per second while it writes the reply

For chat, writing speed is what you notice. For Claude Code, reading speed matters more,
because Claude Code sends thousands of tokens of its own instructions before your first
word. This module measures all three, then (if Claude Code is installed) captures what
Claude Code really sends and times the model on exactly that.
"""
from __future__ import annotations

import datetime as _dt
import json
import shutil
import time
import uuid
from typing import Any, Callable, Dict, Optional

from . import launch, probe
from .client import Ollama, OllamaError, speeds
from .config import Kit

SENTENCES = [
    "The clinic list is reviewed each morning before the first appointment.",
    "A change to the protocol needs a date, a version number and a named reviewer.",
    "Counts without denominators cannot be compared between units.",
    "The pharmacy checks each prescription against the current formulary.",
    "Follow-up bloods are taken at two weeks and again at three months.",
    "The audit covered every referral received between April and September.",
    "Staff rotas are published six weeks ahead and amended on Fridays.",
    "An absolute risk reduction is more useful to a patient than a relative one.",
    "The business case sets out three options, including doing nothing.",
    "Letters to patients should use short sentences and everyday words.",
    "The registry records cause of graft loss using standard codes.",
    "Each recommendation is graded by the strength of the evidence behind it.",
]


def filler(tokens: int) -> str:
    """Roughly `tokens` tokens of ordinary prose that no cache has seen before."""
    lines = ["Reference notes %s." % uuid.uuid4().hex]
    size, index = len(lines[0]), 0
    while size < tokens * 4:
        line = "%d. %s" % (index + 1, SENTENCES[index % len(SENTENCES)])
        lines.append(line)
        size += len(line) + 1
        index += 1
    return "\n".join(lines)


def _seconds(nanoseconds: Any) -> float:
    return float(nanoseconds or 0) / 1e9


def core(client: Ollama, model: str, tokens: int, options: Dict[str, Any], say: Callable[[str], None]) -> Dict[str, Any]:
    out: Dict[str, Any] = {"model": model}
    say("1/4 Loading the model from disk (it is unloaded first, so this is the worst case)...")
    client.unload(model)
    started = time.time()
    client.load(model, keep_alive="30m", options=options, timeout=900)
    out["load_s"] = round(time.time() - started, 1)
    say("    %.0f s" % out["load_s"])

    say("2/4 Reading about %d tokens it has never seen..." % tokens)
    history = [{"role": "user", "content": filler(tokens) + "\n\nReply with the single word: ready"}]
    opts = dict(options, num_predict=8, temperature=0)
    started = time.time()
    first = client.chat(model, history, options=opts, think=False, keep_alive="30m", timeout=1800)
    out["read_wall_s"] = round(time.time() - started, 1)
    out["read_tokens"] = int(first.get("prompt_eval_count") or 0)
    rate = speeds(first)
    out["read_tok_s"] = round(rate.get("prompt_tok_s", 0.0), 1)
    say("    %d tokens in %.0f s: %.0f tokens a second" % (out["read_tokens"], out["read_wall_s"], out["read_tok_s"]))

    say("3/4 The same conversation again, to see whether what was read is remembered...")
    history += [{"role": "assistant", "content": "ready"},
                {"role": "user", "content": "Reply with the single word: again"}]
    started = time.time()
    client.chat(model, history, options=opts, think=False, keep_alive="30m", timeout=1800)
    out["reread_wall_s"] = round(time.time() - started, 1)
    out["cache_works"] = out["reread_wall_s"] < 0.35 * max(out["read_wall_s"], 0.1)
    say("    %.0f s%s" % (out["reread_wall_s"], " (remembered: later turns only read what is new)"
                          if out["cache_works"] else " (NOT remembered: every turn re-reads everything)"))

    say("4/4 Writing about 200 words...")
    reply = client.chat(model, [{"role": "user", "content": "In about 200 words, explain what a number "
                                 "needed to treat is and one way it can mislead."}],
                        options=dict(options, num_predict=300, temperature=0), think=False,
                        keep_alive="30m", timeout=1800)
    out["write_tok_s"] = round(speeds(reply).get("reply_tok_s", 0.0), 1)
    out["write_tokens"] = int(reply.get("eval_count") or 0)
    say("    %.1f tokens a second (about %.0f words a minute)" % (out["write_tok_s"], out["write_tok_s"] * 45))
    return out


def agent(kit: Kit, client: Ollama, model: str, read_tok_s: float, replay_full: bool,
          say: Callable[[str], None]) -> Dict[str, Any]:
    """What a new Claude Code session costs, from what Claude Code really sends."""
    out: Dict[str, Any] = {}
    if not shutil.which("claude"):
        say("Claude Code is not installed, so its start-up was not measured.")
        return out
    chars_per_token = 4.0
    for mode in launch.MODES:
        say("Capturing what Claude Code sends at the start of a session (%s mode)..." % mode)
        seen = probe.measure(kit, mode)
        if not seen.get("ok"):
            say("    could not capture it: %s" % (seen.get("output") or "no request arrived")[:200])
            continue
        row: Dict[str, Any] = {"chars": seen["total_chars"], "tools": len(seen["tool_names"]),
                               "system_chars": seen["system_chars"], "tools_chars": seen["tools_chars"]}
        if mode == "lean" or replay_full:
            body = dict(seen["body"], model=model, stream=False, max_tokens=16)
            body.pop("metadata", None)
            try:
                started = time.time()
                answer = client.messages(body, timeout=3600)
                row["first_reply_s"] = round(time.time() - started, 1)
                row["tokens"] = int((answer.get("usage") or {}).get("input_tokens") or 0)
                row["measured"] = True
                if row["tokens"]:
                    chars_per_token = seen["total_chars"] / float(row["tokens"])
                started = time.time()
                client.messages(body, timeout=3600)
                row["repeat_s"] = round(time.time() - started, 1)
            except OllamaError as exc:
                row["replay_error"] = str(exc)[:300]
        if "first_reply_s" not in row:
            row["tokens"] = int(seen["total_chars"] / chars_per_token)
            row["first_reply_s"] = round(row["tokens"] / read_tok_s, 1) if read_tok_s else None
            row["measured"] = False
        out[mode] = row
        say("    %d tools, about %d tokens: %s s before the first reply (%s)"
            % (row["tools"], row["tokens"], "%.0f" % row["first_reply_s"] if row["first_reply_s"] is not None else "?",
               "timed" if row["measured"] else "worked out from the reading speed"))
        if row.get("replay_error"):
            say("    NOTE: the model server refused the request Claude Code sent: %s" % row["replay_error"])
    return out


def verdict(result: Dict[str, Any]) -> str:
    lines = ["", "What this means on this computer"]
    write, read = result.get("write_tok_s") or 0, result.get("read_tok_s") or 0
    if write:
        lines.append("  A 300-word answer takes about %d s to write." % round(400 / write))
    if not result.get("cache_works", True):
        lines.append("  WARNING: the server did not reuse what it had read. Agent sessions will be slow on "
                     "every turn. Check that nothing else is using Ollama and that only one model is loaded.")
    agent_rows = result.get("agent") or {}
    for mode in launch.MODES:
        row = agent_rows.get(mode)
        if row and row.get("first_reply_s") is not None:
            lines.append("  Claude Code, %s mode: about %d s before the first reply of a new session%s."
                         % (mode, round(row["first_reply_s"]),
                            "; about %d s when repeated" % round(row["repeat_s"])
                            if row.get("repeat_s") is not None else ""))
    lean, full = agent_rows.get("lean", {}), agent_rows.get("full", {})
    if lean.get("first_reply_s") is not None and full.get("first_reply_s") is not None:
        if full["first_reply_s"] > 60:
            lines.append("  Full mode costs over a minute at the start of each session. Stay with lean mode "
                         "(the default) unless you need the extra tools.")
        if lean["first_reply_s"] > 60:
            lines.append("  Even lean mode is slow to start here. For quick questions use `./locum chat` or "
                         "the Ollama app, and keep Claude Code for longer jobs.")
    if write and write < 8:
        lines.append("  Writing is under 8 tokens a second, which feels slow. A smaller or mixture-of-experts "
                     "model would be faster at some cost in quality: see the comparison document.")
    if read and not agent_rows:
        for label, size in (("lean", 5500), ("full", 24000)):
            lines.append("  Claude Code, %s mode (about %d tokens, assumed): about %d s before the first reply."
                         % (label, size, round(size / read)))
    return "\n".join(lines)


def run(kit: Kit, client: Ollama, model: Optional[str] = None, tokens: int = 4000, with_agent: bool = True,
        replay_full: bool = False, say: Callable[[str], None] = print) -> Dict[str, Any]:
    own = model is None
    model = model or kit.cfg["model_name"]
    # The built assistant already has its context size; another model is given the same one.
    options = {} if own else {"num_ctx": int(kit.cfg["num_ctx"])}
    result = core(client, model, tokens, options, say)
    if with_agent and own:
        result["agent"] = agent(kit, client, model, result.get("read_tok_s") or 0.0, replay_full, say)
    result["when"] = _dt.datetime.now().isoformat(timespec="seconds")
    if own:
        (kit.journal / "bench.json").write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    return result
