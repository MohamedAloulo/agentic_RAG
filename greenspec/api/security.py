"""Keep server secrets (the Gemini API key) away from clients and logs.

- `redact()` removes secret values and anything shaped like a Google API key from text.
- `RedactingFilter` applies it to every log record, so a provider error that quotes a
  request URL with `key=...` never reaches the logs in clear.
- `public_error()` turns an exception into a short, generic message plus an error id for
  the client; the full (redacted) detail goes to the server log under the same id.
"""

from __future__ import annotations

import logging
import os
import re
import uuid

# Environment variables whose values must never be shown.
SECRET_ENV_VARS = ("GOOGLE_API_KEY", "GEMINI_API_KEY", "LANGFUSE_SECRET_KEY")

_PATTERNS = [
    re.compile(r"AIza[0-9A-Za-z_\-]{30,}"),                       # Google API keys
    re.compile(r"(?i)([?&](?:key|api_key)=)[^&\s\"']+"),          # key in a URL query
    re.compile(r"(?i)(x-goog-api-key[\"']?\s*[:=]\s*[\"']?)[^\s\"',}]+"),  # key in a header dump
]

log = logging.getLogger("greenspec.security")


def _secret_values() -> list[str]:
    """Secret values to hide: the secret env vars and the key in its secret file."""
    values = [os.environ.get(name, "").strip() for name in SECRET_ENV_VARS]
    try:
        import config
        from rag_agent.llm import read_key_file

        values.append(read_key_file(config.GOOGLE_API_KEY_FILE))
    except Exception:  # redaction must never fail
        pass
    return [v for v in values if len(v) >= 8]


def redact(text: object) -> str:
    out = str(text)
    for value in _secret_values():
        out = out.replace(value, "[REDACTED]")
    out = _PATTERNS[0].sub("[REDACTED]", out)
    for pattern in _PATTERNS[1:]:
        out = pattern.sub(lambda m: m.group(1) + "[REDACTED]", out)
    return out


class RedactingFilter(logging.Filter):
    """Redact the message template and each argument in place.

    `record.args` keeps its shape: some formatters (uvicorn's access log) unpack it.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = redact(record.msg)
        if isinstance(record.args, tuple):
            record.args = tuple(redact(a) if isinstance(a, str) else a for a in record.args)
        elif isinstance(record.args, dict):
            record.args = {k: redact(v) if isinstance(v, str) else v for k, v in record.args.items()}
        if record.exc_info:
            # Render the traceback now so it can be redacted too.
            text = logging.Formatter().formatException(record.exc_info)
            record.exc_info, record.exc_text = None, None
            text = redact(text)
            if record.args:  # the message is still a %-template: keep the traceback literal
                text = text.replace("%", "%%")
            record.msg = f"{record.msg}\n{text}"
        return True


_installed = False


def install_log_redaction() -> None:
    """Redact every handler of the root and uvicorn loggers (idempotent)."""
    global _installed
    if _installed:
        return
    flt = RedactingFilter()
    for name in ("", "uvicorn", "uvicorn.error", "uvicorn.access", "greenspec"):
        logger = logging.getLogger(name)
        logger.addFilter(flt)
        for handler in logger.handlers:
            handler.addFilter(flt)
    logging.getLogger().addFilter(flt)
    _installed = True


def public_error(exc: BaseException, what: str) -> tuple[str, str]:
    """Log the full redacted error server-side; return (error_id, client message)."""
    error_id = uuid.uuid4().hex[:12]
    log.error("%s failed [error_id=%s]: %s: %s", what, error_id, type(exc).__name__, redact(exc))
    return error_id, f"{what} failed. Error id {error_id} (details are in the server log)."


class RateLimiter:
    """Sliding-window limit per client key (in memory, one process).

    Each /chat call spends paid Gemini quota, so one client cannot burn it. Behind a reverse
    proxy, run uvicorn with --proxy-headers --forwarded-allow-ips=<proxy ip> so the client
    address is the real one.
    """

    def __init__(self, limit: int, window_s: float = 60.0):
        import threading
        from collections import defaultdict, deque

        self.limit, self.window_s = limit, window_s
        self._hits: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str, now: float | None = None) -> float | None:
        """Record a hit. Return None if allowed, else the seconds to wait."""
        import time

        if self.limit <= 0:  # 0 disables the limit
            return None
        now = time.monotonic() if now is None else now
        with self._lock:
            hits = self._hits[key]
            while hits and now - hits[0] >= self.window_s:
                hits.popleft()
            if len(hits) >= self.limit:
                return max(0.0, self.window_s - (now - hits[0]))
            hits.append(now)
            if len(self._hits) > 10_000:  # forget idle clients
                for k in [k for k, v in self._hits.items() if not v]:
                    del self._hits[k]
            return None

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()
