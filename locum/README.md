# Locum

A local assistant for a 48 GB Apple Silicon Mac, built on Ollama. It runs an open-weight model with your rules baked in, can be driven through Claude Code's own interface, and improves its own instructions through a loop that has to pass tests before any change is kept.

A locum stands in when the regular doctor is away. This one stands in for a cloud model when the work has to stay on your machine. It is competent and careful, and it is not the regular consultant: see [how it compares](docs/2026-12-06_model-comparison_v1.md).

Version 0.1.0, 6 December 2026. Standard-library Python only; nothing to install besides Ollama.

## What you get

| Part | What it is |
|---|---|
| The engine | Qwen 3.8 27B (Apache 2.0), 18 GB, run by Ollama with a 64k-token context |
| The rules | `prompt/constitution.md`: accuracy first, no invented citations, absolute risks, UK English, answer first, challenge when warranted |
| The profile | `prompt/profile.local.md`: who you are. Stays on your Mac; excluded from git |
| The lessons | `prompt/lessons.json`: short rules the assistant has earned by passing the gate |
| The tests | 31 eval cases in `evals/` covering numeracy, citations, currency, candour, appraisal, patient writing, tools and more |
| The loop | `./locum improve`: propose one change, test it, keep it only if it helps and harms nothing |
| The skills | Five starter skills in `skills/` in Claude Code's format |

## Set-up

1. Install Ollama from <https://ollama.com/download> and open it once.
2. Copy this `locum` folder to where you keep projects, for example `~/Documents/Projects/locum/`.
3. In Terminal:

   ```
   cd ~/Documents/Projects/locum
   ./install.sh
   ```

   It checks the machine, asks before the 18 GB download, builds the assistant, and measures speed and memory on your Mac.
4. Tell it who you are: copy `prompt/profile.example.md` to `prompt/profile.local.md`, edit it, then run `./locum build`.

## Using it

There are three ways in. They all use the same model and the same rules.

**Ollama app (chat).** Open Ollama and choose the model `locum`. Best for questions, drafting and pasting in documents.

**Claude Code (agent work).** `./locum code` starts Claude Code with the local model behind it: the same interface, file tools and skills you know. It runs in a separate profile (`~/.locum/claude`), so your normal Claude Code login and settings are untouched, and telemetry and update checks are switched off. Claude Code must be installed (`claude` on your path). Run `./locum code --show` to see exactly what it sets.

**Terminal chat.** `./locum chat` is a plain chat with no tools. Type `/friction <note>` in it to log a mistake.

Things to expect with Claude Code on a local model:

