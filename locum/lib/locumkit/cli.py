"""Command line: ./locum <command>."""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import List, Optional

from . import __version__, bench, chat, friction, improve, launch, pubmed
from .client import Ollama, OllamaError, reply_text, speeds
from .compose import compose, load_lessons, write_build
from .config import Kit
from .evals import format_failures, format_summary, load_cases, run_suite, save_run


def _client(kit: Kit) -> Ollama:
    return Ollama(kit.cfg["ollama_host"], timeout=float(kit.cfg["eval"]["timeout_s"]))


def _gb(n: float) -> str:
    return "%.1f GB" % (n / 1e9)


# pull ---------------------------------------------------------------------------------
def cmd_pull(kit: Kit, args) -> int:
    client = _client(kit)
    candidates = [args.model] if args.model else list(kit.cfg["base_candidates"])
    for name in candidates:
        if client.has_model(name):
            print("%s is already downloaded." % name)
            kit.save_setting("base_model", name)
            return 0
    for name in candidates:
        print("Downloading %s (this is large; it resumes if interrupted)..." % name)
        try:
            last = ""
            for event in client.pull(name):
                status = event.get("status", "")
                if event.get("total") and event.get("completed") is not None:
                    line = "  %s  %s / %s" % (status[:28], _gb(event["completed"]), _gb(event["total"]))
                    sys.stdout.write("\r" + line.ljust(70))
                    sys.stdout.flush()
                elif status != last:
                    sys.stdout.write("\n  " + status)
                    sys.stdout.flush()
                last = status
            print("\nDownloaded %s." % name)
            kit.save_setting("base_model", name)
            return 0
        except OllamaError as exc:
            print("\n  Could not download %s: %s" % (name, exc))
    print("\nNone of the candidate models could be downloaded. Check https://ollama.com/library for the\n"
          "current tag, then run:  ./locum pull <tag>")
    return 1


# build --------------------------------------------------------------------------------
def build(kit: Kit, client: Ollama, quiet: bool = False) -> None:
    files = write_build(kit)
    system = files["system"].read_text(encoding="utf-8")
    client.create(kit.cfg["model_name"], kit.cfg["base_model"], system, {"num_ctx": int(kit.cfg["num_ctx"])})
    if not quiet:
        print("Built `%s` from %s: context %d tokens, %d lessons, instructions %d characters."
              % (kit.cfg["model_name"], kit.cfg["base_model"], int(kit.cfg["num_ctx"]),
                 len(load_lessons(kit)), len(system)))
        updated = launch.sync_workspaces(kit)
        if updated:
            print("Updated %d workspace folder(s) with the current rules." % len(updated))
        if not kit.profile.exists():
            print("Note: prompt/profile.local.md does not exist yet, so the assistant knows nothing about you.\n"
                  "      Copy prompt/profile.example.md to prompt/profile.local.md, edit it, and rebuild.")


def cmd_build(kit: Kit, args) -> int:
    if args.ctx:
        kit.save_setting("num_ctx", int(args.ctx))
    client = _client(kit)
    if not client.has_model(kit.cfg["base_model"]):
        print("The base model %s is not downloaded yet. Run:  ./locum pull" % kit.cfg["base_model"])
        return 1
    build(kit, client)
    return 0


