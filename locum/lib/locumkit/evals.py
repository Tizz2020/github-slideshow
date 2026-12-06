"""Run the eval cases against a model and score the replies."""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from .checks import run_checks, validate_case
from .client import Ollama, reply_text, reply_tool_calls
from .config import Kit

SPLITS = ("train", "holdout")


def load_cases(kit: Kit, split: Optional[str] = None) -> List[Dict[str, Any]]:
    cases: List[Dict[str, Any]] = []
    for name in SPLITS if split is None else (split,):
        folder = kit.evals_dir / name
        if not folder.is_dir():
            continue
        for path in sorted(folder.glob("*.json")):
            with open(path, encoding="utf-8") as fh:
                case = json.load(fh)
            problems = validate_case(case)
            if problems:
                raise ValueError("%s is not a valid eval case: %s" % (path, "; ".join(problems)))
            case["split"] = name
            cases.append(case)
    ids = [c["id"] for c in cases]
    duplicates = sorted({i for i in ids if ids.count(i) > 1})
    if duplicates:
        raise ValueError("Duplicate eval case ids: %s" % ", ".join(duplicates))
    return cases


def _cache_key(model: str, system: str, case: Dict[str, Any], opts: Dict[str, Any]) -> str:
    material = json.dumps(
        {"model": model, "system": system, "prompt": case["prompt"], "tools": case.get("tools"),
         "checks": case["checks"], "opts": opts},
        sort_keys=True, ensure_ascii=False,
    )
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def run_case(client: Ollama, model: str, system: str, case: Dict[str, Any], opts: Dict[str, Any]) -> Dict[str, Any]:
    options = {k: opts[k] for k in ("num_ctx", "temperature", "seed", "num_predict") if opts.get(k) is not None}
    started = time.time()
    response = client.chat(
        model,
        [{"role": "system", "content": system}, {"role": "user", "content": case["prompt"]}],
        options=options,
        tools=case.get("tools"),
        think=opts.get("think"),
        keep_alive="30m",
        timeout=opts.get("timeout_s"),
    )
    reply = {"content": reply_text(response), "tool_calls": reply_tool_calls(response)}
    checks = run_checks(case, reply)
    passed = sum(1 for c in checks if c["passed"])
    return {
        "id": case["id"],
        "family": case["family"],
        "split": case["split"],
        "score": passed / len(checks),
        "passed": passed == len(checks),
        "checks": checks,
        "reply": reply["content"],
        "tool_calls": reply["tool_calls"],
        "seconds": round(time.time() - started, 1),
    }


def run_suite(
    kit: Kit,
    client: Ollama,
    system: str,
    cases: List[Dict[str, Any]],
    label: str = "run",
    use_cache: bool = True,
    progress: Optional[Callable[[Dict[str, Any], bool], None]] = None,
) -> Dict[str, Any]:
    """Run every case. Results are cached on (model, instructions, case, settings)."""
    model = kit.cfg["base_model"]
    opts = dict(kit.cfg["eval"])
    cache_dir = kit.journal / "cache"
    cache_dir.mkdir(exist_ok=True)
    results = []
    for case in cases:
        path = cache_dir / (_cache_key(model, system, case, opts) + ".json")
        cached = use_cache and path.exists()
        if cached:
            with open(path, encoding="utf-8") as fh:
                result = json.load(fh)
            result["split"] = case["split"]
        else:
            result = run_case(client, model, system, case, opts)
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(result, fh, ensure_ascii=False)
        results.append(result)
        if progress:
            progress(result, cached)
    suite = summarise(results)
    suite.update({"label": label, "model": model, "when": _dt.datetime.now().isoformat(timespec="seconds")})
    return suite


def summarise(results: List[Dict[str, Any]]) -> Dict[str, Any]:
    out: Dict[str, Any] = {"results": results, "splits": {}}
    for split in SPLITS:
        rows = [r for r in results if r["split"] == split]
        out["splits"][split] = {
            "cases": len(rows),
            "cases_passed": sum(1 for r in rows if r["passed"]),
            "score": round(sum(r["score"] for r in rows) / len(rows), 4) if rows else None,
        }
    out["check_status"] = {c["key"]: c["passed"] for r in results for c in r["checks"]}
    return out


def save_run(kit: Kit, suite: Dict[str, Any]) -> Path:
    runs = kit.journal / "runs"
    runs.mkdir(exist_ok=True)
    stamp = _dt.datetime.now().strftime("%Y-%m-%d_%H%M%S")
    path = runs / ("%s_%s.json" % (stamp, suite.get("label", "run")))
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(suite, fh, indent=1, ensure_ascii=False)
    return path


def format_summary(suite: Dict[str, Any]) -> str:
    lines = []
    for split in SPLITS:
        info = suite["splits"][split]
        if info["cases"]:
            lines.append("  %-8s %2d/%-2d cases fully passed   score %.1f%%"
                         % (split, info["cases_passed"], info["cases"], 100 * info["score"]))
    return "\n".join(lines)


def format_failures(suite: Dict[str, Any], split: Optional[str] = None) -> str:
    lines = []
    for result in suite["results"]:
        if result["passed"] or (split and result["split"] != split):
            continue
        lines.append("  ✗ %s  [%s, %s]" % (result["id"], result["family"], result["split"]))
        for check in result["checks"]:
            if not check["passed"]:
                lines.append("      wanted: %s" % check["why"])
                if check["detail"]:
                    lines.append("      got:    %s" % check["detail"])
    return "\n".join(lines)
