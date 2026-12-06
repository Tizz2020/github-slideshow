"""Configuration: defaults, overlaid by locum.json, overlaid by environment variables."""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path
from typing import Any, Dict

DEFAULTS: Dict[str, Any] = {
    "ollama_host": "http://localhost:11434",
    # Name of the assistant model that `locum build` creates inside Ollama.
    "model_name": "locum",
    # The open-weight model it is built on. `locum pull` tries base_candidates in order
    # and records the first one that downloads.
    "base_model": "qwen3.8:27b-q4_K_M",
    "base_candidates": [
        "qwen3.8:27b-q4_K_M",
        "qwen3.8:27b",
        "qwen3.8",
        "gemma4:31b",
    ],
    # Context window baked into the assistant. Ollama's own default on a 48 GB Mac is 32k,
    # which is too small for an agent harness.
    "num_ctx": 65536,
    "eval": {
        "num_ctx": 16384,
        "temperature": 0,
        "seed": 7,
        "num_predict": 2000,
        # False: evals run without the model's thinking mode, which is several times faster.
        # Set to True (slower) or None (the model's own default) in locum.json to change this.
        "think": False,
        "timeout_s": 900,
    },
    "improve": {
        "max_lessons": 24,
        "max_lesson_chars": 400,
        "min_gain": 0.0,
        "max_regressions": 0,
        "proposer_model": None,
        "think": None,
        "remember_rejected": 8,
    },
    # Look-ups in PubMed. Only the search words leave the computer. `email` is optional: NCBI
    # likes automated clients to give one, but nothing is sent unless you fill it in.
    "pubmed": {"enabled": True, "email": "", "api_key": ""},
    # How `locum code` starts Claude Code. mode: "lean" (short instructions, few tools; much
    # less for the model to read) or "full". host/model: set these to drive Claude Code from
    # another local server that speaks the Anthropic message format, instead of Ollama.
    "agent": {
        "mode": "lean",
        "tools": "Read,Edit,Write,Bash,Glob,Grep,Skill",
        "host": None,
        "model": None,
    },
}


def _merge(base: Dict[str, Any], over: Dict[str, Any]) -> Dict[str, Any]:
    out = copy.deepcopy(base)
    for key, value in over.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


def normalise_host(host: str) -> str:
    host = host.strip().rstrip("/")
    if not host:
        return DEFAULTS["ollama_host"]
    if not host.startswith(("http://", "https://")):
        host = "http://" + host
    # "http://0.0.0.0" is a bind address, not somewhere to connect to.
    return host.replace("//0.0.0.0", "//127.0.0.1")


class Kit:
    """The kit directory and its settings."""

    def __init__(self, root: Path):
        self.root = Path(root).resolve()
        self.config_path = self.root / "locum.json"
        self.cfg = self._load()

    def _load(self) -> Dict[str, Any]:
        cfg = copy.deepcopy(DEFAULTS)
        if self.config_path.exists():
            with open(self.config_path, encoding="utf-8") as fh:
                cfg = _merge(cfg, json.load(fh))
        if os.environ.get("OLLAMA_HOST"):
            cfg["ollama_host"] = os.environ["OLLAMA_HOST"]
        if os.environ.get("LOCUM_BASE_MODEL"):
            cfg["base_model"] = os.environ["LOCUM_BASE_MODEL"]
        if os.environ.get("LOCUM_MODEL_NAME"):
            cfg["model_name"] = os.environ["LOCUM_MODEL_NAME"]
        cfg["ollama_host"] = normalise_host(cfg["ollama_host"])
        return cfg

    def save_setting(self, key: str, value: Any) -> None:
        """Persist one top-level setting to locum.json, leaving the rest of the file alone."""
        data: Dict[str, Any] = {}
        if self.config_path.exists():
            with open(self.config_path, encoding="utf-8") as fh:
                data = json.load(fh)
        data[key] = value
        with open(self.config_path, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2)
            fh.write("\n")
        self.cfg[key] = value

    # Paths -----------------------------------------------------------------
    @property
    def prompt_dir(self) -> Path:
        return self.root / "prompt"

    @property
    def constitution(self) -> Path:
        return self.prompt_dir / "constitution.md"

    @property
    def profile(self) -> Path:
        return self.prompt_dir / "profile.local.md"

    @property
    def lessons(self) -> Path:
        return self.prompt_dir / "lessons.json"

    @property
    def evals_dir(self) -> Path:
        return self.root / "evals"

    @property
    def journal(self) -> Path:
        path = self.root / "journal"
        path.mkdir(exist_ok=True)
        return path

    @property
    def build_dir(self) -> Path:
        path = self.root / "build"
        path.mkdir(exist_ok=True)
        return path

    @property
    def skills_dir(self) -> Path:
        return self.root / "skills"
