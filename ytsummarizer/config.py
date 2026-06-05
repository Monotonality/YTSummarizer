"""Central configuration for YTSummarizer.

Every tunable knob lives here in one :class:`Config` dataclass so the rest of
the code never hard-codes magic values. Each field can be overridden in three
ways (in increasing order of precedence):

1. The default value defined on the dataclass.
2. An environment variable (see :meth:`Config.from_env`).
3. An explicit argument passed by the caller (CLI flag, web request, etc.).

Keeping all configuration in a plain dataclass makes it trivial to construct
different configs for the CLI, the web server, and the tests without any
global state.

Backends
--------
YTSummarizer can talk to the LLM in two ways, chosen by :attr:`Config.backend`:

* ``"g4f"`` (default) — a **keyless** backend. It uses the ``g4f`` library to
  reach free, no-API-key providers (e.g. PollinationsAI, Yqcloud). Nothing to
  install/download, no account. This is the zero-setup default.
* ``"ollama"`` — a **local** backend that runs a model on your own machine via
  the Ollama server. Private and offline, but you must install Ollama and pull
  a model first.
"""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass
class Config:
    """Runtime settings shared by the whole application.

    Attributes
    ----------
    backend:
        Which LLM backend to use: ``"g4f"`` (keyless, default) or
        ``"ollama"`` (local).
    temperature:
        Sampling temperature for the LLM. Lower = more focused/deterministic,
        which is what we want for faithful summaries. (Honoured by the Ollama
        backend; keyless providers may ignore it.)
    chunk_char_size:
        Maximum number of transcript characters fed to the model in a single
        "map" pass. Long videos are split into chunks of roughly this size so
        we never overflow the model's context window. ~6000 chars is a safe,
        conservative window for small models.
    chunk_overlap:
        Number of characters each chunk shares with the previous one. A little
        overlap stops us from cutting a sentence/idea cleanly in half between
        chunks.
    request_timeout:
        Seconds to wait for a single generation call before giving up.
    preferred_languages:
        Ordered list of transcript language codes to try when a video has
        captions in multiple languages.

    g4f_model:
        Model name to request from the keyless backend. Empty string means
        "let the provider choose its default", which is the most compatible
        option across free providers.
    g4f_providers:
        Ordered list of ``g4f`` provider names to try. The first one that
        returns a non-empty answer wins; the rest act as fallbacks. Defaults
        are the ones verified to work without any API key.

    ollama_model:
        Name of the Ollama model to use (must be pulled locally).
    ollama_host:
        Base URL of the Ollama server.
    """

    # --- Backend selection ---
    backend: str = "g4f"

    # --- Shared generation/chunking settings ---
    temperature: float = 0.2
    chunk_char_size: int = 6000
    chunk_overlap: int = 200
    request_timeout: int = 300
    preferred_languages: tuple[str, ...] = ("en", "en-US", "en-GB")

    # --- Keyless (g4f) backend settings ---
    g4f_model: str = ""
    g4f_providers: tuple[str, ...] = ("PollinationsAI", "Yqcloud")

    # --- Local (Ollama) backend settings ---
    ollama_model: str = "gemma3:4b"
    ollama_host: str = "http://localhost:11434"

    @classmethod
    def from_env(cls) -> "Config":
        """Build a :class:`Config`, letting environment variables win.

        Recognised variables (all optional):

        * ``YTSUM_BACKEND``        -> :attr:`backend` (``g4f`` or ``ollama``)
        * ``YTSUM_TEMPERATURE``    -> :attr:`temperature`
        * ``YTSUM_CHUNK_SIZE``     -> :attr:`chunk_char_size`
        * ``YTSUM_TIMEOUT``        -> :attr:`request_timeout`
        * ``YTSUM_G4F_MODEL``      -> :attr:`g4f_model`
        * ``YTSUM_G4F_PROVIDERS``  -> :attr:`g4f_providers` (comma-separated)
        * ``YTSUM_OLLAMA_MODEL`` / ``YTSUM_MODEL`` -> :attr:`ollama_model`
        * ``YTSUM_OLLAMA_HOST`` / ``OLLAMA_HOST``  -> :attr:`ollama_host`

        This is the single place that reads the environment, so the rest of
        the code stays free of ``os.environ`` lookups.
        """
        defaults = cls()

        providers_env = os.getenv("YTSUM_G4F_PROVIDERS")
        providers = (
            tuple(p.strip() for p in providers_env.split(",") if p.strip())
            if providers_env
            else defaults.g4f_providers
        )

        return cls(
            backend=os.getenv("YTSUM_BACKEND", defaults.backend).lower(),
            temperature=float(
                os.getenv("YTSUM_TEMPERATURE", defaults.temperature)
            ),
            chunk_char_size=int(
                os.getenv("YTSUM_CHUNK_SIZE", defaults.chunk_char_size)
            ),
            request_timeout=int(
                os.getenv("YTSUM_TIMEOUT", defaults.request_timeout)
            ),
            g4f_model=os.getenv("YTSUM_G4F_MODEL", defaults.g4f_model),
            g4f_providers=providers,
            # Respect the older YTSUM_MODEL var too for backwards-compat.
            ollama_model=os.getenv(
                "YTSUM_OLLAMA_MODEL",
                os.getenv("YTSUM_MODEL", defaults.ollama_model),
            ),
            ollama_host=os.getenv(
                "YTSUM_OLLAMA_HOST",
                os.getenv("OLLAMA_HOST", defaults.ollama_host),
            ),
        )
