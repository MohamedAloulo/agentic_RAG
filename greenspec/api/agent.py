"""The chat agent behind POST /chat, loaded once per process.

Loading is slow (embedding model, Qdrant, knowledge ingestion) and needs the LLM provider (Gemini or Ollama) to answer,
so it is kept out of the request path of every other endpoint:
- the heavy imports happen only here, on first use;
- the API starts it in a background thread at startup (GREENSPEC_AGENT_WARMUP, default on),
  so /health and /evaluate are available immediately;
- if loading fails, /chat returns 503 with the reason and the next call retries.
"""

from __future__ import annotations

import logging
import os
import sys
import threading

from api.security import redact

log = logging.getLogger("greenspec.agent")

_lock = threading.Lock()
_chat = None          # core.chat_interface.ChatInterface once loaded
_last_error: str | None = None
_loading = False


class AgentUnavailable(RuntimeError):
    """The agent cannot answer. The message is safe to show to a client."""


def _safe_reason(exc: BaseException) -> str:
    """What a client may see about a load failure: config errors are written to be shown
    (they never contain secrets); anything else stays in the server log."""
    from rag_agent.llm import LLMConfigError

    if isinstance(exc, LLMConfigError):
        return str(exc)
    return f"{type(exc).__name__} while loading the agent (details are in the server log)."


def warmup_enabled() -> bool:
    return os.environ.get("GREENSPEC_AGENT_WARMUP", "true").lower() != "false"


def _load():
    # The RAG code prints "✓"; on a Windows console (cp1252) that raises UnicodeEncodeError.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")

    # Fail fast (before loading the embedding model) when the provider or its key is missing.
    from rag_agent.llm import check_config
    check_config()

    from core.chat_interface import ChatInterface
    from core.rag_system import RAGSystem
    from scripts.ingest_knowledge import ensure_knowledge

    rag = RAGSystem()
    rag.initialize()
    download = os.environ.get("GREENSPEC_DOWNLOAD_PAPER", "true").lower() != "false"
    ensure_knowledge(rag, download=download)  # skips files already ingested
    return ChatInterface(rag)


def get_chat():
    """Return the loaded ChatInterface, loading it if needed. Raises AgentUnavailable."""
    global _chat, _last_error, _loading
    if _chat is not None:
        return _chat
    with _lock:
        if _chat is None:
            _loading = True
            try:
                _chat = _load()
                _last_error = None
                log.info("Chat agent ready.")
            except Exception as e:
                _last_error = _safe_reason(e)
                log.error("Chat agent failed to load: %s: %s", type(e).__name__, redact(e))
                raise AgentUnavailable(_last_error) from e
            finally:
                _loading = False
    return _chat


def warm_up_in_background() -> None:
    def run():
        try:
            get_chat()
        except AgentUnavailable:
            pass
    threading.Thread(target=run, name="greenspec-agent-warmup", daemon=True).start()


def status() -> dict:
    if _chat is not None:
        return {"agent": "ready"}
    if _loading:
        return {"agent": "loading"}
    return {"agent": "error", "error": _last_error} if _last_error else {"agent": "not loaded"}


def set_chat_for_tests(chat) -> None:
    """Inject a fake ChatInterface (anything with ask(thread_id, message) and reset)."""
    global _chat, _last_error
    _chat, _last_error = chat, None
