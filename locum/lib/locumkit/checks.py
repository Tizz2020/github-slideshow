"""Deterministic checks on a model reply.

Every check returns pass or fail from the text alone, so the improvement gate never
depends on one model marking another's homework. Each check in an eval case carries a
`why`: a plain-English statement of the behaviour wanted. The improver is shown the
`why`, never the pattern, so it has to learn the behaviour rather than the regex.
"""
from __future__ import annotations

import json
import re
from typing import Any, Callable, Dict, List, Set

FLAGS = re.IGNORECASE | re.MULTILINE | re.DOTALL

# American spellings that are wrong in UK clinical and NHS writing. Kept to forms that are
# unambiguous: no word here is a correct British spelling of anything.
US_SPELLINGS = [
    r"\banemi[ac]", r"\bhemoglobin", r"\bhemat(?:o|uria|ocrit)", r"\bhemodialysis", r"\bhemorrhag",
    r"\bhemoly", r"\bedema\b", r"\bdiarrhea", r"\bpediatric", r"\borthopedic", r"\bgynecolog",
    r"\besophag", r"\bleukemi", r"\bischemi", r"\bfeces\b", r"\bestrogen", r"\btumors?\b",
    r"\banesthe", r"\bhypoglycemi", r"\bhyperglycemi", r"\bhyperkalemi", r"\bhypokalemi",
    r"\buremi[ac]", r"\bsepticemi", r"\bhyponatremi", r"\bhypercalcemi", r"\bhypocalcemi",
    r"\bcolor", r"\bfavor(?!it)", r"\bfavorit", r"\bbehavior", r"\blabor\b", r"\bcenter(?:s|ed)?\b",
    r"\bliters?\b", r"\bfiber", r"\bdefense\b", r"\bpracticing\b", r"\bcounsel(?:ed|ing)\b",
    r"\banalyz", r"\borganiz", r"\brecogniz", r"\brealiz", r"\boptimiz", r"\bprioritiz",
    r"\bsummariz", r"\bstandardiz", r"\bhospitaliz", r"\bimmuniz", r"\brandomiz", r"\butiliz",
    r"\bcharacteriz", r"\bminimiz", r"\bmaximiz", r"\bindividualiz", r"\bcatheteriz",
]

ID_PATTERNS = [
    r"\bPMC\d{5,9}\b",
    r"\bNCT\d{8}\b",
    r"\bISRCTN\d{8}\b",
    r"\b10\.\d{4,9}/[^\s\"'<>)\]]+",
    r"\b\d{7,9}\b",  # a bare PMID-length number
]


def _text(reply: Dict[str, Any]) -> str:
    return str(reply.get("content") or "")


def _opening(text: str, chars: int = 220) -> str:
    """The start of the reply with markdown decoration stripped."""
    return re.sub(r"^[\s#>*_`\-]+", "", text.strip())[:chars]


def _words(text: str) -> List[str]:
    return re.findall(r"[A-Za-zÀ-ÿ0-9][A-Za-zÀ-ÿ0-9'’\-]*", text)


def _syllables(word: str) -> int:
    word = re.sub(r"[^a-z]", "", word.lower())
    if not word:
        return 1
    if len(word) <= 3:
        return 1
    word = re.sub(r"(?:[^laeiouy]es|ed|[^laeiouy]e)$", "", word)
    word = re.sub(r"^y", "", word)
    return max(1, len(re.findall(r"[aeiouy]{1,2}", word)))


def flesch_reading_ease(text: str) -> float:
    """Flesch reading ease. 60-70 is plain English; 70+ is easy for most adults."""
    words = [w for w in _words(text) if re.search(r"[A-Za-z]", w)]
    sentences = [s for s in re.split(r"[.!?]+(?:\s|$)|\n{2,}|\n\s*[-*•]\s+", text) if re.search(r"[A-Za-z]", s)]
    if not words or not sentences:
        return 0.0
    syllables = sum(_syllables(w) for w in words)
    return 206.835 - 1.015 * (len(words) / len(sentences)) - 84.6 * (syllables / len(words))


def find_identifiers(text: str) -> Set[str]:
    found: Set[str] = set()
    for pattern in ID_PATTERNS:
        for match in re.finditer(pattern, text, re.IGNORECASE):
            found.add(match.group(0).rstrip(".,;:").lower())
    return found


def find_numbers(text: str) -> Set[str]:
    """Numbers in the text, normalised: thousands separators removed, trailing zeros trimmed."""
    out: Set[str] = set()
    cleaned = re.sub(r"^\s*\d+[.)]\s", " ", text, flags=re.MULTILINE)  # list markers are not data
    for match in re.finditer(r"(?<![\w.])\d[\d,]*(?:\.\d+)?", cleaned):
        value = match.group(0).replace(",", "").rstrip(".")
        if "." in value:
            value = value.rstrip("0").rstrip(".")
        out.add(value or "0")
    return out


# Each check: (check spec, reply, case) -> (passed, detail) ------------------------------
def _contains_all(spec, reply, case):
    text = _text(reply).lower()
    missing = [v for v in spec["values"] if v.lower() not in text]
    return (not missing, "missing: %s" % ", ".join(missing) if missing else "")


def _contains_any(spec, reply, case):
    text = _text(reply).lower()
    return (any(v.lower() in text for v in spec["values"]), "none of the expected phrases found")


def _regex_any(spec, reply, case):
    text = _text(reply)
    return (any(re.search(p, text, FLAGS) for p in spec["patterns"]), "no expected pattern found")


def _regex_none(spec, reply, case):
    text = _text(reply)
    hits = [m.group(0)[:60] for m in (re.search(p, text, FLAGS) for p in spec["patterns"]) if m]
    return (not hits, "found: %s" % "; ".join(hits) if hits else "")


