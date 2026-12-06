"""Start Claude Code against the local model.

Claude Code talks to whatever ANTHROPIC_BASE_URL points at, and Ollama speaks the same
message format, so the Claude Code interface can be driven by a local model. Anthropic
documents the gateway mechanism but does not support using it with non-Claude models;
expect rough edges. Everything here runs in its own profile directory, so your normal
Claude Code login and settings are not touched.

Two modes:

lean (default)  Claude Code's own long instructions are replaced by the kit's short ones,
                the tool list is cut to the essentials, and features that make extra model
                calls in the background are switched off. A laptop has to read everything
                Claude Code sends before it can write a word, so this is the mode that
                keeps the wait down.
full            Claude Code's own instructions and full tool list, with the kit's rules
                appended. Closer to the cloud experience; several times more to read.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path
from typing import Any, Dict, List

from .compose import compose, write_build
from .config import Kit

PROFILE_DIR = Path.home() / ".locum" / "claude"
MODES = ("lean", "full")

AGENT_NOTES = """
## Working as an agent

You are running inside Claude Code on the user's own computer and you have tools.

- Work in small steps. Call one tool, wait for its result, then decide the next step.
- To see what is in a file or folder use Read, Glob or Grep. Use Bash to run commands, not to read files.
- Read a file before you change it. Edit changes part of a file; Write replaces all of it.
- If a tool fails, read the error and try once more with the problem fixed. If it fails again, stop and tell the user what happened.
- Never say you ran, read or checked something unless a tool result in this conversation shows it.
- For references, use the PubMed tools when they are offered: search to find papers, fetch to read an abstract, check_citation to confirm a PMID or DOI. If they fail or are missing, say the reference is unchecked.
- If a task matches one of your skills, use the skill.
- When you finish, say what you did, what you did not do, and what is still unchecked.
"""


def mode_of(kit: Kit, full: bool = False) -> str:
    if full:
        return "full"
    mode = str(kit.cfg.get("agent", {}).get("mode", "lean"))
    return mode if mode in MODES else "lean"


def environment(kit: Kit, mode: str = "lean") -> Dict[str, str]:
    agent = kit.cfg.get("agent", {})
    name = agent.get("model") or kit.cfg["model_name"]
    ctx = int(kit.cfg["num_ctx"])
    env = {
        # Where to send requests, and a placeholder token (Ollama ignores it).
        "ANTHROPIC_BASE_URL": agent.get("host") or kit.cfg["ollama_host"],
        "ANTHROPIC_AUTH_TOKEN": "ollama",
        # Every model role points at the local model, so nothing asks for a cloud model.
        "ANTHROPIC_MODEL": name,
        "ANTHROPIC_DEFAULT_OPUS_MODEL": name,
        "ANTHROPIC_DEFAULT_SONNET_MODEL": name,
        "ANTHROPIC_DEFAULT_HAIKU_MODEL": name,
        "CLAUDE_CODE_SUBAGENT_MODEL": name,
        # Tell Claude Code the real size of the context window so it compacts in time.
        "CLAUDE_CODE_MAX_CONTEXT_TOKENS": str(ctx),
        "CLAUDE_AUTOCOMPACT_PCT_OVERRIDE": "75",
        "CLAUDE_CODE_MAX_OUTPUT_TOKENS": "8192",
        # Keep the start of the prompt identical between turns so the server can reuse its cache.
        "CLAUDE_CODE_ATTRIBUTION_HEADER": "0",
        # Drop request fields a non-Anthropic server may reject.
        "CLAUDE_CODE_DISABLE_EXPERIMENTAL_BETAS": "1",
        # No telemetry, error reports, update checks or release-note fetches.
        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
        # One local model can do one thing at a time: no side requests for a window title
        # or for suggested next prompts.
        "CLAUDE_CODE_DISABLE_TERMINAL_TITLE": "1",
        "CLAUDE_CODE_ENABLE_PROMPT_SUGGESTION": "false",
        # A separate profile: own settings, history and skills.
        "CLAUDE_CONFIG_DIR": str(PROFILE_DIR),
    }
    if mode == "lean":
        env.update({
            # Each of these removes instructions or tools the local model would otherwise
            # have to read at the start of every session.
            "CLAUDE_CODE_DISABLE_GIT_INSTRUCTIONS": "1",
            "CLAUDE_CODE_DISABLE_BUNDLED_SKILLS": "1",
            "CLAUDE_CODE_DISABLE_WORKFLOWS": "1",
            "CLAUDE_CODE_DISABLE_EXPLORE_PLAN_AGENTS": "1",
            "CLAUDE_CODE_DISABLE_CRON": "1",
            "CLAUDE_CODE_DISABLE_BACKGROUND_TASKS": "1",
            "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
        })
    return env


def write_agent_files(kit: Kit) -> Dict[str, Path]:
    """build/agent.md (the whole system prompt in lean mode) and build/mcp.json."""
    built = write_build(kit)
    agent = kit.build_dir / "agent.md"
    # No date here: Claude Code supplies it, and a prompt that never changes can be cached.
    agent.write_text(compose(kit).rstrip() + "\n" + AGENT_NOTES, encoding="utf-8")
    built["agent"] = agent
    servers: Dict[str, Any] = {}
    if kit.cfg.get("pubmed", {}).get("enabled", True):
        servers["pubmed"] = {"command": sys.executable or "python3",
                             "args": [str(kit.root / "locum"), "pubmed-mcp"]}
    mcp = kit.build_dir / "mcp.json"
    mcp.write_text(json.dumps({"mcpServers": servers}, indent=2) + "\n", encoding="utf-8")
    built["mcp"] = mcp
    return built


def sync_profile(kit: Kit) -> List[str]:
    """Create the separate profile, keep its settings in step, and copy the kit's skills in."""
    PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    path = PROFILE_DIR / "settings.json"
    settings: Dict[str, Any] = {}
    if path.exists():
        try:
            settings = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            settings = {}
    before = json.dumps(settings, sort_keys=True)
    # Stops the web-fetch tool asking api.anthropic.com about each domain first.
    settings.setdefault("skipWebFetchPreflight", True)
    # No model call to write a recap when you come back to the terminal.
    settings.setdefault("awaySummaryEnabled", False)
    # Ask before edits and commands. Newer Claude Code versions default to an "auto" mode in
    # which a model judges each action; a small local model is not a safe judge of that.
    settings.setdefault("permissions", {}).setdefault("defaultMode", "default")
    allow = settings["permissions"].setdefault("allow", [])
    if "mcp__pubmed__*" not in allow:
        allow.append("mcp__pubmed__*")  # read-only look-ups need no prompt each time
    if json.dumps(settings, sort_keys=True) != before:
        path.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")
    copied = []
    target = PROFILE_DIR / "skills"
    target.mkdir(exist_ok=True)
    if kit.skills_dir.is_dir():
        for skill in sorted(p for p in kit.skills_dir.iterdir() if (p / "SKILL.md").exists()):
            shutil.copytree(str(skill), str(target / skill.name), dirs_exist_ok=True)
            copied.append(skill.name)
    return copied


