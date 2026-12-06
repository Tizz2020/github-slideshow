"""Look-ups in PubMed through NCBI's public E-utilities service.

This is the one part of the kit that uses the internet. The model still runs on your
computer; only the search words leave it. So the search words must never contain anything
about a patient, and `looks_identifiable` refuses the obvious cases before a request is made.

NCBI asks automated clients to name their tool and to stay under three requests a second
(ten with an API key). No email address is sent unless you put one in locum.json.
"""
from __future__ import annotations

import datetime as _dt
import json
import os
import re
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from typing import Any, Callable, Dict, List, Optional

BASE = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"
TOOL_NAME = "locum-local-assistant"
MAX_RESULTS = 20
MAX_FETCH = 5

OFFLINE = ("PubMed could not be reached (%s). The computer may be offline. Nothing was looked up, "
           "so do not supply or confirm any PMID, DOI or citation detail from memory; say the "
           "look-up failed and that the reference is unchecked.")


class PubMedError(RuntimeError):
    pass


# Privacy -------------------------------------------------------------------------------
_IDENTIFIABLE = [
    (re.compile(r"\b\d{3}[ -]?\d{3}[ -]?\d{4}\b"), "a 10-digit number that could be an NHS number"),
    (re.compile(r"\b(nhs|hospital|mrn|patient)\s*(no|number|num|id)\b", re.I), "a patient identifier label"),
    (re.compile(r"\b(d\.?o\.?b\.?|date of birth|born on)\b", re.I), "a date of birth"),
    (re.compile(r"\b[A-Z]{1,2}\d[A-Z\d]? ?\d[A-Z]{2}\b"), "something that looks like a UK postcode"),
    (re.compile(r"\b(Mr|Mrs|Miss|Ms)\.? [A-Z][a-z]+\b"), "a titled personal name"),
]


def looks_identifiable(text: str) -> Optional[str]:
    """Why a query must not be sent, or None if nothing obvious was found."""
    for pattern, reason in _IDENTIFIABLE:
        if pattern.search(text or ""):
            return reason
    return None


