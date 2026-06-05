# YTSummarizer

A simple agent that summarizes YouTube videos with an LLM. It fetches a
video's transcript and produces a clean Markdown summary.

It works **out of the box with no API keys and nothing to download** — by
default it uses free, keyless LLM providers via the [`g4f`](https://github.com/xtekky/gpt4free)
library. If you'd rather run everything locally/offline, you can switch to a
local model served by [Ollama](https://ollama.com) with one flag.

Use it from the **command line** or via a small **web UI**.

> For a high-level explanation of how everything fits together, see
> [`ARCHITECTURE.md`](./ARCHITECTURE.md). Every source file is also heavily
> commented.

---

## Features

- **Zero setup by default** — no API keys, no model download (keyless `g4f`
  backend).
- Optional **fully-local** backend via Ollama for privacy/offline use.
- Paste any YouTube URL (`watch`, `youtu.be`, `shorts`, `embed`) or a bare
  video ID.
- Handles long videos via **map-reduce** chunking (no context-window
  overflow).
- Two interfaces: CLI and a dark-themed web app.
- Clear error messages (missing captions, provider/model issues, etc.).

---

## Prerequisites

- **Python 3.10+**
- That's it for the default keyless backend.
- *(Optional, only for the local backend)* [Ollama](https://ollama.com)
  installed and a model pulled, e.g. `ollama pull gemma3:4b`.

---

## Setup

```bash
# from the project root
python -m venv .venv

# Windows (PowerShell)
.venv\Scripts\Activate.ps1
# macOS / Linux
# source .venv/bin/activate

pip install -r requirements.txt
```

---

## Usage — CLI

```bash
# Default: keyless backend, no setup needed
python cli.py "https://www.youtube.com/watch?v=jNQXAC9IVRw"

# Save the summary to a file as well
python cli.py "https://youtu.be/jNQXAC9IVRw" --output summary.md

# Only print the summary (no status text) — good for piping
python cli.py "jNQXAC9IVRw" --quiet > summary.md

# Use the LOCAL Ollama backend instead (requires Ollama + a pulled model)
python cli.py "jNQXAC9IVRw" --backend ollama --model gemma3:4b
```

Exit codes: `0` success, `2` transcript error, `3` LLM error.

---

## Usage — Web app

```bash
uvicorn web.app:app --reload
```

Then open <http://localhost:8000>. Paste a link and click **Summarize**. A
status dot shows which backend is active before you start.

Interactive API docs are available at <http://localhost:8000/docs>.

---

## Choosing a backend

| Backend | Setup | Privacy | Flag |
| --- | --- | --- | --- |
| **`g4f`** (default) | None — keyless, no download | Transcript text is sent to a free third-party provider | *(default)* |
| **`ollama`** | Install Ollama + `ollama pull <model>` | Fully local/offline | `--backend ollama` |

> Note on the keyless backend: it relies on free community providers, so
> availability can vary. If one provider is down, YTSummarizer automatically
> tries the next one in the list. For guaranteed uptime/privacy, use Ollama.

---

## Configuration

Override defaults with environment variables (full table in
[`ARCHITECTURE.md`](./ARCHITECTURE.md#6-configuration-reference)):

| Env var | Meaning | Default |
| --- | --- | --- |
| `YTSUM_BACKEND` | `g4f` (keyless) or `ollama` (local) | `g4f` |
| `YTSUM_G4F_MODEL` | Model for the keyless backend (empty = provider default) | *(empty)* |
| `YTSUM_G4F_PROVIDERS` | Comma-separated provider names to try in order | `PollinationsAI,Yqcloud` |
| `YTSUM_OLLAMA_MODEL` | Model for the local backend | `gemma3:4b` |
| `YTSUM_OLLAMA_HOST` | Ollama server URL | `http://localhost:11434` |
| `YTSUM_CHUNK_SIZE` | Max chars per chunk | `6000` |
| `YTSUM_TEMPERATURE` | Sampling temperature | `0.2` |

---

## Project layout

```
YTSummarizer/
├── ytsummarizer/        # Core package (all the real logic)
│   ├── config.py        #   shared settings + backend selection
│   ├── transcript.py    #   fetch & clean YouTube captions
│   ├── llm.py           #   LLM backends (g4f keyless + Ollama) + factory
│   └── summarizer.py    #   chunking + map-reduce orchestration
├── cli.py               # Command-line interface
├── web/
│   ├── app.py           # FastAPI server (UI + JSON API)
│   └── static/          # index.html, style.css, app.js
├── requirements.txt
├── README.md
└── ARCHITECTURE.md      # high-level master doc — start here
```

---

## Troubleshooting

- **"All keyless providers failed"** — the free providers are temporarily
  unavailable. Try again shortly, set different providers via
  `YTSUM_G4F_PROVIDERS`, or switch to the local backend (`--backend ollama`).
- **"Could not retrieve a transcript"** — the video has captions disabled or
  none available; try another video.
- **Local backend "model not found"** — run `ollama pull gemma3:4b` (or your
  chosen model) and make sure the Ollama app is running.
```
