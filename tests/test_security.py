"""The Gemini API key never reaches a client, a log line, the repository or a Docker image."""

import logging
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import config
from api import agent, main
from api.main import app
from api.security import RateLimiter, RedactingFilter, public_error, redact
from rag_agent import llm

ROOT = Path(__file__).resolve().parents[1]
FAKE_KEY = "AIzaSy" + "X" * 33  # shaped like a Google key, not a real one


@pytest.fixture
def gemini_key(monkeypatch):
    monkeypatch.setenv("GOOGLE_API_KEY", FAKE_KEY)
    monkeypatch.setattr(config, "LLM_PROVIDER", "gemini")
    return FAKE_KEY


@pytest.fixture(autouse=True)
def _reset_agent_and_limiter():
    main.chat_limiter.reset()
    yield
    agent.set_chat_for_tests(None)
    main.chat_limiter.reset()


# --- provider factory ---------------------------------------------------------------

def test_missing_key_is_a_clear_config_error(monkeypatch):
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.setattr(config, "LLM_PROVIDER", "gemini")
    with pytest.raises(llm.LLMConfigError, match="GOOGLE_API_KEY is not set"):
        llm.check_config()


def test_unknown_provider_is_rejected(monkeypatch):
    monkeypatch.setattr(config, "LLM_PROVIDER", "openai")
    with pytest.raises(llm.LLMConfigError, match="LLM_PROVIDER"):
        llm.provider()


def test_gemini_model_hides_the_key(gemini_key):
    model = llm.build_llm()
    assert type(model).__name__ == "ChatGoogleGenerativeAI"
    assert model.model.endswith(config.GEMINI_MODEL)
    for text in (repr(model), str(model), model.model_dump_json()):
        assert gemini_key not in text


def test_ollama_needs_no_key(monkeypatch):
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.setattr(config, "LLM_PROVIDER", "ollama")
    llm.check_config()
    assert type(llm.build_llm()).__name__ == "ChatOllama"


# --- redaction -----------------------------------------------------------------------

def test_redact_removes_key_value_and_shapes(gemini_key):
    text = (f"401 for https://generativelanguage.googleapis.com/v1/models?key={gemini_key}&alt=json "
            f"headers={{'x-goog-api-key': '{gemini_key}'}} raw {gemini_key}")
    clean = redact(text)
    assert gemini_key not in clean and "AIza" not in clean
    assert "generativelanguage.googleapis.com" in clean  # the useful part stays


def test_redact_catches_other_google_keys(monkeypatch):
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    other = "AIza" + "b" * 35
    assert other not in redact(f"bad key {other}")


def test_log_filter_redacts_messages_args_and_tracebacks(gemini_key):
    flt = RedactingFilter()
    record = logging.LogRecord("x", logging.ERROR, __file__, 1, "call failed: %s", (gemini_key,), None)
    flt.filter(record)
    assert gemini_key not in record.getMessage()
    try:
        raise RuntimeError(f"provider said key={gemini_key}")
    except RuntimeError:
        import sys
        record = logging.LogRecord("x", logging.ERROR, __file__, 1, "boom", (), sys.exc_info())
    flt.filter(record)
    assert gemini_key not in record.getMessage() and record.exc_info is None


def test_public_error_is_generic_and_logged_redacted(gemini_key, caplog):
    with caplog.at_level(logging.ERROR, logger="greenspec.security"):
        error_id, message = public_error(RuntimeError(f"bad request key={gemini_key}"), "The chat agent")
    assert error_id in message and "bad request" not in message and gemini_key not in message
    assert error_id in caplog.text and gemini_key not in caplog.text


# --- the API never shows the key ---------------------------------------------------

