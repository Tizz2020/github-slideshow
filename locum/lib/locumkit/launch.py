"""Start Claude Code against the local model.

Claude Code talks to whatever ANTHROPIC_BASE_URL points at, and Ollama speaks the same
message format, so the Claude Code interface can be driven by a local model. Anthropic
documents the gateway mechanism but does not support using it with non-Claude models;
expect rough edges. Everything here runs in its own profile directory, so your normal
Claude Code login and settings are not touched.
"""
from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from typing import Dict, List

from .compose import write_build
from .config import Kit

PROFILE_DIR = Path.home() / ".locum" / "claude"


def environment(kit: Kit) -> Dict[str, str]:
    name = kit.cfg["model_name"]
    ctx = int(kit.cfg["num_ctx"])
    return {
        # Where to send requests, and a placeholder token (Ollama ignores it).
        "ANTHROPIC_BASE_URL": kit.cfg["ollama_host"],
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
        # Keep the start of the prompt identical between turns so Ollama can reuse its cache.
        "CLAUDE_CODE_ATTRIBUTION_HEADER": "0",
        # Drop request fields a non-Anthropic server may reject.
        "CLAUDE_CODE_DISABLE_EXPERIMENTAL_BETAS": "1",
        # No telemetry, error reports, update checks or release-note fetches.
        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
        # A separate profile: own settings, history and skills.
        "CLAUDE_CONFIG_DIR": str(PROFILE_DIR),
    }


def sync_profile(kit: Kit) -> List[str]:
    """Create the separate profile and copy the kit's skills into it."""
    PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    settings = PROFILE_DIR / "settings.json"
    if not settings.exists():
        # Stops the web-fetch tool asking api.anthropic.com about each domain first.
        settings.write_text(json.dumps({"skipWebFetchPreflight": True}, indent=2) + "\n", encoding="utf-8")
    copied = []
    target = PROFILE_DIR / "skills"
    target.mkdir(exist_ok=True)
    if kit.skills_dir.is_dir():
        for skill in sorted(p for p in kit.skills_dir.iterdir() if (p / "SKILL.md").exists()):
            shutil.copytree(str(skill), str(target / skill.name), dirs_exist_ok=True)
            copied.append(skill.name)
    return copied


def command(kit: Kit, extra: List[str]) -> List[str]:
    built = write_build(kit)
    extra = list(extra)[1:] if list(extra)[:1] == ["--"] else list(extra)
    return ["claude", "--model", kit.cfg["model_name"],
            "--append-system-prompt-file", str(built["system"])] + list(extra)


def run(kit: Kit, extra: List[str], show_only: bool = False) -> int:
    env = environment(kit)
    cmd = command(kit, extra)
    if show_only:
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
    print("Starting Claude Code on the local model `%s` (profile: %s; skills: %s)."
          % (kit.cfg["model_name"], PROFILE_DIR, ", ".join(skills) or "none"))
    full_env = dict(os.environ)
    full_env.pop("ANTHROPIC_API_KEY", None)  # never send a real key to a local server
    full_env.update(env)
    os.execvpe(cmd[0], cmd, full_env)
    return 0  # not reached