- It is slower than the cloud. Claude Code sends roughly 14,000 to 26,000 tokens of its own instructions before your first word, which a laptop must read each new session. The first reply can take a minute or more; later turns are quicker.
- Anthropic documents the gateway settings this uses, but does not support running Claude Code on non-Claude models. Ollama documents and maintains the integration. Rough edges are possible, and an update to either can break it.
- If you would rather use fully open-source software end to end, [OpenCode](https://opencode.ai) is the alternative: `ollama launch opencode --model locum`, with `build/AGENTS.md` copied into the folder you work in so that it picks up the same rules. I have not tested that route.

## The self-improvement loop

```
        you work ──► something goes wrong ──► ./locum friction add "one sentence"
                                                        │
                                   ./locum friction to-eval   (you approve each new test)
                                                        ▼
   ┌────────────────────────── ./locum improve ──────────────────────────┐
   │ 1. Measure the current rules on every test (the baseline).          │
   │ 2. Show the model its failures on the TRAIN tests; it proposes one  │
   │    small change to its lessons: add, revise or remove.              │
   │ 3. Measure again with the change, including HOLDOUT tests the       │
   │    proposer never saw.                                              │
   │ 4. Gate: keep it only if it fixes something, breaks nothing, and    │
   │    the holdout score does not fall. You are asked before it is kept.│
   └──────────────────────────────────────────────────────────────────────┘
                                                        │
              accepted ──► lessons.json updated, model rebuilt, change logged
              rejected ──► discarded, logged, never proposed again
```

It is recursive in a specific sense: the model that proposes each change is running on the lessons it has already earned, and every friction note you log becomes a new test that the next round must pass. It is bounded in an equally specific sense:

- It changes one file, `prompt/lessons.json`, and only through the gate. It cannot edit the core rules, the tests, the checks or its own code.
- Lessons are capped at 24, at 400 characters each. A lesson that mentions a citation identifier or tries to override the core rules is refused before testing.
- The proposer sees a plain-English statement of what was wanted, never the pattern that checks it, and never the holdout tests. That makes it harder to pass by gaming the wording.
- Every decision is written to `journal/CHANGELOG.md`. `./locum rollback` undoes the last accepted change.
- The tests talk to the model directly through Ollama. In Claude Code the same rules are appended to Claude Code's own, much longer, instructions, where a model of this size may follow them less reliably. A pass in the tests is evidence, not a guarantee, for agent sessions.
- The model's weights never change. This improves how well the model follows your conventions; it does not make the model more intelligent. Expect early gains and then a plateau, until real friction supplies new tests.

Commands:

| Command | What it does |
|---|---|
| `./locum eval` | Run the tests and show what fell short. `--show all` prints the replies |
| `./locum improve` | One round, asking before keeping a change. `--rounds 5 --auto` for an unattended run |
| `./locum improve --prune` | Test whether each lesson still earns its place; drop the ones that do not |
| `./locum friction add "..."` | Log a mistake in one sentence. No patient details |
| `./locum friction to-eval` | Draft a test from each open note. A draft is only offered to you if its checks pass on a good example and fail on a bad one |
| `./locum status` | Lessons, test counts, recent changes |
| `./locum rollback` | Undo the last accepted change |
| `./locum doctor` | Check the set-up; measure tokens per second and memory |

A full test run is 31 short tasks. My estimate, which I could not measure, is 5 to 20 minutes for the first run on this class of machine; results are cached, so only what changed is re-run. An improvement round costs one more full run.

The `log-friction` skill lets the assistant log notes itself, with your approval, when you correct it in Claude Code.

## Settings

Settings live in `locum.json` (created on first use; defaults are in `lib/locumkit/config.py`).

**Context window.** The assistant is built with 65,536 tokens. Ollama's own default on a 48 GB Mac is 32k, and its documentation advises at least 64k for agents and coding tools. `./locum doctor` reports the memory actually in use. If there is headroom, `./locum build --ctx 100000` gives longer sessions; if `doctor` warns that part of the model is on the CPU, go down: `./locum build --ctx 49152`.

**Changing the base model.** `./locum pull <tag>` then `./locum build`. The comparison document lists candidates. After a change, run `./locum eval --fresh`: lessons learned on one model may not suit another, and `./locum improve --prune` will find the ones that no longer earn their place.

**Optional Ollama tuning.** These are Ollama settings, not Locum's. Set them with `launchctl setenv NAME value` and restart Ollama.

- `OLLAMA_KEEP_ALIVE=30m` keeps the model loaded between uses (the default unloads it after 5 minutes, and reloading takes time).
- `OLLAMA_KV_CACHE_TYPE=q8_0` roughly halves the memory the context uses, at a small quality cost. Worth trying if you want a larger context.

## What has and has not been tested

Tested, in the environment where this was built (Linux, Python 3.13 and 3.9):

- 46 automated tests pass (`python3 -m unittest discover -s tests`). They cover every check, the gate, accept, reject, decline, rollback, pruning, friction-to-test, and each command.
- Each of the 31 eval cases is proved to accept a good example answer and reject a bad one.
- The whole kit was run end to end against a stand-in server that imitates Ollama's API.

Not tested, because the build environment could not reach ollama.com and has no Mac:

- Nothing has been run against a real model. The stand-in server proves the kit's logic; it says nothing about how Qwen 3.8 will score, how good its proposals will be, or how fast it runs on your Mac. `./locum doctor` and `./locum eval` will tell you on first use.
- `install.sh` was syntax-checked but not run on macOS.
- `./locum code` builds the documented settings and command; it has not been run against a live Claude Code session.
- Model tags were confirmed by web search of ollama.com, not by downloading. If a tag has changed, `./locum pull` tries the alternatives in turn and tells you.

## Limits you should know about

- **Not a medical device.** Nothing here is validated for clinical decisions. Treat every clinical statement as a draft for a clinician to verify. The core rules make the assistant say this about itself, flag doses as unverified and refuse to invent citation identifiers, and the tests check that it does; a 27B model will still make confident errors.
- **No live literature.** Run this way it has no PubMed, NICE or BNF access. It works from what you give it and from memory, and the rules require it to say which.
- **Patient data.** Local processing means nothing leaves the Mac, but identifiable patient data on a personal laptop is still a matter for your Trust's information governance rules. The rules tell the assistant to keep identifiers out of files and logs. Do not put them in friction notes: `journal/` is plain text.
- **This repository is public.** That is why your profile, journal and settings are excluded from git, and why nothing in the committed files names you or your unit.

## Folder map

```
locum                 the command
install.sh            first-time set-up on a Mac
prompt/               constitution.md (fixed rules), lessons.json (earned), profile.example.md
evals/train/          tests the proposer learns from
evals/holdout/        tests only the gate sees
skills/               five starter skills, copied into the Claude Code profile by ./locum code
lib/locumkit/         the code: checks, evals, improve, friction, launch, chat, client
tests/                automated tests and the stand-in Ollama server
docs/                 dated comparison with other local models
journal/              (created in use) change log, runs, friction notes, saved versions
build/                (created by build) system.md, AGENTS.md, Modelfile
```
