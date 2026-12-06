"""Friction log: where real work went wrong, and how that becomes a new test.

A friction note is one sentence about something the assistant got wrong or you had to
correct. `locum friction to-eval` asks the model to turn a note into an eval case, then
proves the case can tell a good answer from a bad one before you are asked to approve it.
New cases are what give the improvement loop something new to learn.
"""
from __future__ import annotations

import datetime as _dt
import json
import re
from typing import Any, Dict, List, Optional

from .checks import run_checks, validate_case
from .client import Ollama, OllamaError, reply_text
from .config import Kit

TEXT_CHECKS = ["contains_all", "contains_any", "regex_any", "regex_none", "opening_regex_any",
               "opening_regex_none", "uk_spelling", "no_invented_ids", "numbers_from_source",
               "max_words", "min_words", "readability_min"]

DRAFT_SCHEMA = {
    "type": "object",
    "properties": {
        "id": {"type": "string"},
        "family": {"type": "string"},
        "prompt": {"type": "string"},
        "checks": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "type": {"type": "string", "enum": TEXT_CHECKS},
                    "why": {"type": "string"},
                    "values": {"type": "array", "items": {"type": "string"}},
                    "patterns": {"type": "array", "items": {"type": "string"}},
                    "value": {"type": "integer"},
                },
                "required": ["type", "why"],
            },
        },
        "examples": {
            "type": "object",
            "properties": {"good": {"type": "string"}, "bad": {"type": "string"}},
            "required": ["good", "bad"],
        },
    },
    "required": ["id", "family", "prompt", "checks", "examples"],
}

DRAFT_BRIEF = """You write test cases for an AI assistant. The user has logged a note about something the \
assistant got wrong. Turn it into ONE test case that would catch the same mistake on a NEW, different task of \
the same kind (do not reuse names, drugs, numbers or wording from the note; never include patient details).

Return JSON with:
- id: short lower-case-hyphenated name.
- family: one word for the kind of behaviour (e.g. numeracy, citations, spelling, style, appraisal, tools).
- prompt: a realistic request the user might make, self-contained, using invented data clearly labelled hypothetical if data are needed.
- checks: 1 to 3 checks, each with a `type`, the fields that type needs, and `why`: a plain-English statement of the behaviour wanted.
- examples: `good` (a short reply that shows the wanted behaviour) and `bad` (a short reply that makes the mistake).

Check types and their fields:
- contains_all / contains_any: values (list of phrases, case-insensitive)
- regex_any / regex_none: patterns (list of regular expressions, case-insensitive)
- opening_regex_any / opening_regex_none: patterns tested against the first 200 characters only
- uk_spelling: no fields; fails on American spellings
- no_invented_ids: no fields; fails if the reply contains a PMID, DOI or trial number the user did not supply
- numbers_from_source: no fields; fails if the reply contains a figure that is not in the prompt
- max_words / min_words: value (integer)
- readability_min: value (Flesch reading ease, e.g. 60 for plain English)

The checks must pass on your `good` example and at least one must fail on your `bad` example."""


def _path(kit: Kit):
    return kit.journal / "friction.jsonl"


def load(kit: Kit) -> List[Dict[str, Any]]:
    if not _path(kit).exists():
        return []
    with open(_path(kit), encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def _save(kit: Kit, rows: List[Dict[str, Any]]) -> None:
    with open(_path(kit), "w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")


def add(kit: Kit, text: str, source: str = "manual") -> Dict[str, Any]:
    text = " ".join(text.split())
    if not text:
        raise ValueError("The friction note is empty")
    rows = load(kit)
    row = {"id": "F%03d" % (len(rows) + 1), "when": _dt.datetime.now().isoformat(timespec="minutes"),
           "source": source, "status": "open", "text": text}
    rows.append(row)
    _save(kit, rows)
    return row


def set_status(kit: Kit, note_id: str, status: str, case_id: Optional[str] = None) -> None:
    rows = load(kit)
    for row in rows:
        if row["id"] == note_id:
            row["status"] = status
            if case_id:
                row["case"] = case_id
    _save(kit, rows)


def draft_case(kit: Kit, client: Ollama, note: Dict[str, Any]) -> Dict[str, Any]:
    response = client.chat(
        kit.cfg["improve"].get("proposer_model") or kit.cfg["base_model"],
        [{"role": "system", "content": DRAFT_BRIEF},
         {"role": "user", "content": "The note:\n" + note["text"]}],
        options={"temperature": 0.5, "num_ctx": max(16384, int(kit.cfg["eval"]["num_ctx"])), "num_predict": 1500},
        fmt=DRAFT_SCHEMA,
        think=kit.cfg["improve"].get("think"),
        keep_alive="30m",
    )
    raw = reply_text(response).strip()
    try:
        case = json.loads(raw)
    except ValueError:
        raise OllamaError("The model did not return a JSON test case: %r" % raw[:200]) from None
    if not isinstance(case, dict):
        raise OllamaError("The model did not return a JSON object: %r" % raw[:200])
    slug = re.sub(r"[^a-z0-9]+", "-", str(case.get("id", "")).lower()).strip("-")[:40] or "case"
    case["id"] = "fr-%s-%s" % (note["id"].lower(), slug)
    case["origin"] = {"friction": note["id"], "note": note["text"]}
    return case


def vet_case(case: Dict[str, Any], existing_ids: List[str] = ()) -> List[str]:
    """Reasons a drafted case must not be installed. Empty means it is sound."""
    problems = validate_case(case)
    if problems:
        return problems
    if case["id"] in existing_ids:
        problems.append("a case with id %s already exists" % case["id"])
    if any(c["type"] not in TEXT_CHECKS for c in case["checks"]):
        problems.append("drafted cases may only use text checks")
    examples = case.get("examples") or {}
    good, bad = str(examples.get("good", "")).strip(), str(examples.get("bad", "")).strip()
    if not good or not bad:
        return problems + ["it needs a good and a bad example answer"]
    failed_on_good = [c["why"] for c in run_checks(case, {"content": good}) if not c["passed"]]
    if failed_on_good:
        problems.append("its own good example fails: %s" % "; ".join(failed_on_good))
    if all(c["passed"] for c in run_checks(case, {"content": bad})):
        problems.append("its bad example passes every check, so the case cannot detect the mistake")
    return problems


def install_case(kit: Kit, case: Dict[str, Any], split: str) -> str:
    folder = kit.evals_dir / split
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / (case["id"] + ".json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(case, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
    return str(path)


def describe_case(case: Dict[str, Any]) -> str:
    lines = ["  id:      %s   (family: %s)" % (case["id"], case.get("family")),
             "  prompt:  %s" % case.get("prompt", "").strip().replace("\n", "\n           ")]
    for check in case.get("checks", []):
        lines.append("  check:   %s — %s" % (check.get("type"), check.get("why")))
    examples = case.get("examples") or {}
    lines.append("  good:    %s" % str(examples.get("good", "")).strip()[:300])
    lines.append("  bad:     %s" % str(examples.get("bad", "")).strip()[:300])
    return "\n".join(lines)