# Transport -----------------------------------------------------------------------------
class PubMed:
    def __init__(self, email: str = "", api_key: str = "", timeout: float = 20.0,
                 opener: Optional[Callable[[str, float], bytes]] = None):
        self.email = email
        self.api_key = api_key or os.environ.get("NCBI_API_KEY", "")
        self.timeout = timeout
        self._opener = opener or self._http
        self._last = 0.0
        self._gap = 0.11 if self.api_key else 0.34

    @staticmethod
    def _http(url: str, timeout: float) -> bytes:
        request = urllib.request.Request(url, headers={"User-Agent": TOOL_NAME})
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.read()

    def _get(self, endpoint: str, params: Dict[str, Any]) -> bytes:
        params = dict(params, tool=TOOL_NAME)
        if self.email:
            params["email"] = self.email
        if self.api_key:
            params["api_key"] = self.api_key
        url = BASE + endpoint + "?" + urllib.parse.urlencode(params)
        last_error = "no response"
        for attempt in range(3):
            wait = self._gap - (time.time() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.time()
            try:
                return self._opener(url, self.timeout)
            except urllib.error.HTTPError as exc:
                last_error = "HTTP %s" % exc.code
                if exc.code not in (429, 500, 502, 503):
                    break
                time.sleep(1.0 + attempt)
            except (urllib.error.URLError, socket.timeout, ConnectionError, TimeoutError, OSError) as exc:
                last_error = str(getattr(exc, "reason", exc))
                break
        raise PubMedError(OFFLINE % last_error)

    # Search ----------------------------------------------------------------------------
    def search(self, query: str, max_results: int = 8, sort: str = "relevance",
               year_from: Optional[int] = None, year_to: Optional[int] = None) -> Dict[str, Any]:
        query = " ".join(str(query or "").split())
        if not query:
            raise PubMedError("The search needs some words.")
        reason = looks_identifiable(query)
        if reason:
            raise PubMedError("Search not sent: it contains %s. Search for the clinical question "
                              "only, never for anything about an individual patient." % reason)
        params: Dict[str, Any] = {
            "db": "pubmed", "term": query, "retmode": "json",
            "retmax": max(1, min(int(max_results), MAX_RESULTS)),
            "sort": "pub_date" if sort in ("date", "newest", "pub_date") else "relevance",
        }
        if year_from or year_to:
            params.update({"datetype": "pdat", "mindate": str(year_from or 1800),
                           "maxdate": str(year_to or _dt.date.today().year + 1)})
        found = json.loads(self._get("esearch.fcgi", params).decode("utf-8")).get("esearchresult", {})
        if found.get("ERROR"):
            raise PubMedError("PubMed rejected the search: %s" % found["ERROR"])
        ids = [str(i) for i in found.get("idlist", [])]
        return {"query": query, "total": int(found.get("count", 0) or 0),
                "translation": found.get("querytranslation", ""),
                "records": self.summaries(ids)}

    def summaries(self, pmids: List[str]) -> List[Dict[str, Any]]:
        pmids = [p for p in pmids if re.fullmatch(r"\d{1,9}", str(p))]
        if not pmids:
            return []
        raw = json.loads(self._get("esummary.fcgi", {"db": "pubmed", "id": ",".join(pmids),
                                                    "retmode": "json"}).decode("utf-8"))
        result = raw.get("result", {})
        records = []
        for pmid in pmids:
            item = result.get(pmid)
            if not isinstance(item, dict) or item.get("error"):
                continue
            doi = ""
            for entry in item.get("articleids", []):
                if entry.get("idtype") == "doi":
                    doi = entry.get("value", "")
            authors = [a.get("name", "") for a in item.get("authors", []) if a.get("name")]
            records.append({
                "pmid": pmid, "title": _clean(item.get("title", "")), "authors": authors,
                "journal": item.get("source", ""), "date": item.get("pubdate", ""),
                "volume": item.get("volume", ""), "issue": item.get("issue", ""),
                "pages": item.get("pages", ""), "doi": doi,
                "types": list(item.get("pubtype", [])),
            })
        return records

    # Fetch -----------------------------------------------------------------------------
    def fetch(self, pmids: List[str]) -> List[Dict[str, Any]]:
        wanted = [str(p).strip() for p in pmids if re.fullmatch(r"\d{1,9}", str(p).strip())][:MAX_FETCH]
        if not wanted:
            raise PubMedError("Give one to %d PMIDs (digits only)." % MAX_FETCH)
        raw = self._get("efetch.fcgi", {"db": "pubmed", "id": ",".join(wanted), "retmode": "xml"})
        return parse_articles(raw)

    # Check a citation ------------------------------------------------------------------
    def check(self, pmid: str = "", doi: str = "", title: str = "") -> Dict[str, Any]:
        """Does this identifier exist, and what paper does it really belong to?"""
        pmid, doi, title = str(pmid or "").strip(), str(doi or "").strip(), " ".join(str(title or "").split())
        doi = re.sub(r"^(https?://(dx\.)?doi\.org/|doi:\s*)", "", doi, flags=re.I)
        out: Dict[str, Any] = {"asked": {"pmid": pmid, "doi": doi, "title": title}, "records": [], "notes": []}
        if pmid:
            if not re.fullmatch(r"\d{1,9}", pmid):
                out["notes"].append("`%s` is not a valid PMID (digits only)." % pmid)
            else:
                records = self.summaries([pmid])
                if records:
                    out["records"] = records
                else:
                    out["notes"].append("PMID %s does not exist in PubMed." % pmid)
        if doi and not out["records"]:
            found = json.loads(self._get("esearch.fcgi", {"db": "pubmed", "term": '"%s"[AID]' % doi,
                                                          "retmode": "json", "retmax": 3}).decode("utf-8"))
            ids = [str(i) for i in found.get("esearchresult", {}).get("idlist", [])]
            records = [r for r in self.summaries(ids) if r["doi"].lower() == doi.lower()]
            if records:
                out["records"] = records
            else:
                out["notes"].append("No PubMed record carries the DOI %s. It may be wrong, or the paper "
                                    "may not be indexed in PubMed." % doi)
        if pmid and doi and out["records"]:
            actual = out["records"][0]["doi"]
            if actual and actual.lower() != doi.lower():
                out["notes"].append("MISMATCH: PMID %s has the DOI %s, not %s." % (pmid, actual, doi))
        if title and out["records"]:
            score = _overlap(title, out["records"][0]["title"])
            out["title_match"] = round(score, 2)
            if score < 0.6:
                out["notes"].append("MISMATCH: the title supplied does not match the record's title. The "
                                    "identifier may belong to a different paper.")
        if title and not out["records"] and not looks_identifiable(title):
            hits = self.search(title, max_results=3)["records"]
            best = [r for r in hits if _overlap(title, r["title"]) >= 0.6]
            if best:
                out["notes"].append("A record with a matching title was found by title search; use its "
                                    "identifiers, not the ones supplied.")
                out["records"] = best[:1]
            else:
                out["notes"].append("No PubMed record with a matching title was found.")
        out["verified"] = bool(out["records"]) and not any(n.startswith("MISMATCH") for n in out["notes"]) \
            and not any("does not exist" in n or "No PubMed record carries" in n for n in out["notes"])
        return out


# Parsing -------------------------------------------------------------------------------
def _clean(text: str) -> str:
    return " ".join(re.sub(r"<[^>]+>", "", text or "").split())


def _text(node: Optional[ET.Element]) -> str:
    return " ".join("".join(node.itertext()).split()) if node is not None else ""


def _words(text: str) -> List[str]:
    return [w for w in re.findall(r"[a-z0-9]+", text.lower()) if len(w) > 2]


def _overlap(a: str, b: str) -> float:
    """Share of the words in the shorter title that appear in the other."""
    wa, wb = set(_words(a)), set(_words(b))
    if not wa or not wb:
        return 0.0
    return len(wa & wb) / float(min(len(wa), len(wb)))


def parse_articles(xml_bytes: bytes) -> List[Dict[str, Any]]:
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as exc:
        raise PubMedError("PubMed sent something that could not be read (%s)." % exc)
    records = []
    for entry in root.findall(".//PubmedArticle"):
        citation = entry.find("MedlineCitation")
        article = citation.find("Article") if citation is not None else None
        if article is None:
            continue
        abstract = []
        for part in article.findall("Abstract/AbstractText"):
            label = part.get("Label")
            body = _text(part)
            if body:
                abstract.append("%s: %s" % (label.title(), body) if label else body)
        authors = []
        for author in article.findall("AuthorList/Author"):
            name = (_text(author.find("LastName")) + " " + _text(author.find("Initials"))).strip()
            authors.append(name or _text(author.find("CollectiveName")))
        doi = ""
        for node in entry.findall("PubmedData/ArticleIdList/ArticleId"):
            if node.get("IdType") == "doi":
                doi = _text(node)
        if not doi:
            for node in article.findall("ELocationID"):
                if node.get("EIdType") == "doi":
                    doi = _text(node)
        issue = article.find("Journal/JournalIssue")
        year = _text(issue.find("PubDate/Year")) if issue is not None else ""
        if not year and issue is not None:
            year = _text(issue.find("PubDate/MedlineDate"))[:4]
        types = [_text(t) for t in article.findall("PublicationTypeList/PublicationType")]
        notices = []
        for note in citation.findall("CommentsCorrectionsList/CommentsCorrections"):
            kind = note.get("RefType", "")
            if kind in ("RetractionIn", "ExpressionOfConcernIn", "ErratumIn"):
                notices.append("%s: %s" % ({"RetractionIn": "RETRACTED",
                                             "ExpressionOfConcernIn": "Expression of concern",
                                             "ErratumIn": "Erratum"}[kind], _text(note.find("RefSource"))))
        if "Retracted Publication" in types and not any(n.startswith("RETRACTED") for n in notices):
            notices.append("RETRACTED")
        records.append({
            "pmid": _text(citation.find("PMID")), "title": _text(article.find("ArticleTitle")),
            "authors": [a for a in authors if a], "journal": _text(article.find("Journal/ISOAbbreviation"))
            or _text(article.find("Journal/Title")),
            "date": year, "volume": _text(issue.find("Volume")) if issue is not None else "",
            "issue": _text(issue.find("Issue")) if issue is not None else "",
            "pages": _text(article.find("Pagination/MedlinePgn")), "doi": doi, "types": types,
            "abstract": "\n".join(abstract), "notices": notices,
        })
    return records


# Plain-text rendering for the model ----------------------------------------------------
def _authors(names: List[str]) -> str:
    if not names:
        return "[no authors listed]"
    return ", ".join(names[:3]) + (" et al." if len(names) > 3 else "")


def format_record(record: Dict[str, Any], abstract: bool = False) -> str:
    place = record.get("journal", "")
    if record.get("date"):
        place += " %s" % record["date"]
    if record.get("volume"):
        place += ";%s" % record["volume"]
        if record.get("issue"):
            place += "(%s)" % record["issue"]
    if record.get("pages"):
        place += ":%s" % record["pages"]
    lines = ["%s %s" % (_authors(record.get("authors", [])), record.get("title", "")),
             "  %s" % place.strip(),
             "  PMID %s%s" % (record.get("pmid", ""), ("; DOI %s" % record["doi"]) if record.get("doi") else
                              "; no DOI in PubMed")]
    kinds = [t for t in record.get("types", []) if t not in ("Journal Article",)]
    if kinds:
        lines.append("  Type: %s" % ", ".join(kinds[:4]))
    for notice in record.get("notices", []):
        lines.append("  *** %s ***" % notice)
    if "Retracted Publication" in record.get("types", []) and not record.get("notices"):
        lines.append("  *** RETRACTED ***")
    if abstract:
        lines.append("  Abstract: %s" % (record.get("abstract") or "[PubMed holds no abstract for this record]"))
    return "\n".join(lines)


FOOTER = ("Source: PubMed, retrieved %s. The identifiers above came from PubMed in this session and may "
          "be quoted exactly as shown. Anything not shown above is still unchecked. An abstract is not the "
          "paper: figures from the full text need the full text.")


def footer() -> str:
    return FOOTER % _dt.date.today().isoformat()


def format_search(result: Dict[str, Any]) -> str:
    if not result["records"]:
        return ("PubMed found nothing for: %s\nThat is not evidence that no such paper exists; try fewer "
                "or different words." % result["query"])
    head = "PubMed: %d record(s) match; showing %d." % (result["total"], len(result["records"]))
    body = "\n\n".join("%d. %s" % (n, format_record(r)) for n, r in enumerate(result["records"], 1))
    return "%s\n\n%s\n\n%s" % (head, body, footer())


def format_fetch(records: List[Dict[str, Any]], asked: List[str]) -> str:
    missing = [p for p in asked if p not in {r["pmid"] for r in records}]
    parts = [format_record(r, abstract=True) for r in records]
    if missing:
        parts.append("Not found in PubMed: %s" % ", ".join(missing))
    return "\n\n".join(parts + [footer()])


def format_check(result: Dict[str, Any]) -> str:
    lines = ["VERIFIED: the identifier exists and matches." if result["verified"]
             else "NOT VERIFIED. Do not present this reference as checked."]
    lines += ["- " + note for note in result["notes"]]
    if result["records"]:
        lines.append("What PubMed holds:")
        lines += [format_record(r) for r in result["records"]]
    if "title_match" in result:
        lines.append("Title agreement with the record: %d%% of words." % round(100 * result["title_match"]))
    closing = footer() if result["verified"] else "Source: PubMed, retrieved %s." % _dt.date.today().isoformat()
    return "\n".join(lines + ["", closing])


# The tools, described once and offered to the model by both the chat and the MCP server ----
TOOLS = [
    {
        "name": "search",
        "description": (
            "Search PubMed (the US National Library of Medicine index of biomedical papers) and return "
            "matching citations with their real PMIDs and DOIs. Use it whenever the user asks for a "
            "reference, a PMID or DOI, or what has been published on a clinical question. The search "
            "words leave this computer: NEVER include a patient's name, number, date of birth or any "
            "other personal detail. Search for the clinical question only."),
        "schema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Search words, PubMed syntax allowed, e.g. "
                          "'dapagliflozin chronic kidney disease randomized controlled trial'."},
                "max_results": {"type": "integer", "description": "How many to return (1-20, default 8)."},
                "sort": {"type": "string", "enum": ["relevance", "date"], "description": "Default relevance."},
                "year_from": {"type": "integer", "description": "Earliest publication year (optional)."},
                "year_to": {"type": "integer", "description": "Latest publication year (optional)."},
            },
            "required": ["query"],
        },
    },
    {
        "name": "fetch",
        "description": (
            "Fetch the full PubMed record, including the abstract and any retraction notice, for up to "
            "5 PMIDs. Use it before summarising or appraising a paper found by search. An abstract is "
            "not the full paper: say so when figures matter."),
        "schema": {
            "type": "object",
            "properties": {"pmids": {"type": "array", "items": {"type": "string"},
                                     "description": "PMIDs as digit strings, e.g. ['12345678']."}},
            "required": ["pmids"],
        },
    },
    {
        "name": "check_citation",
        "description": (
            "Check whether a PMID or DOI exists and belongs to the paper it is claimed for. Use it on "
            "every reference in a draft before calling it verified, including references you wrote "
            "yourself. Give whichever of pmid, doi and title you have."),
        "schema": {
            "type": "object",
            "properties": {
                "pmid": {"type": "string", "description": "The PMID to check (digits)."},
                "doi": {"type": "string", "description": "The DOI to check."},
                "title": {"type": "string", "description": "The title the reference is claimed to have."},
            },
        },
    },
]