def test_chat_provider_failure_does_not_leak(gemini_key, caplog):
    class LeakyChat:
        def ask(self, thread_id, message):
            raise RuntimeError(f"PermissionDenied for ?key={gemini_key}")
    agent.set_chat_for_tests(LeakyChat())
    with TestClient(app) as client:
        r = client.post("/chat", json={"message": "hi"})
    assert r.status_code == 503
    assert gemini_key not in r.text and "PermissionDenied" not in r.text and "error id" in r.text.lower()
    assert gemini_key not in caplog.text


def test_chat_load_failure_does_not_leak(gemini_key, monkeypatch):
    def boom():
        raise ValueError(f"API key not valid: {gemini_key}")
    agent.set_chat_for_tests(None)
    monkeypatch.setattr(agent, "_load", boom)
    with TestClient(app) as client:
        r = client.post("/chat", json={"message": "hi"})
        status = client.get("/chat/status").text
    assert r.status_code == 503 and gemini_key not in r.text and gemini_key not in status


def test_missing_key_reason_is_shown(monkeypatch):
    """The config error is safe and useful, so /chat/status explains it."""
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.setattr(config, "LLM_PROVIDER", "gemini")
    agent.set_chat_for_tests(None)
    monkeypatch.setattr(agent, "_load", lambda: llm.check_config())
    with TestClient(app) as client:
        assert "GOOGLE_API_KEY is not set" in client.post("/chat", json={"message": "hi"}).json()["detail"]
        assert "GOOGLE_API_KEY is not set" in client.get("/chat/status").json()["error"]


def test_no_endpoint_returns_the_key(gemini_key):
    with TestClient(app) as client:
        for path in ("/health", "/ready", "/chat/status", "/metrics", "/openapi.json", "/spec/example"):
            assert gemini_key not in client.get(path).text, path


# --- rate limit --------------------------------------------------------------------

def test_rate_limiter_window():
    rl = RateLimiter(2, window_s=60)
    assert rl.check("a", now=0) is None and rl.check("a", now=1) is None
    assert rl.check("a", now=2) == pytest.approx(58)
    assert rl.check("b", now=2) is None          # per client
    assert rl.check("a", now=60.5) is None       # the first hit has left the window
    assert RateLimiter(0).check("a") is None     # 0 disables


def test_chat_returns_429_over_the_limit(monkeypatch):
    class Echo:
        def ask(self, thread_id, message):
            return {"answer": "ok", "needs_clarification": False, "question": None}
    agent.set_chat_for_tests(Echo())
    monkeypatch.setattr(main, "chat_limiter", RateLimiter(2, window_s=60))
    with TestClient(app) as client:
        codes = [client.post("/chat", json={"message": "hi"}).status_code for _ in range(3)]
        last = client.post("/chat", json={"message": "hi"})
    assert codes == [200, 200, 429]
    assert int(last.headers["Retry-After"]) >= 1


# --- the key cannot be committed or baked into an image ----------------------------

def _git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout


def test_env_file_is_gitignored():
    assert _git("check-ignore", "greenspec/.env").strip() == "greenspec/.env"


def test_no_key_in_tracked_files():
    import re
    pattern = re.compile(r"AIza[0-9A-Za-z_\-]{35}")
    leaks = []
    for name in _git("ls-files").splitlines():
        path = ROOT / name
        if name.endswith((".lock", ".pdf", ".png", ".jpg", ".parquet", ".csv")) or not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        if pattern.search(text) or re.search(r"(?m)^[ \t]*GOOGLE_API_KEY[ \t]*=[ \t]*[^\s#]", text):
            leaks.append(name)
    assert leaks == []


def test_env_example_has_an_empty_key():
    text = (ROOT / "greenspec" / ".env.example").read_text(encoding="utf-8")
    assert "GOOGLE_API_KEY=" in text and "LLM_PROVIDER=gemini" in text


@pytest.mark.parametrize("folder", [".", "greenspec"])
def test_dockerignore_excludes_env(folder):
    lines = (ROOT / folder / ".dockerignore").read_text(encoding="utf-8").splitlines()
    assert any(line.strip() in {".env", "**/.env"} for line in lines)
