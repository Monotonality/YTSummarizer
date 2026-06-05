"""FastAPI web server for YTSummarizer.

This is the *web* front door. It does two things:

1. Serves a tiny single-page UI (the files in ``web/static``) at ``/``.
2. Exposes a JSON API the page calls to actually run a summary.

Like the CLI, this file stays thin: every request just delegates to the
shared ``ytsummarizer`` package. That keeps the business logic in exactly one
place and means the CLI and the web app can never drift apart.

Run it with::

    uvicorn web.app:app --reload
    # then open http://localhost:8000
"""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from ytsummarizer import Config, summarize_video
from ytsummarizer.llm import LLMError, make_llm
from ytsummarizer.transcript import TranscriptError

# Directory holding index.html / style.css / app.js. Resolved relative to this
# file so the server works no matter what directory you launch it from.
STATIC_DIR = Path(__file__).parent / "static"

app = FastAPI(
    title="YTSummarizer",
    description="Summarize YouTube videos with a local Ollama LLM.",
    version="0.1.0",
)


# --- Request/response schemas ----------------------------------------------
# Pydantic models give us automatic validation of incoming JSON and a typed,
# self-documenting response shape (also surfaced in the auto /docs page).


class SummarizeRequest(BaseModel):
    """Body of a POST /api/summarize call."""

    # The YouTube URL or bare video ID the user pasted into the page.
    url: str
    # Optional backend override ("g4f" or "ollama"); defaults to server config.
    backend: str | None = None
    # Optional model override for the chosen backend.
    model: str | None = None


class SummarizeResponse(BaseModel):
    """Successful summary payload returned to the browser."""

    video_id: str
    summary: str
    language: str
    is_generated: bool
    chunk_count: int
    transcript_chars: int


class ErrorResponse(BaseModel):
    """Uniform error payload so the frontend can show one message field."""

    error: str


# --- API routes -------------------------------------------------------------


@app.get("/api/health")
def health() -> dict:
    """Report which backend is active and whether it looks ready.

    The frontend calls this on page load to show a green/red status dot, so
    the user knows up front what will be used (keyless by default).
    """
    config = Config.from_env()
    try:
        llm = make_llm(config)
        return {
            "backend": config.backend,
            "description": llm.describe(),
            "available": llm.is_available(),
        }
    except Exception as exc:
        return {
            "backend": config.backend,
            "description": str(exc),
            "available": False,
        }


@app.post(
    "/api/summarize",
    response_model=SummarizeResponse,
    responses={400: {"model": ErrorResponse}, 502: {"model": ErrorResponse}},
)
def summarize(req: SummarizeRequest):
    """Fetch + summarize a video and return the Markdown summary.

    Errors are mapped to clear HTTP status codes:

    * ``400`` - the transcript could not be fetched (bad URL, no captions).
    * ``502`` - the Ollama model call failed (server down, model missing).
    """
    config = Config.from_env()
    if req.backend:
        config.backend = req.backend
    if req.model:
        if config.backend == "ollama":
            config.ollama_model = req.model
        else:
            config.g4f_model = req.model

    try:
        result = summarize_video(req.url, config=config)
    except TranscriptError as exc:
        # Client-side problem (their URL/video) -> 400 Bad Request.
        from fastapi import HTTPException

        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except LLMError as exc:
        # Upstream dependency (Ollama) failed -> 502 Bad Gateway.
        from fastapi import HTTPException

        raise HTTPException(status_code=502, detail=str(exc)) from exc

    return SummarizeResponse(
        video_id=result.video_id,
        summary=result.summary,
        language=result.language,
        is_generated=result.is_generated,
        chunk_count=result.chunk_count,
        transcript_chars=result.transcript_chars,
    )


# --- Static frontend --------------------------------------------------------
# Serve index.html at the root, and mount the rest of the static assets under
# /static. This is declared last so the API routes above take precedence.


@app.get("/")
def index() -> FileResponse:
    """Serve the single-page UI."""
    return FileResponse(STATIC_DIR / "index.html")


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
