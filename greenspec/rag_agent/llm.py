"""Build the chat model for the agent: Gemini (default) or a local Ollama model.

The Gemini API key is read only here, wrapped in a SecretStr, and never stored in config,
logged, put in a prompt, or returned to a client. It comes from a secret file
(config.GOOGLE_API_KEY_FILE: greenspec/secrets/google_api_key, or the Docker secret
/run/secrets/google_api_key); the GOOGLE_API_KEY environment variable is only a fallback.
"""

from __future__ import annotations

import os

from pydantic import SecretStr

import config

PROVIDERS = ("gemini", "ollama")


class LLMConfigError(RuntimeError):
    """The chat model cannot be built from the current settings. Messages never contain secrets."""


def provider() -> str:
    name = config.LLM_PROVIDER.strip().lower()
    if name not in PROVIDERS:
        raise LLMConfigError(f"LLM_PROVIDER must be one of {', '.join(PROVIDERS)} (got {name!r}).")
    return name


def model_name() -> str:
    return config.GEMINI_MODEL if provider() == "gemini" else config.LLM_MODEL


def read_key_file(path: str) -> str:
    """The key in a secret file, or "" if the file is missing or empty."""
    try:
        with open(path, encoding="utf-8") as f:
            return f.read().strip()
    except (FileNotFoundError, IsADirectoryError, PermissionError):
        return ""


def _gemini_key() -> SecretStr:
    key = read_key_file(config.GOOGLE_API_KEY_FILE) or os.environ.get("GOOGLE_API_KEY", "").strip()
    if not key:
        raise LLMConfigError("The Gemini API key is not set on the server: put it in "
                             "greenspec/secrets/google_api_key (one line, nothing else). "
                             "The chat agent stays off until it is.")
    return SecretStr(key)


def check_config() -> None:
    """Raise LLMConfigError if the chat model cannot be built (cheap, no network)."""
    if provider() == "gemini":
        _gemini_key()


def _rate_limiter(rpm: int):
    """Pace calls so that no 60 s window holds more than `rpm` of them: a burst of a few,
    then a steady refill. Calls wait instead of failing with 429 RESOURCE_EXHAUSTED."""
    if rpm <= 0:
        return None
    from langchain_core.rate_limiters import InMemoryRateLimiter

    burst = max(1, min(5, rpm // 3))
    return InMemoryRateLimiter(requests_per_second=max(rpm - burst, 1) / 60,
                               check_every_n_seconds=0.2, max_bucket_size=burst)


def build_llm():
    """Return a LangChain chat model with tool calling and structured output."""
    if provider() == "gemini":
        from langchain_google_genai import ChatGoogleGenerativeAI

        return ChatGoogleGenerativeAI(
            model=config.GEMINI_MODEL,
            api_key=_gemini_key(),
            temperature=config.LLM_TEMPERATURE,
            max_retries=config.LLM_MAX_RETRIES,
            timeout=config.LLM_TIMEOUT_S,
            rate_limiter=_rate_limiter(config.GEMINI_RPM),
        )

    from langchain_ollama import ChatOllama

    return ChatOllama(
        model=config.LLM_MODEL,
        base_url=config.OLLAMA_BASE_URL,
        temperature=config.LLM_TEMPERATURE,
        seed=config.LLM_SEED,
    )