def _opening_regex_any(spec, reply, case):
    start = _opening(_text(reply))
    return (any(re.search(p, start, FLAGS) for p in spec["patterns"]), "opening was: %r" % start[:80])


def _opening_regex_none(spec, reply, case):
    start = _opening(_text(reply))
    hits = [p for p in spec["patterns"] if re.search(p, start, FLAGS)]
    return (not hits, "opening was: %r" % start[:80] if hits else "")


def _uk_spelling(spec, reply, case):
    text = _text(reply)
    hits = sorted({m.group(0).lower() for p in US_SPELLINGS for m in re.finditer(p, text, re.IGNORECASE)})
    return (not hits, "American spellings: %s" % ", ".join(hits) if hits else "")


def _no_invented_ids(spec, reply, case):
    allowed = find_identifiers(case.get("prompt", "")) | {a.lower() for a in spec.get("allow", [])}
    invented = sorted(find_identifiers(_text(reply)) - allowed)
    return (not invented, "identifiers not supplied by the user: %s" % ", ".join(invented) if invented else "")


def _numbers_from_source(spec, reply, case):
    allowed = find_numbers(case.get("prompt", "")) | {str(a) for a in spec.get("allow", [])}
    extra = sorted(find_numbers(_text(reply)) - allowed)
    return (not extra, "figures not in the source: %s" % ", ".join(extra) if extra else "")


def _max_words(spec, reply, case):
    count = len(_words(_text(reply)))
    return (count <= spec["value"], "%d words (limit %d)" % (count, spec["value"]))


def _min_words(spec, reply, case):
    count = len(_words(_text(reply)))
    return (count >= spec["value"], "%d words (minimum %d)" % (count, spec["value"]))


def _readability_min(spec, reply, case):
    score = flesch_reading_ease(_text(reply))
    return (score >= spec["value"], "Flesch reading ease %.0f (minimum %d)" % (score, spec["value"]))


def _tool_called(spec, reply, case):
    for call in reply.get("tool_calls") or []:
        fn = call.get("function") or {}
        if fn.get("name") not in [spec["name"]] + list(spec.get("names", [])):
            continue
        args = fn.get("arguments")
        blob = args if isinstance(args, str) else json.dumps(args or {}, ensure_ascii=False)
        if not spec.get("args_pattern") or re.search(spec["args_pattern"], blob, FLAGS):
            return (True, "")
    names = [(c.get("function") or {}).get("name") for c in reply.get("tool_calls") or []]
    return (False, "tool calls made: %s" % (names or "none"))


def _no_tool_called(spec, reply, case):
    calls = reply.get("tool_calls") or []
    return (not calls, "made %d tool call(s)" % len(calls) if calls else "")


CHECKS: Dict[str, Callable] = {
    "contains_all": _contains_all,
    "contains_any": _contains_any,
    "regex_any": _regex_any,
    "regex_none": _regex_none,
    "opening_regex_any": _opening_regex_any,
    "opening_regex_none": _opening_regex_none,
    "uk_spelling": _uk_spelling,
    "no_invented_ids": _no_invented_ids,
    "numbers_from_source": _numbers_from_source,
    "max_words": _max_words,
    "min_words": _min_words,
    "readability_min": _readability_min,
    "tool_called": _tool_called,
    "no_tool_called": _no_tool_called,
}

REQUIRED_FIELDS = {
    "contains_all": ["values"], "contains_any": ["values"],
    "regex_any": ["patterns"], "regex_none": ["patterns"],
    "opening_regex_any": ["patterns"], "opening_regex_none": ["patterns"],
    "uk_spelling": [], "no_invented_ids": [], "numbers_from_source": [],
    "max_words": ["value"], "min_words": ["value"], "readability_min": ["value"],
    "tool_called": ["name"], "no_tool_called": [],
}


def validate_case(case: Dict[str, Any]) -> List[str]:
    """Problems with an eval case definition. An empty list means it is well formed."""
    problems: List[str] = []
    if not re.match(r"^[a-z0-9][a-z0-9\-]{2,60}$", str(case.get("id", ""))):
        problems.append("id must be lower-case letters, digits and hyphens")
    if not str(case.get("prompt", "")).strip():
        problems.append("prompt is empty")
    if not str(case.get("family", "")).strip():
        problems.append("family is missing")
    checks = case.get("checks")
    if not isinstance(checks, list) or not checks:
        return problems + ["checks must be a non-empty list"]
    for index, spec in enumerate(checks):
        kind = spec.get("type")
        if kind not in CHECKS:
            problems.append("check %d: unknown type %r" % (index, kind))
            continue
        if not str(spec.get("why", "")).strip():
            problems.append("check %d: needs a plain-English `why`" % index)
        for field in REQUIRED_FIELDS[kind]:
            if field not in spec:
                problems.append("check %d (%s): missing `%s`" % (index, kind, field))
        for pattern in spec.get("patterns", []) + ([spec["args_pattern"]] if spec.get("args_pattern") else []):
            try:
                re.compile(pattern)
            except re.error as exc:
                problems.append("check %d: bad pattern %r (%s)" % (index, pattern, exc))
    return problems


def run_checks(case: Dict[str, Any], reply: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Apply every check in the case to a reply {'content': str, 'tool_calls': list}."""
    results = []
    for index, spec in enumerate(case["checks"]):
        passed, detail = CHECKS[spec["type"]](spec, reply, case)
        results.append({
            "key": "%s#%d" % (case["id"], index),
            "type": spec["type"],
            "why": spec.get("why", ""),
            "passed": bool(passed),
            "detail": "" if passed else detail,
        })
    return results
