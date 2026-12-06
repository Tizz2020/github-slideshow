#!/bin/bash
# Sets up Locum on a Mac: checks the machine, downloads the base model, builds the
# assistant and measures its speed. Safe to run again; it skips what is already done.
set -euo pipefail
cd "$(dirname "$0")"

step() { printf '\n== %s\n' "$1"; }

step "1/6 Checking this computer"
if [ "$(uname -s)" = "Darwin" ]; then
  mem_gb=$(( $(sysctl -n hw.memsize) / 1073741824 ))
  chip=$(sysctl -n machdep.cpu.brand_string 2>/dev/null || echo "unknown chip")
  free_gb=$(df -g . | awk 'NR==2 {print $4}')
  echo "$chip, ${mem_gb} GB memory, ${free_gb} GB free disk"
  if [ "$mem_gb" -lt 32 ]; then
    echo "WARNING: the default base model needs about 22 GB of memory when loaded."
    echo "With ${mem_gb} GB, choose a smaller base model: see 'Changing the base model' in README.md."
  fi
  if [ "$free_gb" -lt 25 ]; then
    echo "WARNING: the base model is a 17.7 GB download and only ${free_gb} GB of disk is free."
  fi
else
  echo "Not macOS. The kit still works wherever Ollama runs; memory checks are skipped."
fi

step "2/6 Checking Python"
if ! python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' 2>/dev/null; then
  echo "Python 3.9 or newer is needed. On a Mac, run:  xcode-select --install"
  exit 1
fi
python3 --version

step "3/6 Checking Ollama"
if ! command -v ollama >/dev/null 2>&1; then
  echo "Ollama is not installed. Download it from https://ollama.com/download, open it once,"
  echo "then run this script again."
  exit 1
fi
ollama --version
if ! curl -fsS -m 5 "${OLLAMA_HOST:-http://localhost:11434}/api/version" >/dev/null 2>&1; then
  echo "Ollama is installed but not running. Starting it..."
  open -a Ollama 2>/dev/null || (ollama serve >/dev/null 2>&1 &)
  for _ in 1 2 3 4 5 6 7 8 9 10; do
    sleep 2
    curl -fsS -m 5 "${OLLAMA_HOST:-http://localhost:11434}/api/version" >/dev/null 2>&1 && break
  done
fi
if ! curl -fsS -m 5 "${OLLAMA_HOST:-http://localhost:11434}/api/version" >/dev/null 2>&1; then
  echo "Could not reach Ollama. Open the Ollama app, then run this script again."
  exit 1
fi

step "4/6 Base model"
echo "The base model is a 17.7 GB download (Qwen 3.8 27B). It is fetched once and reused."
printf "Download it now if it is not already here? [y/N] "
read -r answer
case "$answer" in
  y|Y|yes|Yes) ./locum pull ;;
  *) echo "Skipped. Run ./locum pull when you are ready, then ./locum build."; exit 0 ;;
esac

step "5/6 Building the assistant"
if [ ! -f prompt/profile.local.md ]; then
  echo "Tip: to tell the assistant who you are, copy prompt/profile.example.md to"
  echo "prompt/profile.local.md, edit it, and run ./locum build again."
fi
./locum build

step "6/6 Measuring speed and memory on this machine"
./locum doctor || true

cat <<'DONE'

Ready. Do this once, so you know what to expect on this Mac (a few minutes):
  ./locum bench  measures speed and how long Claude Code takes to start

Three ways in:
  ./locum chat   quick chat in the terminal, with PubMed look-ups
  Ollama app     choose the model "locum" for ordinary chat in a window
  ./locum code   Claude Code's interface, driven by the local model
  ./locum warm   run this first to load the model, so the first reply is not delayed

Then, when it gets something wrong:
  ./locum friction add "one sentence about the mistake"
  ./locum friction to-eval      turn notes into tests
  ./locum eval                  see how it scores
  ./locum improve               let it propose a fix; you approve it
DONE
