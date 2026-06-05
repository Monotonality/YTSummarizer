"""Command-line interface for YTSummarizer.

Run a summary straight from your terminal::

    python cli.py "https://www.youtube.com/watch?v=dQw4w9WgXcQ"

Useful flags::

    --backend g4f|ollama   # keyless (default) or local Ollama
    --model NAME           # override the model for the chosen backend
    --output summary.md    # also write the summary to a file
    --quiet                # print only the summary (no status messages)

This file is deliberately thin: it just parses arguments, calls
:func:`ytsummarizer.summarize_video`, and prints the result. All the real
logic lives in the ``ytsummarizer`` package so the CLI and web app share it.
"""

from __future__ import annotations

import argparse
import sys

from ytsummarizer import Config, summarize_video
from ytsummarizer.llm import LLMError, make_llm
from ytsummarizer.transcript import TranscriptError


def _build_parser() -> argparse.ArgumentParser:
    """Define the command-line arguments."""
    parser = argparse.ArgumentParser(
        prog="ytsummarizer",
        description="Summarize a YouTube video with an LLM "
        "(keyless by default; optional local Ollama).",
    )
    parser.add_argument(
        "url",
        help="YouTube URL (watch/share/shorts/embed) or a bare 11-char ID.",
    )
    parser.add_argument(
        "--backend",
        default=None,
        choices=["g4f", "ollama"],
        help="LLM backend: 'g4f' (keyless, default) or 'ollama' (local).",
    )
    parser.add_argument(
        "--model",
        default=None,
        help="Model to use for the chosen backend (e.g. gpt-4o-mini for g4f, "
        "gemma3:4b for ollama). Leave unset for the backend's default.",
    )
    parser.add_argument(
        "--output",
        "-o",
        default=None,
        help="Optional path to also write the Markdown summary to.",
    )
    parser.add_argument(
        "--quiet",
        "-q",
        action="store_true",
        help="Print only the summary, suppressing progress/status text.",
    )
    return parser


def _log(message: str, *, quiet: bool) -> None:
    """Print status text to stderr unless ``--quiet`` was passed.

    We use stderr for status so that stdout contains only the summary,
    making ``python cli.py URL > out.md`` produce a clean file.
    """
    if not quiet:
        print(message, file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    """CLI entry point. Returns a process exit code (0 = success)."""
    # Summaries can contain non-ASCII characters (accents, emoji, smart
    # quotes). On Windows the console defaults to a legacy codepage and would
    # raise UnicodeEncodeError on print, so force UTF-8 output where possible.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass

    args = _build_parser().parse_args(argv)

    # Start from environment-driven config, then apply CLI overrides.
    config = Config.from_env()
    if args.backend:
        config.backend = args.backend
    if args.model:
        # Route the override to whichever backend is active.
        if config.backend == "ollama":
            config.ollama_model = args.model
        else:
            config.g4f_model = args.model

    # Build the backend once so we can show what we're using (and reuse it).
    llm = make_llm(config)

    _log(f"Backend: {llm.describe()}", quiet=args.quiet)
    _log(f"Source:  {args.url}", quiet=args.quiet)
    _log("Fetching transcript and summarizing (this can take a bit)...",
         quiet=args.quiet)

    try:
        result = summarize_video(args.url, config=config, llm=llm)
    except TranscriptError as exc:
        # Problem getting captions — user-actionable, so a clean message.
        print(f"Transcript error: {exc}", file=sys.stderr)
        return 2
    except LLMError as exc:
        # Problem talking to Ollama — likely server/model setup.
        print(f"LLM error: {exc}", file=sys.stderr)
        return 3

    # Report a little metadata to stderr, then the summary itself to stdout.
    _log(
        f"Done. Transcript {result.transcript_chars} chars, "
        f"{result.chunk_count} chunk(s), language={result.language}, "
        f"auto-generated={result.is_generated}.",
        quiet=args.quiet,
    )
    print(result.summary)

    if args.output:
        with open(args.output, "w", encoding="utf-8") as fh:
            fh.write(result.summary + "\n")
        _log(f"Summary written to {args.output}", quiet=args.quiet)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
