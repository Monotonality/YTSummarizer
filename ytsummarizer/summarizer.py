"""Orchestration layer: turn a transcript into a final summary.

This is the *brain* of the agent. It ties the input stage
(:mod:`ytsummarizer.transcript`) to the model stage
(:mod:`ytsummarizer.llm`) and decides *how* to prompt the model.

Why "map-reduce"?
-----------------
Small local models have a limited context window, and YouTube transcripts can
be huge (an hour-long video is tens of thousands of characters). So we use the
classic map-reduce summarization pattern:

* **Map**  - split the transcript into overlapping chunks and summarize each
  chunk independently into a set of bullet points.
* **Reduce** - feed all the chunk summaries back into the model and ask it to
  synthesize them into one coherent final summary.

Short videos (a single chunk) skip the reduce step and are summarized in one
pass, which is faster.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .config import Config
from .llm import LLMBackend, make_llm
from .transcript import Transcript, fetch_transcript

# --- Prompt templates -------------------------------------------------------
# Kept as module-level constants so they're easy to find and tweak. Each one
# documents the model's role and the exact shape of output we want.

# System prompt used for every call: defines the assistant's persona/rules.
_SYSTEM_PROMPT = (
    "You are a precise summarization assistant. You faithfully condense "
    "spoken-video transcripts into clear written summaries. You never invent "
    "facts that are not supported by the transcript, and you ignore filler, "
    "ads, and self-promotion."
)

# "Map" prompt: summarize one chunk of a longer transcript into bullets.
_MAP_PROMPT = (
    "The following text is one part of a longer YouTube video transcript.\n"
    "Summarize the key points of THIS PART ONLY as concise bullet points.\n"
    "Focus on facts, arguments, and conclusions. Do not add an intro or "
    "outro.\n\n"
    "TRANSCRIPT PART:\n{chunk}"
)

# "Reduce" prompt: merge all the partial bullet summaries into one summary.
_REDUCE_PROMPT = (
    "Below are bullet-point notes taken from consecutive parts of a single "
    "YouTube video. Synthesize them into one cohesive summary of the whole "
    "video.\n\n"
    "Produce, in Markdown:\n"
    "1. A one-sentence **TL;DR**.\n"
    "2. A short paragraph of overview.\n"
    "3. A '## Key Points' section with the most important bullets "
    "(deduplicated and in logical order).\n\n"
    "NOTES:\n{notes}"
)

# Single-pass prompt: used when the transcript fits in one chunk.
_SINGLE_PROMPT = (
    "Summarize the following YouTube video transcript.\n\n"
    "Produce, in Markdown:\n"
    "1. A one-sentence **TL;DR**.\n"
    "2. A short paragraph of overview.\n"
    "3. A '## Key Points' section with the most important bullet points.\n\n"
    "TRANSCRIPT:\n{transcript}"
)


@dataclass
class SummaryResult:
    """Everything produced by a summarization run.

    Attributes
    ----------
    video_id:
        The video that was summarized.
    summary:
        The final Markdown summary text.
    language:
        Language of the transcript that was used.
    is_generated:
        Whether the source captions were auto-generated.
    chunk_count:
        How many chunks the transcript was split into (1 = single pass).
    transcript_chars:
        Length of the source transcript, useful for UX / debugging.
    chunk_summaries:
        The intermediate per-chunk summaries (empty for single-pass runs).
        Exposed mainly for transparency and debugging.
    """

    video_id: str
    summary: str
    language: str
    is_generated: bool
    chunk_count: int
    transcript_chars: int
    chunk_summaries: list[str] = field(default_factory=list)


def _chunk_text(text: str, size: int, overlap: int) -> list[str]:
    """Split ``text`` into overlapping windows of ~``size`` characters.

    The overlap means consecutive chunks share a little context, so an idea
    that straddles a boundary isn't lost. Returns at least one chunk.
    """
    if len(text) <= size:
        return [text]

    chunks: list[str] = []
    start = 0
    step = max(1, size - overlap)  # how far we advance the window each time
    while start < len(text):
        chunks.append(text[start : start + size])
        start += step
    return chunks


def summarize_transcript(
    transcript: Transcript,
    config: Config | None = None,
    llm: LLMBackend | None = None,
) -> SummaryResult:
    """Summarize an already-fetched :class:`Transcript`.

    Separated from :func:`summarize_video` so callers that already have a
    transcript (or want to inject a fake LLM in tests) can reuse the logic.

    Parameters
    ----------
    transcript:
        The transcript to summarize.
    config:
        Optional config; built from the environment if omitted.
    llm:
        Optional pre-built LLM backend; built from ``config`` (via
        :func:`ytsummarizer.llm.make_llm`) if omitted.
    """
    config = config or Config.from_env()
    llm = llm or make_llm(config)

    chunks = _chunk_text(
        transcript.text,
        size=config.chunk_char_size,
        overlap=config.chunk_overlap,
    )

    # Fast path: the whole transcript fits in one context window.
    if len(chunks) == 1:
        summary = llm.generate(
            _SINGLE_PROMPT.format(transcript=chunks[0]),
            system=_SYSTEM_PROMPT,
        )
        return SummaryResult(
            video_id=transcript.video_id,
            summary=summary,
            language=transcript.language,
            is_generated=transcript.is_generated,
            chunk_count=1,
            transcript_chars=transcript.char_count,
        )

    # --- Map step: summarize each chunk on its own. ---
    chunk_summaries: list[str] = []
    for chunk in chunks:
        partial = llm.generate(
            _MAP_PROMPT.format(chunk=chunk),
            system=_SYSTEM_PROMPT,
        )
        chunk_summaries.append(partial)

    # --- Reduce step: merge the partial summaries into the final answer. ---
    notes = "\n\n".join(chunk_summaries)
    final_summary = llm.generate(
        _REDUCE_PROMPT.format(notes=notes),
        system=_SYSTEM_PROMPT,
    )

    return SummaryResult(
        video_id=transcript.video_id,
        summary=final_summary,
        language=transcript.language,
        is_generated=transcript.is_generated,
        chunk_count=len(chunks),
        transcript_chars=transcript.char_count,
        chunk_summaries=chunk_summaries,
    )


def summarize_video(
    url_or_id: str,
    config: Config | None = None,
    llm: LLMBackend | None = None,
) -> SummaryResult:
    """End-to-end: fetch a video's transcript and summarize it.

    This is the main public entry point and the one re-exported from the
    package root. It performs the full pipeline:

        URL -> transcript.fetch_transcript -> summarize_transcript -> result

    Parameters
    ----------
    url_or_id:
        A YouTube URL (any common form) or a bare 11-char video ID.
    config:
        Optional config; built from the environment if omitted.
    llm:
        Optional pre-built LLM client (useful for tests).

    Raises
    ------
    ytsummarizer.transcript.TranscriptError
        If the transcript can't be fetched.
    ytsummarizer.llm.LLMError
        If the model call fails.
    """
    config = config or Config.from_env()
    transcript = fetch_transcript(
        url_or_id, preferred_languages=config.preferred_languages
    )
    return summarize_transcript(transcript, config=config, llm=llm)
