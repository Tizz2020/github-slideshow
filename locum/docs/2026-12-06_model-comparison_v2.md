# How Locum compares with other local models

Version 2, 6 December 2026. This field moves monthly: Qwen 4 and MedGemma 2 were both released in the three days before this was written. Check the date before relying on it.

Changed since version 1: model sizes are now read from Ollama's registry instead of search results; Claude Code's start-up cost is measured instead of quoted; a section on speed and on running larger models from the SSD is added; the assistant now has PubMed look-ups.

## Bottom line

Locum is Qwen 3.8 27B with your rules, a 64k context, PubMed look-ups, a test suite and an improvement loop around it. Its raw ability is exactly that of Qwen 3.8 27B: the loop improves how reliably it follows your conventions, not how clever it is. On the evidence available, Qwen 3.8 27B is the strongest general agentic model that fits a 48 GB Mac with room for a working context. It sits well below current cloud Claude models.

## How the evidence was gathered

Sizes and tags were read from Ollama's registry on 6 December 2026. Everything else came from web searches run the same day. The build environment could not open Hugging Face or the official leaderboards, so:

- **Sizes and tags** are exact for the tags named: they are the download sizes the registry reports, including the vision component where a model has one.
- **Benchmark figures** are mostly vendor-reported and relayed by secondary sites. Different vendors use different harnesses and benchmark versions. I have not verified any of them against an official leaderboard. Use them for rank order, not for precise gaps.
- **Speed figures** found online for these Macs were estimates from aggregator sites, so none are quoted as fact. `./locum bench` measures yours.
- **What Claude Code sends** was measured by running Claude Code 2.1.337 against a recording server.
- No model was run. No model in this table was tested by me.

## The candidates on a 48 GB Mac

Ollama can use roughly 36 GB of a 48 GB Mac's memory for the model. The model file and its context both have to fit inside that.

| Model | Maker, licence | Size (4-bit, Ollama) | Fits with 64k context? | What it is good for | Verdict |
|---|---|---|---|---|---|
| **Qwen 3.8 27B** (`qwen3.8:27b-q4_K_M`) | Alibaba, Apache 2.0 | 17.7 GB | Yes | General agent work: tools, thinking mode, vision, 256k native context. Best reported agentic scores in this size class | **Chosen** |
| Qwen 4 35B-A3B (`qwen4:35b-a3b`) | Alibaba, reported Apache 2.0 | 37.0 GB | No | Newest Qwen (3 or 4 Dec 2026), 1M context | Too large: the file alone fills the memory Ollama can use. Revisit on a 64 GB machine, or if smaller Qwen 4 models are released as Alibaba has said they will be |
| Gemma 4 31B (`gemma4:31b`) | Google, Apache 2.0 | 20.4 GB | Yes | Text, image and audio input; tool calling | Fallback. Clearly lower reported agentic scores than Qwen 3.8. Worth having as a second opinion from a different lineage |
| Gemma 4 26B, mixture of experts (`gemma4:26b`) | Google, Apache 2.0 | 18.7 GB | Yes | Faster than the 31B | Lower capability; consider only if speed matters more than quality |
| Laguna XS 2.1 | Poolside; licence reported inconsistently | 33B mixture of experts; 4-bit size not confirmed | Probably | Coding specialist with strong reported SWE-bench Verified | Your work is mostly documents and appraisal, not software. A sensible second model if you start doing a lot of coding |
| Muse Glimmer 30B | Meta, Apache 2.0 | Under 20 GB | Memory yes, context no | Tool use and planning | Its context is 32,768 tokens. Claude Code in full mode sends about 24,000 tokens before your first word (measured); only lean mode would leave room to work. No Ollama library listing found |
| MedGemma 2 26B (`medgemma2:26b`) | Google, HAI-DEF terms (not Apache) | 18.7 GB | Yes | Medical tuning, clinical tool calling | See below |
| gpt-oss 20B (`gpt-oss:20b`) | OpenAI, Apache 2.0 | 13.8 GB | Yes | The model Ollama's own Claude Code guide recommended in January 2026 | Older (August 2025) and smaller. A reasonable low-memory fallback |

