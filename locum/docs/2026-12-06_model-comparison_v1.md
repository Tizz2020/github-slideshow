# How Locum compares with other local models

Version 1, 6 December 2026. This field moves monthly: Qwen 4 and MedGemma 2 were both released in the three days before this was written. Check the date before relying on it.

## Bottom line

Locum is Qwen 3.8 27B with your rules, a 64k context, a test suite and an improvement loop around it. Its raw ability is exactly that of Qwen 3.8 27B: the loop improves how reliably it follows your conventions, not how clever it is. On the evidence available, Qwen 3.8 27B is the strongest general agentic model that fits a 48 GB Mac with room for a working context. It sits well below current cloud Claude models.

## How the evidence was gathered

Everything below came from web searches run on 6 December 2026. The build environment could not open ollama.com, Hugging Face or the official leaderboards directly, so:

- **Sizes and tags** are from ollama.com library pages as returned by search. Treat them as correct to within a gigabyte.
- **Benchmark figures** are mostly vendor-reported and relayed by secondary sites. Different vendors use different harnesses and benchmark versions. I have not verified any of them against an official leaderboard. Use them for rank order, not for precise gaps.
- **Speed figures** found online for these Macs were estimates from aggregator sites, so none are quoted. `./locum doctor` measures yours.
- Nothing was run. No model in this table was tested by me.

## The candidates on a 48 GB Mac

Ollama can use roughly 36 GB of a 48 GB Mac's memory for the model. The model file and its context both have to fit inside that.

| Model | Maker, licence | Size (4-bit, Ollama) | Fits with 64k context? | What it is good for | Verdict |
|---|---|---|---|---|---|
| **Qwen 3.8 27B** | Alibaba, Apache 2.0 | 18 GB | Yes | General agent work: tools, thinking mode, vision, 256k native context. Best reported agentic scores in this size class | **Chosen** |
| Qwen 4 35B-A3B | Alibaba, reported Apache 2.0 | 36 to 37 GB | No | Newest Qwen (3 or 4 Dec 2026), 1M context | Too large: the file alone fills the memory Ollama can use. Revisit on a 64 GB machine, or if smaller Qwen 4 models are released as Alibaba has said they will be |
| Gemma 4 31B | Google, Apache 2.0 | 20 GB | Yes | Text, image and audio input; tool calling | Fallback. Clearly lower reported agentic scores than Qwen 3.8. Worth having as a second opinion from a different lineage |
| Gemma 4 26B (mixture of experts) | Google, Apache 2.0 | 16 to 19 GB | Yes | Faster than the 31B | Lower capability; consider only if speed matters more than quality |
| Laguna XS 2.1 | Poolside; licence reported inconsistently | 33B mixture of experts; 4-bit size not confirmed | Probably | Coding specialist with strong reported SWE-bench Verified | Your work is mostly documents and appraisal, not software. A sensible second model if you start doing a lot of coding |
| Muse Glimmer 30B | Meta, Apache 2.0 | Under 20 GB | Memory yes, context no | Tool use and planning | Its context is 32,768 tokens. Claude Code's own instructions take 14,000 to 26,000 of that. No Ollama library listing found |
| MedGemma 2 26B | Google, HAI-DEF terms (not Apache) | About 18 GB | Yes | Medical tuning, clinical tool calling | See below |
| gpt-oss 20B | OpenAI, Apache 2.0 | Not checked | Yes | The model Ollama's own Claude Code guide recommended in January 2026 | Older (August 2025) and smaller. A reasonable low-memory fallback |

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

Most of your work with this assistant is appraisal, drafting and service documents, where a strong general model with strict rules about sourcing matters more than medical fine-tuning. MedGemma 2 would be worth adding later as a second reader. Sources disagree about whether there is an official Ollama tag yet.

## Against cloud Claude

On the one like-for-like figure found, vendor-reported SWE-bench Pro, the local model scores about 62 and Claude Opus 5.5 about 90. In practice expect:

- **Slower.** A laptop reads and writes tokens many times more slowly than a data centre.
- **Shorter memory.** 64k tokens of context against hundreds of thousands. Long documents and long sessions need more care.
- **No connectors.** No PubMed, Scite, Consensus or web search, so no verified citations. This is the largest loss for evidence work.
- **More errors on hard reasoning**, and less awareness of its own errors. The rules and tests reduce invented identifiers and unflagged doses; they cannot supply judgement the model does not have.

What local gives you in return is that nothing leaves the machine, it works offline, it costs nothing per use, and you can change its standing instructions and prove the change helped.

## What would change this recommendation

- A smaller Qwen 4 (around 27B) appearing in the Ollama library: re-run the tests on it.
- `./locum doctor` reporting under about 6 tokens per second: move to a mixture-of-experts model (Gemma 4 26B, or Laguna XS 2.1 for coding), which reads and writes faster at some cost in quality.
- A 64 GB or larger machine: Qwen 4 35B-A3B becomes the candidate.
- Independent evidence that MedGemma 2 is clearly better on clinical reasoning.

## Sources

Ollama library pages (via search): [qwen3.8 tags](https://ollama.com/library/qwen3.8/tags), [qwen4 tags](https://ollama.com/library/qwen4/tags), [gemma4 tags](https://ollama.com/library/gemma4/tags).

Ollama documentation: [context length](https://docs.ollama.com/context-length), [Claude Code integration](https://docs.ollama.com/integrations/claude-code), [Claude Code announcement](https://ollama.com/blog/claude).

Claude Code documentation: [LLM gateways](https://code.claude.com/docs/en/llm-gateway), [environment variables](https://code.claude.com/docs/en/env-vars), [model configuration](https://code.claude.com/docs/en/model-config).

Models and benchmarks: [Qwen 3.8 27B overview](https://www.morphllm.com/qwen-3-8), [Gemma 4 vs Qwen 3.8](https://www.betterclaw.io/blog/gemma-4-vs-qwen-3-8), [Laguna technical report](https://arxiv.org/pdf/2605.27605), [Laguna XS 2.1 guide](https://www.aimadetools.com/blog/poolside-laguna-xs-2-1-complete-guide/), [Muse Glimmer 30B paper](https://arxiv.org/abs/2610.24628), [Muse Glimmer summary](https://aiweekly.co/alerts/meta-open-sources-muse-glimmer-a-30b-on-device-agent-model), [MedGemma 2 announcement](https://research.google/blog/introducing-medgemma-2-our-most-capable-open-model-for-health-ai-developers/), [MedGemma 2 vs Gemma 4](https://computingforgeeks.com/medgemma-2-vs-gemma-4/), [MedGemma 2 intended use](https://www.beri.net/article/google-medgemma-2-open-health-model-ehr-agents-fhir-tool-calling-medagentbench-26b-moe-e4b-hai-def-terms-model-garden-vpc-health-system-pilot), [SWE-bench Pro table](https://www.morphllm.com/terminal-bench-2).

48 GB Mac experience: [M5 Pro 48 GB coding server](https://blog.kulman.sk/running-local-llm-coding-server/), [Qwen 3.8 on a Mac](https://zachrattner.com/projects/ai-mac-cluster/agentic-coding), [what Claude Code sends a local model](https://talkaiwith.substack.com/p/what-claude-code-actually-sends-a), [Claude Code with Ollama: context settings](https://michaelwolfinger.com/blog/2026/claude-code-ollama-local-llm/).