# doctor -------------------------------------------------------------------------------
def cmd_doctor(kit: Kit, args) -> int:
    client = _client(kit)
    ok = True
    try:
        print("Ollama server:   %s (version %s)" % (kit.cfg["ollama_host"], client.version()))
    except OllamaError as exc:
        print("Ollama server:   NOT REACHABLE. %s" % exc)
        return 1
    base, name = kit.cfg["base_model"], kit.cfg["model_name"]
    have_base, have_model = client.has_model(base), client.has_model(name)
    print("Base model:      %s %s" % (base, "(downloaded)" if have_base else "(MISSING: run ./locum pull)"))
    print("Assistant model: %s %s" % (name, "(built)" if have_model else "(MISSING: run ./locum build)"))
    print("Profile:         %s" % ("prompt/profile.local.md" if kit.profile.exists() else "not set up (optional)"))
    print("Lessons:         %d" % len(load_lessons(kit)))
    if not (have_base and have_model):
        return 1
    if args.quick:
        return 0
    print("\nSpeed test (loads the model with its full %d-token context; the first run is slow)..."
          % int(kit.cfg["num_ctx"]))
    started = time.time()
    response = client.chat(
        name,
        [{"role": "user", "content": "In about 120 words, explain what a number needed to treat is."}],
        options={"num_predict": 220, "temperature": 0},
        think=False,
        keep_alive="30m",
    )
    rate = speeds(response)
    print("  reply:   %s..." % " ".join(reply_text(response).split())[:90])
    print("  total %.0f s; reading the prompt %s; writing %s"
          % (time.time() - started,
             "%.0f tokens/s" % rate["prompt_tok_s"] if "prompt_tok_s" in rate else "n/a",
             "%.1f tokens/s" % rate["reply_tok_s"] if "reply_tok_s" in rate else "n/a"))
    for running in client.running():
        if running.get("name", "").split(":")[0] != name.split(":")[0]:
            continue
        size, vram = running.get("size", 0), running.get("size_vram", 0)
        print("  memory in use: %s, of which %s on the GPU%s"
              % (_gb(size), _gb(vram),
                 "" if not running.get("context_length") else "; context %d" % running["context_length"]))
        if size and vram < 0.98 * size:
            ok = False
            print("  WARNING: part of the model is running on the CPU, which is far slower.\n"
                  "  Rebuild with a smaller context, e.g.  ./locum build --ctx 49152")
        if running.get("context_length") and running["context_length"] < int(kit.cfg["num_ctx"]):
            ok = False
            print("  WARNING: Ollama loaded a smaller context than requested.")
    if "reply_tok_s" in rate and rate["reply_tok_s"] < 6:
        print("  NOTE: under 6 tokens/s will feel slow in an agent. Close other heavy apps, or try a\n"
              "  mixture-of-experts base model (see docs) which trades some quality for speed.")
    return 0 if ok else 1


# eval ---------------------------------------------------------------------------------
def _progress(result, cached):
    mark = "✓" if result["passed"] else "✗"
    note = "cached" if cached else "%.0fs" % result["seconds"]
    print("  %s %-34s %-8s %s" % (mark, result["id"], result["split"], note))


def cmd_eval(kit: Kit, args) -> int:
    client = _client(kit)
    cases = load_cases(kit, args.split)
    if args.only:
        cases = [c for c in cases if args.only in c["id"] or args.only == c["family"]]
    if not cases:
        print("No eval cases match.")
        return 1
    print("Running %d cases on %s with the current instructions..." % (len(cases), kit.cfg["base_model"]))
    suite = run_suite(kit, client, compose(kit), cases, label="eval", use_cache=not args.fresh,
                      progress=_progress)
    print("\n" + format_summary(suite))
    failures = format_failures(suite)
    if failures:
        print("\nWhat fell short:\n" + failures)
    if args.show:
        for result in suite["results"]:
            if args.show in ("all", result["id"]):
                print("\n===== %s =====\n%s" % (result["id"], result["reply"] or json.dumps(result["tool_calls"])))
    print("\nSaved to %s" % save_run(kit, suite).relative_to(kit.root))
    return 0


# improve ------------------------------------------------------------------------------
def cmd_improve(kit: Kit, args) -> int:
    client = _client(kit)
    if args.prune:
        removed = improve.prune(kit, client, auto=args.auto)
        print("Removed %d lesson(s)." % len(removed))
        if removed and not args.no_build:
            build(kit, client)
        return 0
    accepted = 0
    for round_no in range(1, args.rounds + 1):
        print("\n===== Improvement round %d of %d =====" % (round_no, args.rounds))
        outcome, _details = improve.improve_round(kit, client, auto=args.auto)
        if outcome == "clean":
            print("\nEvery train case passes: there is nothing for the loop to learn from.\n"
                  "Log what goes wrong in real use (./locum friction add \"...\") and turn it into new cases.")
            break
        if outcome == "accepted":
            accepted += 1
        if outcome == "no-proposal":
            break
    if accepted and not args.no_build:
        print()
        build(kit, client)
    print("\n%d change(s) accepted. History: journal/CHANGELOG.md. Undo the last one with ./locum rollback."
          % accepted)
    return 0