## Reported benchmark figures

Read these across a row only where the benchmark and version match.

| Model | SWE-bench Pro | SWE-bench Verified | Terminal-Bench |
|---|---|---|---|
| Qwen 3.8 27B | 61.7 (vendor) | not found | 73.0 on v2.1 (vendor) |
| Gemma 4 31B | 36.9 (from a third party's model card) | 52.0 | 43.4 on v2.1; 42.9 on v2.0 |
| Laguna XS.2 (predecessor of 2.1) | 46.3 | 69.9 | 35.7 on v2.0 |
| Muse Glimmer 30B | 51.2 (secondary source) | not found | not found |
| Cloud reference: Claude Opus 5.5 | 89.9 (vendor-reported table, November 2026) | | |
| Cloud reference: Claude Fable 5 | | | 80.4 on v2.1 (June 2026, via a secondary paper) |

Two cautions. One review claims an independent measurement of Qwen 3.8 27B at 79.8 on Terminal-Bench 2.1, above the vendor's own 73.0; an independent score higher than the vendor's is unusual and I would not rely on it. And these are all coding-agent benchmarks. None measures what you mostly do: evidence appraisal, clinical drafting, and writing in a house style. I found no benchmark for that, which is the reason the kit ships its own tests.

## Against Qwen specifically

You asked about Qwen. Locum is a Qwen model, so the useful comparisons are these.

- **Plain `ollama run qwen3.8`** uses the same weights. Out of the box it gets Ollama's 32k default context on a 48 GB Mac, knows none of your rules, and will produce plausible PMIDs and remembered doses when asked. Locum differs by its instructions, its context setting, its tests and its loop. If the tests show no difference between the two, the rules are not earning their place, and `./locum eval` is how you would find out.
- **Qwen 4 35B-A3B** is newer and probably more capable, but does not fit this machine usefully.
- **Qwen3-Coder and the coder variants** are tuned for software. For document-centred clinical work the general model is the better base.

## MedGemma 2: why it is not the default

A medically tuned model looks like the obvious choice for a nephrologist. I did not choose it, for four reasons.

1. It was released on 3 December 2026. There is almost no independent experience with it.
2. Google's model card, as reported, says its outputs are not intended to directly inform diagnosis, patient management, treatment recommendations or clinical calculations.
3. It is under Google's Health AI Developer Foundations terms rather than an open licence, and the weights are gated.
4. The one independent comparison I found scored it 46 out of 50 on medical text questions against 45 out of 50 for general Gemma 4 26B, which that author called a tie. Google's own figure is 86.3% on MedAgentBench.

Most of your work with this assistant is appraisal, drafting and service documents, where a strong general model with strict rules about sourcing matters more than medical fine-tuning. MedGemma 2 would be worth adding later as a second reader. The tag `medgemma2:26b` was present in Ollama's registry on 6 December 2026, so `./locum pull medgemma2:26b` followed by `./locum bench --model medgemma2:26b` is all it takes to try it.

## Against cloud Claude

On the one like-for-like figure found, vendor-reported SWE-bench Pro, the local model scores about 62 and Claude Opus 5.5 about 90. In practice expect:

- **Slower.** A laptop reads and writes tokens many times more slowly than a data centre. See the next section.
- **Shorter memory.** 64k tokens of context against hundreds of thousands. Long documents and long sessions need more care.
- **One connector, not many.** PubMed search, abstracts and citation checking are built in. There is no Scite, Consensus, guideline, formulary, full-text or general web search. Citations can be verified as real; whether a paper supports a claim still needs you or the full text.
- **More errors on hard reasoning**, and less awareness of its own errors. The rules and tests reduce invented identifiers and unflagged doses; they cannot supply judgement the model does not have.

What local gives you in return is that nothing leaves the machine, it works offline, it costs nothing per use, and you can change its standing instructions and prove the change helped.

## Speed on an M4 Pro, and running a bigger model from the SSD

An M4 Pro has between half and two-thirds of the memory bandwidth of an M4 Max, depending on the Max configuration, and memory bandwidth is what limits a local model. I could not measure one. An aggregator's estimate for a dense 27B model at 4-bit on an M4 Pro is about 13 tokens a second when writing, which is roughly 600 words a minute; treat that as a guess until `./locum bench` has run.

Two different things are called "using the SSD", and they have opposite effects on waiting time.

**Keeping the model's weights on the SSD and paging them in as needed.** This is what lets a model larger than memory run at all. The figures I found are all self-reported by the projects or by individual users. `ramgod` reports 3.5 to 3.7 tokens a second for mixture-of-experts models of 12 to 19 GB on an 8 GB MacBook. One guide reports a peak of about 4.5 tokens a second for a 120B model on a 24 GB M4 Pro using llama.cpp's memory mapping; another reports one to two. A paper on a very large model on a 24 GB MacBook Air reports 0.2 to 0.7. A 300-word answer is about 400 tokens, so at 1 to 5 tokens a second it takes between 80 seconds and nearly 7 minutes to write, before any time spent reading. If waiting minutes is unacceptable, this route is the wrong one. It suits overnight batch work.

On a 48 GB machine the model this would unlock is Qwen 4 35B-A3B (37 GB). It could be squeezed in with a small context, or paged from disk, but either way you would trade a comfortable, fast 27B model for a cramped or slow 35B one. I do not think the likely quality gain is worth it for interactive work.

**Keeping what the model has already read on the SSD.** This is the useful one. A model server remembers the text it has processed so that it need not read it again; most servers keep that memory in RAM and lose it when the model unloads or the session ends. oMLX, a Mac-only server, saves it to disk. Its makers say this cuts the wait at the start of an agent session from 30 to 90 seconds to under 5; a reviewer reports 1 to 3 seconds. Those are vendor and reviewer figures, not independent tests, and oMLX needs macOS 15 or later. It speaks the same message format as Claude Code, and `./locum code` can be pointed at it (`agent.host` in `locum.json`). I have not tested it. It is the first thing I would try if `./locum bench` shows session start-up is your main irritation.

**Multi-token prediction.** Some models, Qwen 3.8 reportedly among them, can draft several tokens ahead and check them in one pass, which speeds writing without changing the output. Ollama's registry has a tag `qwen3.8:27b-mtp-q4_K_M`; on 6 December 2026 it pointed at the same files as `qwen3.8:27b-q4_K_M`, so trying it costs no extra download. Reported gains vary from a 16% speed-up to a slow-down depending on the software path, and I found none measured for Qwen 3.8 on an M4 Pro. `./locum pull qwen3.8:27b-mtp-q4_K_M` then `./locum bench --model qwen3.8:27b-mtp-q4_K_M` will tell you.

**What Claude Code costs at the start of a session.** Measured on Claude Code 2.1.337: about 97,500 characters (roughly 24,000 tokens) in its normal configuration, and about 22,000 characters (roughly 5,500 tokens) in the kit's lean mode. Public reports for the normal configuration range from 14,000 to 26,000 tokens depending on version. The wait is that number divided by your Mac's reading speed.

## What would change this recommendation

- A smaller Qwen 4 (around 27B) appearing in the Ollama library: re-run the tests on it.
- `./locum bench` reporting under about 8 tokens per second when writing: move to a mixture-of-experts model (Gemma 4 26B, or Laguna XS 2.1 for coding), which reads and writes faster at some cost in quality.
- A 64 GB or larger machine: Qwen 4 35B-A3B becomes the candidate.
- Independent evidence that MedGemma 2 is clearly better on clinical reasoning.

## Sources

Ollama registry (read directly, 6 December 2026) and library pages: [qwen3.8 tags](https://ollama.com/library/qwen3.8/tags), [qwen4 tags](https://ollama.com/library/qwen4/tags), [gemma4 tags](https://ollama.com/library/gemma4/tags), [qwen3.8 MTP tag](https://ollama.com/library/qwen3.8:27b-mtp-q4_K_M).

Ollama documentation: [context length](https://docs.ollama.com/context-length), [Claude Code integration](https://docs.ollama.com/integrations/claude-code), [Claude Code announcement](https://ollama.com/blog/claude).

Claude Code documentation: [LLM gateways](https://code.claude.com/docs/en/llm-gateway), [environment variables](https://code.claude.com/docs/en/env-vars), [model configuration](https://code.claude.com/docs/en/model-config).

Models and benchmarks: [Qwen 3.8 27B overview](https://www.morphllm.com/qwen-3-8), [Gemma 4 vs Qwen 3.8](https://www.betterclaw.io/blog/gemma-4-vs-qwen-3-8), [Laguna technical report](https://arxiv.org/pdf/2605.27605), [Laguna XS 2.1 guide](https://www.aimadetools.com/blog/poolside-laguna-xs-2-1-complete-guide/), [Muse Glimmer 30B paper](https://arxiv.org/abs/2610.24628), [Muse Glimmer summary](https://aiweekly.co/alerts/meta-open-sources-muse-glimmer-a-30b-on-device-agent-model), [MedGemma 2 announcement](https://research.google/blog/introducing-medgemma-2-our-most-capable-open-model-for-health-ai-developers/), [MedGemma 2 vs Gemma 4](https://computingforgeeks.com/medgemma-2-vs-gemma-4/), [MedGemma 2 intended use](https://www.beri.net/article/google-medgemma-2-open-health-model-ehr-agents-fhir-tool-calling-medagentbench-26b-moe-e4b-hai-def-terms-model-garden-vpc-health-system-pilot), [SWE-bench Pro table](https://www.morphllm.com/terminal-bench-2).

48 GB Mac experience: [M5 Pro 48 GB coding server](https://blog.kulman.sk/running-local-llm-coding-server/), [Qwen 3.8 on a Mac](https://zachrattner.com/projects/ai-mac-cluster/agentic-coding), [what Claude Code sends a local model](https://talkaiwith.substack.com/p/what-claude-code-actually-sends-a), [Claude Code with Ollama: context settings](https://michaelwolfinger.com/blog/2026/claude-code-ollama-local-llm/).

Running models from the SSD: [ramgod](https://github.com/Ri4dH/ramgod), [ramgod write-up](https://ai.info/news/ramgod-moe-models-8gb-mac), [mlx-moe-offload](https://github.com/huckiyang/mlx-moe-offload), [memory mapping and expert offloading with llama.cpp](https://viblo.asia/p/running-moe-llms-larger-than-your-ram-a-practical-guide-to-mmap-expert-offloading-and-ssd-streaming-with-llamacpp-pPLkNQQNJRZ), [a 35B model on a 16 GB Mac mini](https://modelfit.io/blog/run-35b-llm-mac-mini-m4-16gb-mmap/), [running models off your SSD](https://adityainamdar.substack.com/p/running-models-off-your-ssd-the-complete).

Caching on the SSD: [oMLX](https://omlx.ai/), [oMLX source](https://github.com/jundot/omlx), [oMLX review](https://andrew.ooo/posts/omlx-apple-silicon-ssd-kv-cache-review/), [second oMLX review](https://runaihome.com/blog/omlx-apple-silicon-llm-inference-review-2026/).

Multi-token prediction: [MTP explained](https://saram.io/blog/mtp-multi-token-prediction-local-llm-inference-2026/), [Ollama on Mac with MLX and MTP](https://openclawdc.com/blog/ollama-mac-speed-mlx-mtp/), [Ollama 0.31 and MTP](https://explainx.ai/blog/ollama-0-31-gemma-4-mtp-mlx-faster-coding-agents-2026), [MTPLX figures](https://mtplx.com/docs/fastest-local-llm-on-a-mac/).

Look-ups and tools: NCBI E-utilities (the PubMed service, used directly), [Model Context Protocol 2026-07-28 changes](https://modelcontextprotocol.io/specification/2026-07-28/changelog), [Claude Code command-line reference](https://code.claude.com/docs/en/cli-reference).