def command(kit: Kit, extra: List[str], mode: str = "lean") -> List[str]:
    built = write_agent_files(kit)
    agent = kit.cfg.get("agent", {})
    extra = list(extra)[1:] if list(extra)[:1] == ["--"] else list(extra)
    # --mcp-config accepts several files, so it must not be the last option before a prompt:
    # it goes first, and single-value options follow it.
    cmd = ["claude", "--mcp-config", str(built["mcp"])]
    if mode == "lean":
        cmd += ["--strict-mcp-config",
                "--tools", str(agent.get("tools") or "Read,Edit,Write,Bash,Glob,Grep,Skill"),
                "--system-prompt-file", str(built["agent"])]
    else:
        cmd += ["--append-system-prompt-file", str(built["system"])]
    cmd += ["--model", agent.get("model") or kit.cfg["model_name"]]
    return cmd + extra


def child_environment(kit: Kit, mode: str) -> Dict[str, str]:
    full_env = dict(os.environ)
    full_env.pop("ANTHROPIC_API_KEY", None)  # never send a real key to a local server
    full_env.update(environment(kit, mode))
    return full_env


def run(kit: Kit, extra: List[str], show_only: bool = False, full: bool = False) -> int:
    mode = mode_of(kit, full)
    env = environment(kit, mode)
    cmd = command(kit, extra, mode)
    if show_only:
        print("# mode: %s" % mode)
        for key in sorted(env):
            print("export %s=%s" % (key, json.dumps(env[key])))
        print("unset ANTHROPIC_API_KEY")
        print(" ".join(json.dumps(part) if " " in part else part for part in cmd))
        return 0
    if not shutil.which("claude"):
        print("Claude Code is not installed (no `claude` command found).\n"
              "Install it from https://code.claude.com/docs and run `./locum code` again,\n"
              "or use `./locum chat` or the Ollama app in the meantime.")
        return 1
    skills = sync_profile(kit)
    print("Starting Claude Code on the local model `%s` in %s mode (profile: %s; skills: %s)."
          % (env["ANTHROPIC_MODEL"], mode, PROFILE_DIR, ", ".join(skills) or "none"))
    wait = expected_wait(kit, mode)
    if wait:
        print(wait)
    os.execvpe(cmd[0], cmd, child_environment(kit, mode))
    return 0  # not reached


def expected_wait(kit: Kit, mode: str) -> str:
    """One line on how long the first reply should take, if `./locum bench` has measured it."""
    path = kit.journal / "bench.json"
    if not path.exists():
        return "Tip: `./locum bench` measures how long a new session takes to start on this Mac."
    try:
        seconds = json.loads(path.read_text(encoding="utf-8")).get("agent", {}).get(mode, {}).get("first_reply_s")
    except ValueError:
        return ""
    if seconds is None:
        return ""
    return ("Measured on this Mac: about %d seconds before the first reply of a new session; "
            "later turns are much quicker." % round(seconds))