def call_tool(client: "PubMed", name: str, arguments: Optional[Dict[str, Any]]) -> str:
    """Run one tool and return plain text for the model. Raises PubMedError with a usable message."""
    args = arguments if isinstance(arguments, dict) else {}
    if name == "search":
        return format_search(client.search(
            args.get("query", ""), max_results=_int(args.get("max_results"), 8),
            sort=str(args.get("sort") or "relevance"),
            year_from=_int(args.get("year_from"), None), year_to=_int(args.get("year_to"), None)))
    if name == "fetch":
        asked = args.get("pmids", [])
        if isinstance(asked, (str, int)):
            asked = re.findall(r"\d+", str(asked))
        asked = [str(p).strip() for p in asked][:MAX_FETCH]
        return format_fetch(client.fetch(asked), asked)
    if name == "check_citation":
        if not any(args.get(k) for k in ("pmid", "doi", "title")):
            raise PubMedError("Give at least one of pmid, doi or title.")
        return format_check(client.check(pmid=args.get("pmid", ""), doi=args.get("doi", ""),
                                         title=args.get("title", "")))
    raise PubMedError("Unknown tool: %s" % name)


def _int(value: Any, default: Optional[int]) -> Optional[int]:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def ollama_tools(prefix: str = "pubmed_") -> List[Dict[str, Any]]:
    """The same tools in the shape Ollama's chat API expects."""
    return [{"type": "function", "function": {"name": prefix + t["name"], "description": t["description"],
                                              "parameters": t["schema"]}} for t in TOOLS]
