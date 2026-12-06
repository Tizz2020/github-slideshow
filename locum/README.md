# Locum

A local assistant for a 48 GB Apple Silicon Mac, built on Ollama. It runs an open-weight model with your rules built in, can be driven through Claude Code's own interface, can look references up in PubMed, and improves its own instructions through a loop that has to pass tests before any change is kept.

A locum stands in when the regular doctor is away. This one stands in for a cloud model when you are offline or the work has to stay on your machine. It is competent and careful, and it is not the regular consultant: see [how it compares](docs/2026-12-06_model-comparison_v2.md).

Version 0.2.2, 6 December 2026. Standard-library Python only; nothing to install besides Ollama.

**Keeping it only as a backup for when the internet is down?** Read [IF-OFFLINE.md](IF-OFFLINE.md) instead of this page. It is one screen long.

## What you get

| Part | What it is |
|---|---|
| The engine | Qwen 3.8 27B (Apache 2.0), a 17.7 GB download, run by Ollama with a 64k-token context |
| The rules | `prompt/constitution.md`: accuracy first, no invented citations, open the source before recommending, absolute risks, UK English, answer first, challenge when warranted |
| The profile | `prompt/profile.local.md`: who you are. Stays on your Mac; excluded from git |
| The lessons | `prompt/lessons.json`: short rules the assistant has earned by passing the gate |
| The tests | 39 eval cases in `evals/` covering numeracy, citations, look-ups, sources, register, currency, candour, appraisal, patient writing, tools and more |
| The loop | `./locum improve`: propose one change, test it, keep it only if it helps and harms nothing |
| Look-ups | PubMed search, abstracts and citation checking, in chat and in Claude Code |
| The skills | Five starter skills in `skills/` in Claude Code's format |
| Speed tools | `./locum bench` measures this Mac and tells you in seconds what to expect; `./locum warm` preloads the model |

## Set-up

1. Install Ollama from <https://ollama.com/download> and open it once.
2. Copy this `locum` folder to where you keep projects, for example `~/Documents/Projects/locum/`.
3. In Terminal:

   ```
   cd ~/Documents/Projects/locum
   ./install.sh
   ```

   It checks the machine, asks before the 17.7 GB download, builds the assistant, and measures speed and memory on your Mac.
4. Tell it who you are: copy `prompt/profile.example.md` to `prompt/profile.local.md`, edit it, then run `./locum build`.
5. Run `./locum bench` once. It takes a few minutes and replaces every speed estimate in this document with a measurement from your own machine.

## Using it

There are three ways in. They use the same model and the same rules.

| Way in | Start it with | Best for | Wait before the first word |
|---|---|---|---|
| Quick chat | `./locum chat` | A question, an appraisal of pasted text, a reference look-up | Shortest: it sends only the kit's own instructions, about 1,600 tokens |
| Ollama app | Open Ollama, choose `locum` | Ordinary chat in a window; pasting documents | About the same. No PubMed tools here |
| Claude Code | `./locum code` | Work on files and folders: drafting into documents, multi-step jobs, skills | Longest: see the next section |

**Quick chat** has PubMed look-ups switched on. When the model searches, you see a line such as `(PubMed search: ...)`. `./locum chat --no-lookups` keeps it fully offline. Type `/friction <note>` to log a mistake.

**Claude Code** runs in a separate profile (`~/.locum/claude`), so your normal Claude Code login and settings are untouched. Telemetry, update checks and background requests are switched off, and it asks before editing files or running commands. Claude Code must be installed (`claude` on your path). `./locum code --show` prints exactly what it sets.

### Speed, and why Claude Code starts in "lean" mode

A local model must read everything it is sent before it can write a word. Claude Code sends its own instructions and a description of every tool at the start of each session, so the size of that opening request decides how long you wait.

I measured what Claude Code 2.1.337 actually sends, by running it against a recording server (figures in characters; divide by about 4 for tokens):