def cmd_rollback(kit: Kit, args) -> int:
    restored = improve.rollback(kit)
    if not restored:
        print("Nothing to roll back.")
        return 1
    print("Restored the lessons from %s." % restored)
    if not args.no_build:
        try:
            build(kit, _client(kit))
        except OllamaError as exc:
            print("Lessons restored, but the model was not rebuilt: %s\nRun ./locum build when Ollama is up." % exc)
    return 0


# friction -----------------------------------------------------------------------------
def cmd_friction(kit: Kit, args) -> int:
    if args.action == "add":
        row = friction.add(kit, " ".join(args.text))
        print("Logged %s. Turn it into a test with:  ./locum friction to-eval %s" % (row["id"], row["id"]))
        return 0
    rows = friction.load(kit)
    if args.action == "list":
        if not rows:
            print("No friction notes yet.")
        for row in rows:
            print("%s  %-9s %s  %s" % (row["id"], row["status"], row["when"][:10], row["text"]))
        return 0
    # to-eval
    wanted = [r for r in rows if r["status"] == "open" and (not args.text or r["id"] in args.text)]
    if not wanted:
        print("No open friction notes to convert.")
        return 0
    client = _client(kit)
    existing = [c["id"] for c in load_cases(kit)]
    for position, note in enumerate(wanted):
        print("\n%s: %s" % (note["id"], note["text"]))
        case, problems = None, ["no draft"]
        for attempt in range(1, 4):
            try:
                case = friction.draft_case(kit, client, note)
            except OllamaError as exc:
                problems = [str(exc)]
                continue
            problems = friction.vet_case(case, existing)
            if not problems:
                break
            print("  draft %d discarded: %s" % (attempt, "; ".join(problems)))
        if problems or case is None:
            print("  Could not draft a sound test for this note. It stays open; consider rewording it.")
            continue
        print("  Drafted test (its checks pass on the good example and fail on the bad one):")
        print(friction.describe_case(case))
        # Roughly one case in three goes to holdout, so the gate keeps unseen material.
        default = "holdout" if (len(existing) + position) % 3 == 2 else "train"
        answer = input("  Install it? [t]rain / [h]oldout / [n]o (default: %s) " % default).strip().lower()
        split = {"t": "train", "h": "holdout", "": default}.get(answer[:1] if answer else "", None)
        if answer[:1] == "n" or split is None:
            print("  Not installed.")
            continue
        path = friction.install_case(kit, case, split)
        friction.set_status(kit, note["id"], "converted", case["id"])
        existing.append(case["id"])
        print("  Installed %s" % Path(path).relative_to(kit.root))
    return 0


# status -------------------------------------------------------------------------------
def cmd_status(kit: Kit, args) -> int:
    lessons = load_lessons(kit)
    cases = load_cases(kit)
    print("locum %s — base %s, context %d" % (__version__, kit.cfg["base_model"], int(kit.cfg["num_ctx"])))
    print("Eval cases: %d train, %d holdout" % (sum(c["split"] == "train" for c in cases),
                                                sum(c["split"] == "holdout" for c in cases)))
    open_notes = [r for r in friction.load(kit) if r["status"] == "open"]
    print("Friction notes waiting: %d" % len(open_notes))
    print("Lessons (%d of at most %d):" % (len(lessons), int(kit.cfg["improve"]["max_lessons"])))
    for lesson in lessons:
        print("  [%s] %s" % (lesson["id"], lesson["text"]))
    log = kit.journal / "CHANGELOG.md"
    if log.exists():
        headings = [l for l in log.read_text(encoding="utf-8").splitlines() if l.startswith("## ")]
        print("Recent changes:")
        for line in headings[-5:]:
            print("  " + line[3:])
    return 0


def cmd_chat(kit: Kit, args) -> int:
    return chat.run(kit, _client(kit), lookups=not args.no_lookups)


# speed --------------------------------------------------------------------------------
def cmd_warm(kit: Kit, args) -> int:
    client = _client(kit)
    name = kit.cfg["model_name"]
    if not client.has_model(name):
        print("The assistant has not been built yet. Run:  ./locum build")
        return 1
    started = time.time()
    client.load(name, keep_alive=args.keep, timeout=900)
    print("`%s` is loaded (%.0f s) and will stay in memory for %s after its last use."
          % (name, time.time() - started, args.keep))
    return 0


