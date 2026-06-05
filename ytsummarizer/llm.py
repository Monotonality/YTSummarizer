"""LLM backends for YTSummarizer.

This is the *model* stage of the pipeline. Everything that knows how to talk
to a language model lives here, so the summarizer logic stays independent of
*which* model/provider is used.

There are two interchangeable backends, both exposing the same tiny interface
(:class:`LLMBackend`):

* :class:`G4FLLM`   — **keyless** (default). Uses the ``g4f`` library to reach
  free, no-API-key providers. Zero setup: no install, no download, no account.
* :class:`OllamaLLM` — **local**. Runs a model on your machine via Ollama.
  Fully private/offline, but requires installing Ollama and pulling a model.

Call :func:`make_llm` with a :class:`~ytsummarizer.config.Config` to get the
right backend; the rest of the app never instantiates these classes directly.
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from .config import Config


class LLMError(RuntimeError):
    """Raised when an LLM call fails (provider down, model missing, etc.)."""


class LLMBackend(ABC):
    """Common interface every backend implements.

    Keeping this tiny (just ``generate`` + ``is_available`` + ``describe``)
    means the summarizer and front ends can treat all backends identically.
    """

    @abstractmethod
    def generate(self, prompt: str, system: str | None = None) -> str:
        """Run one prompt through the model and return its text."""

    @abstractmethod
    def is_available(self) -> bool:
        """Best-effort check that the backend is ready to use."""

    @abstractmethod
    def describe(self) -> str:
        """Human-readable one-liner for status/UX (e.g. in the web UI)."""


# ---------------------------------------------------------------------------
# Keyless backend (default): g4f -> free providers, no API key required.
# ---------------------------------------------------------------------------


class G4FLLM(LLMBackend):
    """Keyless backend using the ``g4f`` library.

    ``g4f`` aggregates many free LLM providers. We try a configured, ordered
    list of providers (e.g. PollinationsAI, then Yqcloud) and return the first
    non-empty response. If every provider fails, we raise :class:`LLMError`
    with a summary of what went wrong.
    """

    def __init__(self, config: Config | None = None) -> None:
        self.config = config or Config.from_env()

        # Imported lazily so that users who only use the Ollama backend don't
        # need g4f installed. Importing here also lets us silence g4f's noisy
        # logging and its network "version check" before any call is made.
        try:
            import g4f
            import g4f.Provider as providers_module
            from g4f.client import Client
        except Exception as exc:  # pragma: no cover - import-time failure
            raise LLMError(
                "The keyless backend needs the 'g4f' package. "
                "Install it with: pip install -U g4f"
            ) from exc

        # Quieten the library: no debug logs, no startup version-check HTTP.
        try:
            g4f.debug.logging = False
            g4f.debug.version_check = False
        except Exception:
            pass

        self._Client = Client
        self._providers_module = providers_module

        # Resolve provider *names* (strings from config) into provider classes.
        # Unknown names are skipped with a note rather than crashing, so a
        # provider disappearing in a future g4f version degrades gracefully.
        self._providers = []
        self._unknown_providers = []
        for name in self.config.g4f_providers:
            prov = getattr(providers_module, name, None)
            if prov is None:
                self._unknown_providers.append(name)
            else:
                self._providers.append((name, prov))

    def generate(self, prompt: str, system: str | None = None) -> str:
        """Try each configured provider until one returns text."""
        if not self._providers:
            raise LLMError(
                "No usable keyless providers configured "
                f"(unknown: {self._unknown_providers}). "
                "Set YTSUM_G4F_PROVIDERS to valid g4f provider names."
            )

        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})

        errors: list[str] = []
        for name, provider in self._providers:
            try:
                client = self._Client(provider=provider)
                response = client.chat.completions.create(
                    model=self.config.g4f_model,  # "" = provider default
                    messages=messages,
                    # We do our own summarization; never let the provider do a
                    # live web search (slower and off-topic).
                    web_search=False,
                )
                text = (response.choices[0].message.content or "").strip()
                if text:
                    return text
                errors.append(f"{name}: returned empty response")
            except Exception as exc:
                errors.append(f"{name}: {type(exc).__name__}: {exc}")

        raise LLMError(
            "All keyless providers failed:\n  - " + "\n  - ".join(errors)
        )

    def is_available(self) -> bool:
        """Keyless backend is 'configured' as long as we have providers.

        We deliberately do **not** make a live test call here: that would slow
        every health check and free providers are flaky enough that a single
        transient failure would wrongly report "unavailable". Real failures
        surface (with provider details) when a summary is actually requested.
        """
        return bool(self._providers)

    def describe(self) -> str:
        names = "/".join(name for name, _ in self._providers) or "none"
        model = self.config.g4f_model or "auto"
        return f"Keyless (g4f via {names}, model={model})"


# ---------------------------------------------------------------------------
# Local backend: Ollama running a model on this machine.
# ---------------------------------------------------------------------------


class OllamaLLM(LLMBackend):
    """Backend that generates text with a local Ollama model.

    A single instance holds one configured ``ollama.Client`` (an HTTP
    connection to the Ollama server) and reuses it for every call.
    """

    def __init__(self, config: Config | None = None) -> None:
        self.config = config or Config.from_env()

        # Imported lazily so the keyless default works even if 'ollama' isn't
        # installed.
        try:
            from ollama import Client
        except Exception as exc:  # pragma: no cover
            raise LLMError(
                "The Ollama backend needs the 'ollama' package. "
                "Install it with: pip install ollama"
            ) from exc

        # The client just needs the base URL; no connection until first use.
        self._client = Client(host=self.config.ollama_host)

    def generate(self, prompt: str, system: str | None = None) -> str:
        """Run a single prompt through the model and return its text."""
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})

        try:
            response = self._client.chat(
                model=self.config.ollama_model,
                messages=messages,
                options={"temperature": self.config.temperature},
            )
        except Exception as exc:
            raise LLMError(
                f"Ollama request failed (model={self.config.ollama_model!r}, "
                f"host={self.config.ollama_host!r}): {exc}. "
                "Is the Ollama server running and the model pulled?"
            ) from exc

        return response["message"]["content"].strip()

    def is_available(self) -> bool:
        """True only if the server responds and the model is pulled."""
        try:
            listing = self._client.list()
        except Exception:
            return False

        wanted = self.config.ollama_model.split(":")[0]
        for model in getattr(listing, "models", []):
            name = getattr(model, "model", "") or ""
            if name == self.config.ollama_model or name.split(":")[0] == wanted:
                return True
        return False

    def describe(self) -> str:
        return f"Ollama (local, model={self.config.ollama_model})"


# ---------------------------------------------------------------------------
# Factory
# ---------------------------------------------------------------------------


def make_llm(config: Config | None = None) -> LLMBackend:
    """Build the backend selected by ``config.backend``.

    This is the only function the rest of the app should use to obtain an LLM,
    so switching backends is a one-line config change everywhere.
    """
    config = config or Config.from_env()
    backend = (config.backend or "g4f").lower()

    if backend == "g4f":
        return G4FLLM(config)
    if backend == "ollama":
        return OllamaLLM(config)

    raise LLMError(
        f"Unknown backend {config.backend!r}. Use 'g4f' (keyless) or 'ollama'."
    )