| | Lean (the default) | Full (`./locum code --full`) |
|---|---|---|
| Instructions | 5,400 (the kit's own) | 11,500 (Claude Code's own, plus the kit's) |
| Tool descriptions | 14,100 for 10 tools | 75,400 for 28 tools |
| Environment and skills list | 2,500 | 10,700 |
| Total | about 22,000 characters, roughly 5,500 tokens | about 97,500 characters, roughly 24,000 tokens |

Lean mode replaces Claude Code's long instructions with the kit's short ones, keeps seven built-in tools (Read, Edit, Write, Bash, Glob, Grep, Skill) plus the three PubMed tools, and switches off features that add reading or make extra model calls. Full mode keeps Claude Code's own instructions and all its tools.

How many seconds that is depends on how fast your Mac reads, which I could not measure. The arithmetic is tokens divided by reading speed. If an M4 Pro reads 100 tokens a second, lean mode starts in about 55 seconds and full mode in about 4 minutes; at 200 tokens a second, about 28 seconds and 2 minutes. Both speeds are assumptions for illustration. `./locum bench` times the real thing on your Mac and saves the answer, and `./locum code` then quotes it each time it starts.

After the first reply, later turns should be much quicker, because the server keeps what it has already read and only reads what is new. `./locum bench` checks that this is working.

Three habits keep it quick:

- Run `./locum warm` before you start. It loads the model into memory, which otherwise costs extra seconds on the first request, and keeps it there for two hours.
- Use `./locum chat` for questions and Claude Code for jobs that need files.
- Keep one session going for one task, instead of opening new sessions.

Other things to expect with Claude Code on a local model:

- Anthropic documents the gateway settings this uses, but does not support running Claude Code on non-Claude models. Ollama documents and maintains the integration. Rough edges are possible, and an update to either can break it.
- Lean mode drops Claude Code's own guidance on how to use its tools. The kit's short replacement covers the essentials. If the model handles tools clumsily, compare with `--full`.
- If you would rather use fully open-source software end to end, [OpenCode](https://opencode.ai) is the alternative: `ollama launch opencode --model locum`, with `build/AGENTS.md` copied into the folder you work in. I have not tested that route.

### In the Claude desktop app

The desktop app cannot run one session on the local model while the rest of the app stays on your Claude account. It is all or nothing, through a developer setting, and I could not test it because the build environment has no desktop app. What follows is from Anthropic's documentation as it stood on 6 December 2026 ([desktop](https://code.claude.com/docs/en/desktop), [gateway set-up](https://claude.com/docs/third-party/claude-desktop/gateway), [Code sessions on a third-party provider](https://claude.com/docs/third-party/claude-desktop/code)).

- When you are signed in with a Claude account, the app gives every local Code session Anthropic's server address itself. An address set by `./locum code`, in a settings file or in your shell is ignored. A folder of settings therefore cannot make a desktop session local.
- The app has its own setting for sending its work to a different server, called third-party inference. With it switched on, Chat, Cowork and Code all use that server, and Anthropic's cloud environments and Remote Control are not offered.
- The documentation describes this for company gateways. It does not mention Ollama or local models.

That leaves two options.

**Option 1, recommended: keep the desktop app as it is and use the terminal for Locum.** `./locum code` gives you the same Claude Code, in a Terminal window, on the local model. Your desktop app keeps working on your Claude account. This is the route tested here.

**Option 2, experimental: switch the whole desktop app to the local model.**

1. `./locum warm`, so the model is loaded.
2. `./locum workspace`. This makes `~/Documents/Projects/locum-work`, a folder holding the rules, the PubMed tools, the skills and the short tool list as settings files. The desktop app cannot be given command-line options, so this folder is how those reach it.
3. In the Claude desktop app: Help > Troubleshooting > Enable Developer Mode. Then Developer > Configure Third-Party Inference.
4. Set the inference provider to Gateway. Gateway base URL: `http://localhost:11434`, with no `/v1` on the end. Credential: a static API key; Ollama ignores it, so enter a placeholder such as `ollama`. Models: `locum:latest`. The app hides model names that do not look like Claude's unless you list them.
5. Start a local session in the Code tab and choose the `locum-work` folder.
6. Check it is local: quit Ollama and send a message. It must fail. If you get an answer, the session is not running on your Mac.
7. To go back to your Claude account, remove the third-party configuration in the same window and restart the app.

What I do not know about option 2: whether Ollama accepts everything the desktop app sends, whether the app makes background requests for models Ollama does not have, and how the app behaves offline in this state. Treat the first attempt as an experiment on a day when you do not need the app for anything else.

The workspace folder also works without the desktop app: `cd ~/Documents/Projects/locum-work && claude` in Terminal starts a local session with no further set-up. That was tested here with Claude Code 2.1.337. Unlike `./locum code`, a session started this way uses your normal Claude Code profile: it adds the folder to that profile's trusted folders and keeps its history there. If you want your normal set-up left exactly as it is, use `./locum code` and do not make a workspace. As a second line of defence, the folder's rules tell any cloud model that finds itself there to open with a warning that the session is not local.

## Look-ups in PubMed

The model runs on your Mac. A look-up sends only the search words to PubMed, the US National Library of Medicine's index, through its public service. Three tools are offered to the model:

| Tool | What it does |
|---|---|
| `search` | Finds papers and returns citations with their real PMIDs and DOIs |
| `fetch` | Returns the abstract, publication type and any retraction notice |
| `check_citation` | Confirms that a PMID or DOI exists and belongs to the paper it is claimed for. It reports a mismatch when a real identifier sits on the wrong paper |

You can use them yourself, without the model:

```
./locum pubmed search dapagliflozin chronic kidney disease randomized trial
./locum pubmed check --pmid 32970396 --doi 10.1056/NEJMoa2024816
./locum pubmed fetch 32970396
```

What to know:

- **No patient details in a search.** The rules tell the model this, and the kit refuses to send a search containing an NHS-number-like figure, a date-of-birth label, a UK postcode or a titled name. That filter catches the obvious cases only. It does not replace your own care.
- **Offline, look-ups fail plainly.** The model is told nothing was checked and that it must not supply identifiers from memory. Tests cover this.
- **An abstract is not the paper.** The tools return what PubMed holds. Figures from the full text still need the full text.
- **PubMed only.** There is no NICE, BNF, Cochrane or full-text access. Guideline content and doses remain "from memory, check the source".
- No email address or name is sent to PubMed. NCBI prefers automated clients to give a contact address; if you want to, set `pubmed.email` in `locum.json`.
- To switch look-ups off entirely, set `"pubmed": {"enabled": false}` in `locum.json`.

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
- The tests talk to the model directly through Ollama. A pass in the tests is evidence, not a guarantee, for agent sessions.
- The model's weights never change. This improves how well the model follows your conventions; it does not make the model more intelligent. Expect early gains and then a plateau, until real friction supplies new tests.

## Commands

| Command | What it does |
|---|---|
| `./locum chat` | Quick chat with PubMed look-ups. `--no-lookups` to stay offline |
| `./locum code` | Claude Code on the local model, lean mode. `--full` for Claude Code's own instructions and tools; `--show` to print the settings |
| `./locum workspace` | Make a folder whose settings files carry the whole set-up, for the desktop app (with the step above) or for plain `claude` in Terminal |
| `./locum warm` | Load the model now and keep it in memory (`--keep 4h` to change how long) |
| `./locum bench` | Measure loading, reading and writing speed, and the Claude Code start-up time, on this Mac. `--model <tag>` measures another downloaded model for comparison |
| `./locum pubmed search` (or `fetch`, `check`) | Look something up yourself |
| `./locum eval` | Run the tests and show what fell short. `--show all` prints the replies |
| `./locum improve` | One round, asking before keeping a change. `--rounds 5 --auto` for an unattended run |
| `./locum improve --prune` | Test whether each lesson still earns its place; drop the ones that do not |
| `./locum friction add "..."` | Log a mistake in one sentence. No patient details |
| `./locum friction to-eval` | Draft a test from each open note. A draft is only offered to you if its checks pass on a good example and fail on a bad one |
| `./locum status` | Lessons, test counts, recent changes |
| `./locum rollback` | Undo the last accepted change |
| `./locum doctor` | Check the set-up, with a short speed and memory check |

A full test run is 39 short tasks. My estimate, which I could not measure, is 10 to 25 minutes for the first run on an M4 Pro; results are cached, so only what changed is re-run. An improvement round costs one more full run, so it suits a lunch break or overnight (`--rounds 5 --auto`).

The `log-friction` skill lets the assistant log notes itself, with your approval, when you correct it in Claude Code.

## Settings

Settings live in `locum.json` (created on first use; defaults are in `lib/locumkit/config.py`).

**Context window.** The assistant is built with 65,536 tokens. Ollama's own default on a 48 GB Mac is 32k, and its documentation advises at least 64k for agents and coding tools. `./locum doctor` reports the memory actually in use. If there is headroom, `./locum build --ctx 100000` gives longer sessions; if `doctor` warns that part of the model is on the CPU, go down: `./locum build --ctx 49152`.

**Changing the base model.** `./locum pull <tag>` then `./locum build`. The comparison document lists candidates. After a change, run `./locum eval --fresh`: lessons learned on one model may not suit another, and `./locum improve --prune` will find the ones that no longer earn their place. To compare speed before committing, `./locum bench --model <tag>`.

**Claude Code start-up.** `"agent": {"mode": "full"}` makes full mode the default. `"agent": {"tools": "Read,Edit,Write,Glob,Grep"}` changes the lean tool list; fewer tools means less to read.

**A different model server for Claude Code.** `"agent": {"host": "http://127.0.0.1:8000", "model": "<name>"}` points `./locum code` at any local server that speaks the Anthropic message format. One reason to try this is a server that keeps its reading cache on disk between sessions, which its makers say cuts the wait at the start of a session to a few seconds (oMLX is one; I have not tested it). The tests and the improvement loop still use Ollama.

**Optional Ollama tuning.** These are Ollama settings, not Locum's. Set them with `launchctl setenv NAME value` and restart Ollama.

- `OLLAMA_KEEP_ALIVE=2h` keeps the model loaded between uses (the default unloads it after 5 minutes).
- `OLLAMA_KV_CACHE_TYPE=q8_0` roughly halves the memory the context uses, at a small quality cost. Worth trying if you want a larger context.

## What has and has not been tested

Tested in the environment where this was built (Linux, Python 3.13 and 3.9, 6 December 2026):

- 70 automated tests pass (`python3 -m unittest discover -s tests`). They cover every check, the gate, accept, reject, decline, rollback, pruning, friction-to-test, look-ups, the MCP server, the benchmark sums and each command.
- Each of the 39 eval cases is proved to accept a good example answer and reject a bad one.
- **Claude Code itself, version 2.1.337**, was started with exactly the settings `./locum code` uses, against a server that records requests and gives a fixed one-word reply. In lean and full mode, scripted and interactive, it started, sent one request, connected to the PubMed tool server and showed the reply. It also started and replied with the network completely cut off. The sizes in the table above come from these runs.
- **A workspace folder** made by `./locum workspace` was opened with Claude Code 2.1.337 in the terminal, scripted and interactive, with no options and a clean environment. The requests went to the local server with the rules, the short tool list and the PubMed tools.
- **PubMed look-ups** were run against the live service: search, fetch, and citation checks that correctly confirmed a real PMID and DOI pair and correctly rejected a non-existent PMID, a wrong DOI and a wrong title.
- **Model tags and sizes** were read from Ollama's registry on 6 December 2026.

Not tested, because the build environment has no Mac and cannot run Ollama:

- **Nothing has been run against a real model.** The stand-in servers prove the kit's logic and what Claude Code sends. They say nothing about how Qwen 3.8 will score on the tests, how well it uses tools, how good its proposals will be, or how fast it runs. `./locum bench` and `./locum eval` tell you on first use.
- Whether Ollama accepts every field Claude Code 2.1.337 sends. `./locum bench` replays a real Claude Code request to Ollama and reports any refusal.
- Whether Ollama reuses its cache between Claude Code turns. There are public reports of cases where it does not. `./locum bench` reports a repeat time so you can see.
- **The Claude desktop app.** Nothing about it was run. The section above is from Anthropic's documentation.
- `install.sh` was syntax-checked but not run on macOS.
- The Claude Code runs above were on Linux. Sizes on macOS may differ a little.

## Limits you should know about

- **Not a medical device.** Nothing here is validated for clinical decisions. Treat every clinical statement as a draft for a clinician to verify. The core rules make the assistant say this about itself, flag doses as unverified and refuse to invent citation identifiers, and the tests check that it does; a 27B model will still make confident errors.
- **It is slower than the cloud and has a shorter memory.** 64k tokens is perhaps 100 pages of text including everything it reads and writes in a session. Long documents need to be worked through in sections.
- **Look-ups are PubMed only.** No guideline, formulary or full-text access.
- **Patient data.** Local processing means nothing leaves the Mac except PubMed search words, but identifiable patient data on a personal laptop is still a matter for your Trust's information governance rules. The rules tell the assistant to keep identifiers out of files and logs. Do not put them in friction notes: `journal/` is plain text.
- **This repository is public.** That is why your profile, journal and settings are excluded from git, and why nothing in the committed files names you or your unit.

## Folder map

```
locum                 the command
IF-OFFLINE.md         one page: how to start it when the internet is down
install.sh            first-time set-up on a Mac
prompt/               constitution.md (fixed rules), lessons.json (earned), profile.example.md
evals/train/          tests the proposer learns from
evals/holdout/        tests only the gate sees
skills/               five starter skills, copied into the Claude Code profile by ./locum code
lib/locumkit/         the code: checks, evals, improve, friction, launch, probe, bench, pubmed, chat, client
tests/                automated tests and the stand-in Ollama server
docs/                 comparison with other local models; the prompt for gathering your work profile
journal/              (created in use) change log, runs, friction notes, saved versions, bench results
build/                (created by build) system.md, agent.md, mcp.json, AGENTS.md, Modelfile
```