def cmd_bench(kit: Kit, args) -> int:
    client = _client(kit)
    model = args.model or kit.cfg["model_name"]
    if not client.has_model(model):
        print("%s is not available in Ollama. Run ./locum pull %s (or ./locum build for the assistant)."
              % (model, model))
        return 1
    print("Measuring %s. This takes a few minutes and uses the whole machine; close other heavy apps.\n" % model)
    result = bench.run(kit, client, model=args.model, tokens=args.tokens, with_agent=not args.no_agent,
                       replay_full=args.full)
    print(bench.verdict(result))
    if not args.model:
        print("\nSaved to journal/bench.json; `./locum code` will quote the start-up time from it.")
    return 0


# look-ups -----------------------------------------------------------------------------
def cmd_pubmed(kit: Kit, args) -> int:
    settings = kit.cfg.get("pubmed", {})
    source = pubmed.PubMed(email=str(settings.get("email") or ""), api_key=str(settings.get("api_key") or ""))
    try:
        if args.action == "search":
            print(pubmed.format_search(source.search(" ".join(args.words), max_results=args.max)))
        elif args.action == "fetch":
            print(pubmed.format_fetch(source.fetch(args.words), list(args.words)))
        else:
            if not (args.pmid or args.doi or args.words):
                print("Give --pmid, --doi, or the title as words.")
                return 1
            print(pubmed.format_check(source.check(pmid=args.pmid or "", doi=args.doi or "",
                                                   title=" ".join(args.words))))
    except pubmed.PubMedError as exc:
        print(str(exc))
        return 1
    return 0


def cmd_code(kit: Kit, args) -> int:
    return launch.run(kit, args.extra, show_only=args.show, full=args.full)


def cmd_workspace(kit: Kit, args) -> int:
    mode = launch.mode_of(kit, args.full)
    made = launch.write_workspace(kit, Path(args.folder).expanduser(), mode)
    folder = made["folder"]
    name = kit.cfg.get("agent", {}).get("model") or kit.cfg["model_name"]
    print("""%s is now a Locum workspace (%s mode).
It holds the rules, the PubMed tools, the skills and the short tool list as settings files.

TERMINAL: this folder is all you need.
  cd "%s" && claude
  A session started here talks to the local model `%s`. Sessions started in any other
  folder are unaffected and use your normal Claude account.

CLAUDE DESKTOP APP: this folder is NOT enough on its own.
  The desktop app chooses the model server itself and ignores the address in this folder.
  Opened here without further set-up, a desktop session runs on Anthropic's cloud, not locally.
  To use the local model in the desktop app you must first switch the whole app to it
  (Developer > Configure Third-Party Inference). README.md, "In the Claude desktop app",
  has the steps and what you give up while it is switched.

NOTE: unlike `./locum code`, a session started in this folder uses your normal Claude Code
profile (it is added to that profile's trusted folders, and its history is kept there).

CHECK before you rely on any session being local: quit Ollama and send a message.
It must fail. If you get an answer, that session is NOT running on this computer.

The first time, Claude Code asks whether you trust the folder: say yes."""
          % (folder, mode, folder, name))
    return 0


def cmd_pubmed_mcp(kit: Kit, args) -> int:
    from . import pubmed_mcp
    return pubmed_mcp.main(kit)


