"""YTSummarizer
================

A small, self-contained agent that turns a YouTube video into a readable
text summary. By default it uses a **keyless** LLM backend (free providers via
``g4f`` — no API key, no download); it can also use a **local** model served
by `Ollama <https://ollama.com>`_. See :mod:`ytsummarizer.config` for backends.

The package is intentionally split into single-responsibility modules so the
data flow is easy to follow:

    transcript.py  ->  summarizer.py  ->  llm.py
    (get captions)     (orchestrate)      (call the model)

Public surface
--------------
Most callers only need :func:`ytsummarizer.summarizer.summarize_video`, which
is re-exported here for convenience::

    from ytsummarizer import summarize_video
    result = summarize_video("https://www.youtube.com/watch?v=...")
    print(result.summary)
"""

from .config import Config
from .summarizer import SummaryResult, summarize_video

__all__ = ["Config", "SummaryResult", "summarize_video"]

__version__ = "0.1.0"
