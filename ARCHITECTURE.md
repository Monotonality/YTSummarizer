# YTSummarizer — Architecture

This is the **master document** for the project. It explains, from a high
level, what every part does and how the pieces fit together. If you only read
one file to understand the codebase, read this one. Each source file also has
detailed inline comments/docstrings explaining the *local* details.

---

## 1. What it does

YTSummarizer takes a YouTube video (a URL or a bare video ID), pulls the
video's transcript (captions), and uses an LLM to produce a concise Markdown
summary.

It supports two interchangeable **LLM backends**:

- **`g4f`** (default) — a **keyless** backend that reaches free, no-API-key
  providers via the `g4f` library. Zero setup: no account, no key, no
  download. (Trade-off: transcript text is sent to a free third-party
  provider, and provider availability can vary.)
- **`ollama`** — a **local** backend running a model on your own machine via
  [Ollama](https://ollama.com). Fully private/offline, but requires installing
  Ollama and pulling a model.

Two ways to use it:

- **CLI** — `python cli.py "<url>"` for quick terminal use / scripting.
- **Web app** — a small FastAPI server with a browser UI for pasting links.

Network calls:
1. Fetching the public transcript from YouTube (always).
2. The LLM call — either to a free `g4f` provider (keyless backend) or to your
   local Ollama server on localhost (local backend, stays on your machine).

---

## 2. The big picture

```
                         ┌──────────────────────────────────────────┐
                         │                 Front ends                │
                         │                                            │
   terminal  ───────►    │   cli.py            web/app.py (FastAPI)   │
                         │     │                   │     ▲            │
                         │     │                   │     │ HTTP/JSON  │
                         │     │                   ▼     │            │
   browser  ────────►    │     │            web/static/* (HTML/JS/CSS)│
                         └─────┼───────────────────┼──────────────────┘
                               │                   │
                               ▼                   ▼
                         ┌──────────────────────────────────────────┐
                         │            Core package: ytsummarizer/     │
                         │                                            │
                         │   summarize_video()  ← single entry point  │
                         │            │                               │
                         │   ┌────────┴─────────┐                     │
                         │   ▼                  ▼                     │
                         │ transcript.py     summarizer.py            │
                         │ (get captions)    (chunk + orchestrate)    │
                         │                       │                    │
                         │                       ▼                    │
                         │                    llm.py: make_llm()       │
                         │                    ┌──────┴───────┐         │
                         │                    ▼              ▼         │
                         │              G4FLLM         OllamaLLM       │
                         │           (keyless, free)  (local Ollama)   │
                         │             │                    │          │
                         │             ▼                    ▼          │
                         │      free g4f providers     Ollama server   │
                         │                                            │
                         │   config.py  (shared settings, env vars)   │
                         └──────────────────────────────────────────┘
```

**Key design rule:** both front ends (CLI and web) are *thin*. They only
parse input and present output. All real logic lives in the `ytsummarizer`
package, so the two interfaces can never drift apart and the logic is testable
in isolation.

---

## 3. The data flow, step by step

1. **Input** — the user provides a YouTube URL or video ID.
2. **`transcript.extract_video_id`** — normalises any common YouTube URL shape
   (`watch?v=`, `youtu.be/`, `shorts/`, `embed/`) down to the 11-char ID.
3. **`transcript.fetch_transcript`** — uses `youtube-transcript-api` to fetch
   the best caption track (prefers English, falls back to translating another
   track), then flattens it into one clean string.
4. **`summarizer.summarize_transcript`** — decides how to summarize:
   - **Short video** (fits in one chunk): one LLM call with the single-pass
     prompt.
   - **Long video**: **map-reduce** —
     - *Map*: split into overlapping chunks, summarize each into bullets.
     - *Reduce*: feed all bullet summaries back to the model to synthesize one
       cohesive final summary.
5. **`llm.make_llm(config).generate`** — sends each prompt to the active
   backend (a free `g4f` provider, or the local Ollama server) and returns the
   model's text. The keyless backend tries each configured provider in order
   until one succeeds.
6. **Output** — the Markdown summary is printed (CLI) or rendered as HTML
   (web).

---

## 4. The parts (file by file)

### Core package — `ytsummarizer/`

| File | Responsibility | Key things |
| --- | --- | --- |
| `__init__.py` | Package entry; re-exports the public API. | `summarize_video`, `Config`, `SummaryResult`. |
| `config.py` | All tunable settings in one `Config` dataclass. | Backend choice, g4f providers/model, Ollama model/host, chunk size/overlap, temperature, timeouts. Reads env vars via `Config.from_env()`. |
| `transcript.py` | **Input stage.** URL → clean transcript text. | `extract_video_id`, `fetch_transcript`, `Transcript`, `TranscriptError`. |
| `llm.py` | **Model stage.** The only file that talks to an LLM. | `LLMBackend` (interface), `G4FLLM` (keyless), `OllamaLLM` (local), `make_llm` (factory), `LLMError`. |
| `summarizer.py` | **Orchestration.** Chunking + prompts + map-reduce. | `summarize_video`, `summarize_transcript`, `SummaryResult`, prompt templates. |

### Front ends

| File | Responsibility |
| --- | --- |
| `cli.py` | Argparse-based command-line interface. Parses flags, calls `summarize_video`, prints the result. Status text goes to **stderr** so stdout stays clean for redirection. |
| `web/app.py` | FastAPI server. Serves the UI and exposes `POST /api/summarize` and `GET /api/health`. Uses `make_llm` so it works with either backend. Maps `TranscriptError`→HTTP 400 and `LLMError`→HTTP 502. |
| `web/static/index.html` | The single-page UI markup. |
| `web/static/style.css` | Dark, modern styling (no CSS framework). |
| `web/static/app.js` | Calls the API, shows model status, renders the Markdown summary into HTML (with a tiny built-in renderer; no JS dependencies). |

### Support files

| File | Responsibility |
| --- | --- |
| `requirements.txt` | Pinned Python dependencies. |
| `.gitignore` | Keeps venvs, caches, and local output out of git. |
| `README.md` | Quick-start / usage guide. |
| `ARCHITECTURE.md` | This document. |

---

## 5. Why these choices

- **Keyless `g4f` default** — the lowest-friction path: a user can clone, `pip
  install`, and summarize immediately with no account, key, or multi-GB model
  download. The provider list is ordered with automatic fallback so one
  provider being down doesn't break the app.
- **Pluggable backends behind one interface (`LLMBackend`)** — the summarizer
  and front ends never care which LLM is used; switching is a one-line config
  change, and adding a new backend (e.g. a paid API) means writing one class.
- **Optional local LLM via Ollama** — for users who want privacy/offline use
  and guaranteed availability. Default model `gemma3:4b` is small and fast
  enough for CPUs/modest GPUs.
- **`youtube-transcript-api`** — no Google API key needed; it reads the public
  caption tracks. Trade-off: it only works for videos that *have* captions.
- **Map-reduce summarization** — small models have small context windows.
  Chunking + a reduce step lets us summarize videos of any length without
  overflowing the model.
- **Thin front ends over a shared core** — one place for logic, two ways to
  use it, easy to test, easy to add a third front end later (e.g. a REST
  microservice or a Slack bot).
- **One `Config` dataclass + env vars** — no global state, no magic numbers
  scattered around; every knob is discoverable in one file.

---

## 6. Configuration reference

All settings live in `ytsummarizer/config.py` and can be overridden with
environment variables:

| Env var | Setting | Default |
| --- | --- | --- |
| `YTSUM_BACKEND` | Backend: `g4f` (keyless) or `ollama` (local) | `g4f` |
| `YTSUM_G4F_MODEL` | Model for the keyless backend (empty = provider default) | *(empty)* |
| `YTSUM_G4F_PROVIDERS` | Comma-separated provider names, tried in order | `PollinationsAI,Yqcloud` |
| `YTSUM_OLLAMA_MODEL` / `YTSUM_MODEL` | Model for the local backend | `gemma3:4b` |
| `YTSUM_OLLAMA_HOST` / `OLLAMA_HOST` | Ollama server URL | `http://localhost:11434` |
| `YTSUM_CHUNK_SIZE` | Max chars per chunk | `6000` |
| `YTSUM_TEMPERATURE` | Sampling temperature | `0.2` |
| `YTSUM_TIMEOUT` | Per-call timeout (seconds) | `300` |

The CLI also accepts `--backend` and `--model` to override these per run.

---

## 7. Error handling model

Two domain-specific exceptions make failures predictable:

- **`TranscriptError`** (in `transcript.py`) — anything wrong with getting
  captions: bad URL, captions disabled, video unavailable, empty transcript.
- **`LLMError`** (in `llm.py`) — anything wrong with the LLM call: for the
  keyless backend, *all* providers failing (the message lists each one's
  error); for Ollama, the server not running, model not pulled, or a timeout.

The CLI turns these into clean messages + distinct exit codes (`2` transcript,
`3` LLM). The web app maps them to HTTP `400` and `502` respectively, and the
frontend shows the message in an error banner.

---

## 8. Extending it

- **Switch backend:** `--backend ollama` (CLI) or set `YTSUM_BACKEND`.
- **Different keyless providers:** set `YTSUM_G4F_PROVIDERS` to a comma-
  separated list of `g4f` provider names (tried in order).
- **Different Ollama model:** `--backend ollama --model llama3.1:8b`. Make sure
  it's pulled (`ollama pull <model>`).
- **Add a whole new backend (e.g. a paid API):** implement the small
  `LLMBackend` interface in `llm.py` and add it to `make_llm`; nothing else
  changes.
- **New output format (e.g. JSON, chapters):** add a prompt template + a
  function in `summarizer.py`; the front ends barely change.
- **New front end:** import `from ytsummarizer import summarize_video` and
  you're done — that's the whole contract.
- **Smarter chunking (by sentence/token):** swap out `_chunk_text` in
  `summarizer.py`; nothing else needs to know.
```