# parser -------------------------------------------------------------------------------
def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="locum", description="A local, self-improving assistant on Ollama.")
    p.add_argument("--version", action="version", version="locum " + __version__)
    sub = p.add_subparsers(dest="command")

    s = sub.add_parser("pull", help="download the base model")
    s.add_argument("model", nargs="?", help="an Ollama tag; default tries the configured candidates")
    s.set_defaults(fn=cmd_pull)

    s = sub.add_parser("build", help="(re)create the assistant model from prompt/")
    s.add_argument("--ctx", type=int, help="context window in tokens (saved to locum.json)")
    s.set_defaults(fn=cmd_build)

    s = sub.add_parser("doctor", help="check the setup and measure speed and memory")
    s.add_argument("--quick", action="store_true", help="skip the speed test")
    s.set_defaults(fn=cmd_doctor)

    s = sub.add_parser("chat", help="quick terminal chat, with PubMed look-ups")
    s.add_argument("--no-lookups", action="store_true", help="stay fully offline: no PubMed tools")
    s.set_defaults(fn=cmd_chat)

    s = sub.add_parser("warm", help="load the model now so the first reply is not delayed")
    s.add_argument("--keep", default="2h", help="how long it stays loaded after its last use (default 2h)")
    s.set_defaults(fn=cmd_warm)

    s = sub.add_parser("bench", help="measure speed here and what Claude Code costs to start")
    s.add_argument("--model", help="measure another downloaded model instead of the assistant")
    s.add_argument("--tokens", type=int, default=4000, help="size of the reading test (default 4000)")
    s.add_argument("--no-agent", action="store_true", help="skip the Claude Code start-up measurement")
    s.add_argument("--full", action="store_true", help="also time full mode directly (can take minutes)")
    s.set_defaults(fn=cmd_bench)

    s = sub.add_parser("pubmed", help="look something up in PubMed yourself, without the model")
    s.add_argument("action", choices=["search", "fetch", "check"])
    s.add_argument("words", nargs="*", help="search words, PMIDs to fetch, or a title to check")
    s.add_argument("--pmid")
    s.add_argument("--doi")
    s.add_argument("--max", type=int, default=8)
    s.set_defaults(fn=cmd_pubmed)

    s = sub.add_parser("code", help="start Claude Code on the local model")
    s.add_argument("--show", action="store_true", help="print the settings and command instead of starting")
    s.add_argument("--full", action="store_true",
                   help="use Claude Code's own full instructions and tools (slower to start)")
    s.add_argument("extra", nargs=argparse.REMAINDER, help="extra arguments passed to claude")
    s.set_defaults(fn=cmd_code)

    s = sub.add_parser("eval", help="run the eval cases")
    s.add_argument("--split", choices=["train", "holdout"])
    s.add_argument("--only", help="run cases whose id contains this, or whose family equals it")
    s.add_argument("--fresh", action="store_true", help="ignore cached results")
    s.add_argument("--show", metavar="ID|all", help="print the model's replies")
    s.set_defaults(fn=cmd_eval)

    s = sub.add_parser("improve", help="run the self-improvement loop")
    s.add_argument("--rounds", type=int, default=1)
    s.add_argument("--auto", action="store_true", help="keep changes that pass the gate without asking")
    s.add_argument("--prune", action="store_true", help="instead, test whether each lesson still earns its place")
    s.add_argument("--no-build", action="store_true", help="do not rebuild the model afterwards")
    s.set_defaults(fn=cmd_improve)

    s = sub.add_parser("rollback", help="undo the last accepted change")
    s.add_argument("--no-build", action="store_true")
    s.set_defaults(fn=cmd_rollback)

    s = sub.add_parser("friction", help="log what went wrong; turn notes into tests")
    s.add_argument("action", choices=["add", "list", "to-eval"])
    s.add_argument("text", nargs="*", help="the note (add) or note ids (to-eval)")
    s.set_defaults(fn=cmd_friction)

    s = sub.add_parser("status", help="lessons, cases and recent changes")
    s.set_defaults(fn=cmd_status)

    s = sub.add_parser("workspace", help="make a folder that runs on the local model in the Claude "
                                         "desktop app, an editor or the terminal")
    s.add_argument("folder", nargs="?", default=launch.DEFAULT_WORKSPACE,
                   help="default: %s" % launch.DEFAULT_WORKSPACE)
    s.add_argument("--full", action="store_true", help="keep Claude Code's full tool list")
    s.set_defaults(fn=cmd_workspace)

    s = sub.add_parser("pubmed-mcp")  # started by Claude Code, not by hand
    s.set_defaults(fn=cmd_pubmed_mcp)
    return p


def main(argv: Optional[List[str]] = None, root: Optional[Path] = None) -> int:
    args = parser().parse_args(argv)
    if not getattr(args, "fn", None):
        parser().print_help()
        return 0
    kit = Kit(root or Path(__file__).resolve().parents[2])
    try:
        return int(args.fn(kit, args) or 0)
    except OllamaError as exc:
        print("Error: %s" % exc)
        return 1
    except (FileNotFoundError, ValueError) as exc:
        print("Error: %s" % exc)
        return 1
    except KeyboardInterrupt:
        print("\nStopped.")
        return 130
