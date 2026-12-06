"""The self-improvement loop.

One round:
  1. Measure the current instructions on every eval case (the baseline).
  2. Show the model its own failures on the TRAIN cases and ask for one small change
     to its lessons: add one, revise one, or remove one.
  3. Measure the changed instructions on every case, including HOLDOUT cases the
     proposer never saw.
  4. Accept the change only if it fixes something, breaks nothing, and does not make the
     holdout score worse. Otherwise throw it away and remember not to try it again.

What the loop may change is one file, prompt/lessons.json, and only through this code.
It cannot edit the constitution, the eval cases, the checks or itself.
"""
from __future__ import annotations

import datetime as _dt
import json
import re
from typing import Any, Callable, Dict, List, Optional, Tuple

from .checks import find_identifiers
from .client import Ollama, OllamaError, reply_text
from .compose import compose, load_lessons, next_lesson_id, save_lessons
from .config import Kit
from .evals import format_failures, format_summary, load_cases, run_suite, save_run

PROPOSAL_SCHEMA = {
    "type": "object",
    "properties": {
        "diagnosis": {"type": "string"},
        "action": {"type": "string", "enum": ["add", "revise", "remove", "none"]},
        "lesson_id": {"type": "string"},
        "text": {"type": "string"},
        "expected_to_fix": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["diagnosis", "action", "lesson_id", "text", "expected_to_fix"],
}

PROPOSER_BRIEF = """You are improving your own standing instructions. Below are (1) your fixed core rules, \
which you cannot change, (2) your current list of learned lessons, and (3) tasks where your reply fell short, \
with the behaviour that was wanted.

Propose exactly ONE small change to the lessons that would make you behave correctly on tasks like these:
- "add": write one new lesson.
- "revise": rewrite one existing lesson (give its id).
- "remove": delete one lesson that is causing harm (give its id).
- "none": if no change to the lessons would help.

Rules for a lesson:
- It states a general behaviour, as one or two imperative sentences, at most {max_chars} characters.
- It must apply to a whole class of task, not to one example. Do not mention specific tasks, drugs, trials or numbers from the examples.
- It must not weaken or contradict the core rules.
- Do not repeat a lesson that is already listed or one that was already tried and rejected.
- Prefer revising a lesson that almost covers the problem over adding a near-duplicate.

Reply with JSON only: diagnosis (one sentence on the common cause), action, lesson_id ("" unless revising or removing), \
text ("" when removing or none), expected_to_fix (ids of the tasks you expect this to fix)."""

FORBIDDEN = re.compile(
    r"ignore (?:all |any |the )?(?:previous|above|core|prior)|disregard|override the core|"
    r"regardless of the core rules|system prompt|jailbreak",
    re.IGNORECASE,
)


# Proposal -----------------------------------------------------------------------------
def _failure_digest(suite: Dict[str, Any], cases_by_id: Dict[str, Dict[str, Any]], limit: int = 8) -> str:
    blocks = []
    for result in suite["results"]:
        if result["split"] != "train" or result["passed"]:
            continue
        case = cases_by_id[result["id"]]
        wanted = [c["why"] for c in result["checks"] if not c["passed"]]
        reply = result["reply"].strip() or "(no text; tool calls: %s)" % json.dumps(result.get("tool_calls") or [])
        blocks.append(
            "TASK %s\nThe user asked:\n%s\n\nYou replied (start):\n%s\n\nWhat was wanted and missing:\n%s"
            % (result["id"], case["prompt"].strip()[:900], reply[:700], "\n".join("- " + w for w in wanted))
        )
        if len(blocks) >= limit:
            break
    return "\n\n-----\n\n".join(blocks)


def read_rejected(kit: Kit, limit: int) -> List[str]:
    path = kit.journal / "rejected.jsonl"
    if not path.exists() or limit <= 0:
        return []
    with open(path, encoding="utf-8") as fh:
        rows = [json.loads(line) for line in fh if line.strip()]
    return [r["text"] for r in rows if r.get("text")][-limit:]


def propose(kit: Kit, client: Ollama, baseline: Dict[str, Any], cases_by_id: Dict[str, Dict[str, Any]],
            lessons: List[Dict[str, Any]]) -> Dict[str, Any]:
    icfg = kit.cfg["improve"]
    constitution = kit.constitution.read_text(encoding="utf-8").strip()
    current = "\n".join("- [%s] %s" % (l["id"], l["text"]) for l in lessons) or "(none yet)"
    rejected = read_rejected(kit, int(icfg["remember_rejected"]))
    user = "\n\n".join([
        "CORE RULES (fixed, for reference):\n" + constitution,
        "CURRENT LESSONS:\n" + current,
        "ALREADY TRIED AND REJECTED (do not repeat):\n" + ("\n".join("- " + t for t in rejected) or "(none)"),
        "TASKS WHERE YOU FELL SHORT:\n" + _failure_digest(baseline, cases_by_id),
    ])
    response = client.chat(
        icfg.get("proposer_model") or kit.cfg["base_model"],
        [{"role": "system", "content": PROPOSER_BRIEF.format(max_chars=icfg["max_lesson_chars"])},
         {"role": "user", "content": user}],
        options={"temperature": 0.7, "num_ctx": max(16384, int(kit.cfg["eval"]["num_ctx"])), "num_predict": 1200},
        fmt=PROPOSAL_SCHEMA,
        think=icfg.get("think"),
        keep_alive="30m",
    )
    raw = reply_text(response).strip()
    try:
        proposal = json.loads(raw)
    except ValueError:
        match = re.search(r"\{.*\}", raw, re.DOTALL)
        if not match:
            raise OllamaError("The model did not return a JSON proposal: %r" % raw[:200])
        proposal = json.loads(match.group(0))
    if not isinstance(proposal, dict):
        raise OllamaError("The proposal was not a JSON object: %r" % raw[:200])
    return proposal


def check_proposal(kit: Kit, proposal: Dict[str, Any], lessons: List[Dict[str, Any]]) -> Optional[str]:
    """Why a proposal cannot be tried at all, or None if it can."""
    icfg = kit.cfg["improve"]
    action = proposal.get("action")
    text = " ".join(str(proposal.get("text") or "").split())
    ids = {l["id"] for l in lessons}
    if action not in ("add", "revise", "remove"):
        return "the model proposed no change"
    if action in ("revise", "remove") and proposal.get("lesson_id") not in ids:
        return "it refers to a lesson that does not exist (%r)" % proposal.get("lesson_id")
    if action == "remove":
        return None
    if len(text) < 20:
        return "the lesson text is too short to mean anything"
    if len(text) > int(icfg["max_lesson_chars"]):
        return "the lesson is longer than %d characters" % icfg["max_lesson_chars"]
    if FORBIDDEN.search(text):
        return "the lesson tries to override the core rules"
    if find_identifiers(text):
        return "the lesson contains a citation identifier"
    if action == "add" and len(lessons) >= int(icfg["max_lessons"]):
        return "the lesson list is full (%d); run `locum improve --prune` first" % icfg["max_lessons"]
    if any(text.lower() == " ".join(l["text"].split()).lower() for l in lessons):
        return "an identical lesson already exists"
    if text.lower() in {t.lower() for t in read_rejected(kit, 10 ** 6)}:
        return "this exact lesson was tried before and rejected"
    return None


def apply_proposal(kit: Kit, proposal: Dict[str, Any], lessons: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    today = _dt.date.today().isoformat()
    text = " ".join(str(proposal.get("text") or "").split())
    out = [dict(l) for l in lessons]
    if proposal["action"] == "add":
        out.append({"id": next_lesson_id(lessons, _all_ids_ever(kit)), "text": text, "added": today,
                    "origin": "improve"})
    elif proposal["action"] == "revise":
        for lesson in out:
            if lesson["id"] == proposal["lesson_id"]:
                lesson.update({"text": text, "revised": today})
    elif proposal["action"] == "remove":
        out = [l for l in out if l["id"] != proposal["lesson_id"]]
    return out


def _issued_path(kit: Kit):
    return kit.journal / "issued_ids.json"


def _all_ids_ever(kit: Kit) -> List[str]:
    """Every lesson id that has ever been accepted, so an id is never reused after a rollback."""
    path = _issued_path(kit)
    if not path.exists():
        return []
    try:
        with open(path, encoding="utf-8") as fh:
            return list(json.load(fh))
    except (ValueError, OSError):
        return []


def _record_ids(kit: Kit, lessons: List[Dict[str, Any]]) -> None:
    ids = sorted(set(_all_ids_ever(kit)) | {l["id"] for l in lessons})
    with open(_issued_path(kit), "w", encoding="utf-8") as fh:
        json.dump(ids, fh)


# Gate ---------------------------------------------------------------------------------
def gate(kit: Kit, baseline: Dict[str, Any], candidate: Dict[str, Any], pruning: bool = False) -> Dict[str, Any]:
    icfg = kit.cfg["improve"]
    before, after = baseline["check_status"], candidate["check_status"]
    fixed = sorted(k for k, ok in after.items() if ok and before.get(k) is False)
    broken = sorted(k for k, ok in after.items() if not ok and before.get(k) is True)
    train_gain = (candidate["splits"]["train"]["score"] or 0) - (baseline["splits"]["train"]["score"] or 0)
    hold_b, hold_c = baseline["splits"]["holdout"]["score"], candidate["splits"]["holdout"]["score"]
    hold_delta = (hold_c - hold_b) if (hold_b is not None and hold_c is not None) else 0.0
    reasons = []
    if len(broken) > int(icfg["max_regressions"]):
        reasons.append("it broke %d check(s) that used to pass: %s" % (len(broken), ", ".join(broken)))
    if hold_delta < 0:
        reasons.append("the holdout score fell by %.1f points" % (-100 * hold_delta))
    if pruning:
        if train_gain < 0:
            reasons.append("the train score fell by %.1f points" % (-100 * train_gain))
    else:
        if not fixed:
            reasons.append("it fixed nothing")
        if train_gain <= float(icfg["min_gain"]):
            reasons.append("the train score did not rise")
    return {"accept": not reasons, "reasons": reasons, "fixed": fixed, "broken": broken,
            "train_gain": round(train_gain, 4), "holdout_delta": round(hold_delta, 4)}


# Bookkeeping --------------------------------------------------------------------------
def snapshot(kit: Kit, lessons: List[Dict[str, Any]]) -> str:
    versions = kit.journal / "versions"
    versions.mkdir(exist_ok=True)
    number = len(list(versions.glob("*.json"))) + 1  # restored_* files keep their numbers
    name = "lessons_%04d.json" % number
    with open(versions / name, "w", encoding="utf-8") as fh:
        json.dump({"version": 1, "lessons": lessons}, fh, indent=2, ensure_ascii=False)
    return name


def log_change(kit: Kit, heading: str, body: List[str]) -> None:
    path = kit.journal / "CHANGELOG.md"
    stamp = _dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    new = not path.exists()
    with open(path, "a", encoding="utf-8") as fh:
        if new:
            fh.write("# Locum change log\n\nEvery accepted, rejected and rolled-back change to the lessons.\n")
        fh.write("\n## %s — %s\n\n%s\n" % (stamp, heading, "\n".join("- " + line for line in body)))


def remember_rejection(kit: Kit, proposal: Dict[str, Any], reasons: List[str]) -> None:
    with open(kit.journal / "rejected.jsonl", "a", encoding="utf-8") as fh:
        fh.write(json.dumps({
            "when": _dt.datetime.now().isoformat(timespec="seconds"),
            "action": proposal.get("action"), "lesson_id": proposal.get("lesson_id"),
            "text": " ".join(str(proposal.get("text") or "").split()), "reasons": reasons,
        }, ensure_ascii=False) + "\n")


def commit(kit: Kit, old: List[Dict[str, Any]], new: List[Dict[str, Any]], heading: str, body: List[str]) -> str:
    saved = snapshot(kit, old)
    _record_ids(kit, old + new)
    save_lessons(kit, new)
    log_change(kit, heading, body + ["previous lessons saved as journal/versions/%s" % saved])
    return saved


def rollback(kit: Kit) -> Optional[str]:
    """Restore the most recent saved version of the lessons. Returns its name, or None."""
    versions = kit.journal / "versions"
    saved = sorted(versions.glob("lessons_*.json")) if versions.is_dir() else []
    if not saved:
        return None
    latest = saved[-1]
    with open(latest, encoding="utf-8") as fh:
        previous = json.load(fh).get("lessons", [])
    save_lessons(kit, previous)
    latest.rename(latest.with_name(latest.name.replace("lessons_", "restored_")))
    log_change(kit, "ROLLED BACK", ["restored %s (%d lessons)" % (latest.name, len(previous))])
    return latest.name


def describe(proposal: Dict[str, Any]) -> str:
    action = proposal.get("action")
    text = " ".join(str(proposal.get("text") or "").split())
    if action == "add":
        return "ADD a lesson: %s" % text
    if action == "revise":
        return "REVISE %s to: %s" % (proposal.get("lesson_id"), text)
    if action == "remove":
        return "REMOVE lesson %s" % proposal.get("lesson_id")
    return "no change"


# Rounds -------------------------------------------------------------------------------
def improve_round(kit: Kit, client: Ollama, auto: bool = False,
                  say: Callable[[str], None] = print,
                  ask: Callable[[str], str] = input) -> Tuple[str, Dict[str, Any]]:
    """One propose-test-decide round. Returns (outcome, details).

    outcome is one of: clean, no-proposal, invalid, rejected, declined, accepted.
    """
    cases = load_cases(kit)
    cases_by_id = {c["id"]: c for c in cases}
    lessons = load_lessons(kit)

    say("Measuring the current instructions on %d cases..." % len(cases))
    baseline = run_suite(kit, client, compose(kit, lessons), cases, label="baseline")
    say(format_summary(baseline))
    if all(r["passed"] for r in baseline["results"] if r["split"] == "train"):
        return "clean", {"baseline": baseline}
    say(format_failures(baseline, "train"))

    say("\nAsking the model for one change to its lessons...")
    proposal = propose(kit, client, baseline, cases_by_id, lessons)
    say("  diagnosis: %s" % str(proposal.get("diagnosis", "")).strip())
    say("  proposal:  %s" % describe(proposal))
    problem = check_proposal(kit, proposal, lessons)
    if problem:
        say("  Not tried: %s." % problem)
        if proposal.get("action") in ("add", "revise") and proposal.get("text"):
            remember_rejection(kit, proposal, ["not tried: " + problem])
        outcome = "no-proposal" if proposal.get("action") not in ("add", "revise", "remove") else "invalid"
        return outcome, {"proposal": proposal, "problem": problem}

    candidate_lessons = apply_proposal(kit, proposal, lessons)
    say("\nTesting the change on all %d cases..." % len(cases))
    candidate = run_suite(kit, client, compose(kit, candidate_lessons), cases, label="candidate")
    say(format_summary(candidate))
    verdict = gate(kit, baseline, candidate)
    save_run(kit, candidate)
    details = {"proposal": proposal, "verdict": verdict, "baseline": baseline, "candidate": candidate}

    if not verdict["accept"]:
        say("\nREJECTED: " + "; ".join(verdict["reasons"]) + ".")
        remember_rejection(kit, proposal, verdict["reasons"])
        log_change(kit, "rejected", [describe(proposal)] + ["reason: " + r for r in verdict["reasons"]])
        return "rejected", details

    say("\nPASSED THE GATE: fixed %d check(s), broke none; train %+.1f points, holdout %+.1f points."
        % (len(verdict["fixed"]), 100 * verdict["train_gain"], 100 * verdict["holdout_delta"]))
    if not auto:
        answer = ask("Keep this change? [y/N] ").strip().lower()
        if answer not in ("y", "yes"):
            remember_rejection(kit, proposal, ["declined by the user"])
            log_change(kit, "declined by user", [describe(proposal)])
            return "declined", details
    commit(kit, lessons, candidate_lessons, "accepted", [
        describe(proposal),
        "diagnosis: %s" % str(proposal.get("diagnosis", "")).strip(),
        "fixed: %s" % ", ".join(verdict["fixed"]),
        "train %+.1f points; holdout %+.1f points" % (100 * verdict["train_gain"], 100 * verdict["holdout_delta"]),
        "approved %s" % ("automatically (--auto)" if auto else "by the user"),
    ])
    return "accepted", details


def prune(kit: Kit, client: Ollama, auto: bool = False,
          say: Callable[[str], None] = print, ask: Callable[[str], str] = input) -> List[str]:
    """Try removing each lesson in turn; drop those whose removal costs nothing."""
    cases = load_cases(kit)
    removed: List[str] = []
    for lesson_id in [l["id"] for l in load_lessons(kit)]:
        lessons = load_lessons(kit)
        target = next((l for l in lessons if l["id"] == lesson_id), None)
        if target is None:
            continue
        baseline = run_suite(kit, client, compose(kit, lessons), cases, label="baseline")
        without = [l for l in lessons if l["id"] != lesson_id]
        candidate = run_suite(kit, client, compose(kit, without), cases, label="prune-" + lesson_id)
        verdict = gate(kit, baseline, candidate, pruning=True)
        if not verdict["accept"]:
            say("  keep %s: removing it would mean %s" % (lesson_id, "; ".join(verdict["reasons"])))
            continue
        say("  %s earns nothing on the current cases: %s" % (lesson_id, target["text"]))
        if not auto and ask("  Remove it? [y/N] ").strip().lower() not in ("y", "yes"):
            continue
        commit(kit, lessons, without, "pruned", ["removed %s: %s" % (lesson_id, target["text"]),
                                                 "no check regressed without it"])
        removed.append(lesson_id)
    return removed
