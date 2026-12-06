"""Agent pieces that run without Ollama: data tools, ask() turn handling, POST /chat."""

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, HumanMessage

from api import agent
from api.main import app
from core.chat_interface import ChatInterface
from decision import engine
from rag_agent.data_tools import DATA_TOOL_NAMES, compare_models, eco_ranking, footprint_at_scale, recommend_model

pytestmark = pytest.mark.usefixtures("fixture_data_dir")


# --- data tools ---------------------------------------------------------------------

def test_recommend_tool_matches_engine():
    out = recommend_model.invoke({"task": "general", "answer_length": "Short", "requests_per_day": 50000,
                                  "min_quality": 0.7, "max_response_s": 4})
    rec = engine.recommend("general", "Short", 0.7, max_response_s=4)
    assert f"RECOMMENDED: {rec.decision['model']}" in out
    assert "snapshot 2026-11-18" in out and "answer length Short" in out and "±" in out
    assert "Baseline GPT-5 (high)" in out and "Savings vs baseline" in out


def test_min_quality_is_required():
    assert "min_quality" in recommend_model.tool_call_schema.model_json_schema()["required"]
    with pytest.raises(Exception):
        recommend_model.invoke({"task": "general", "answer_length": "Short", "requests_per_day": 10})


def test_recommend_tool_accepts_provider_string():
    out = recommend_model.invoke({"task": "general", "answer_length": "Medium", "requests_per_day": 1000,
                                  "min_quality": 0.5, "allowed_providers": "Google, Meta"})
    assert "RECOMMENDED: Mid Pro" in out


def test_recommend_tool_reports_blocking_constraint():
    out = recommend_model.invoke({"task": "general", "answer_length": "Medium", "requests_per_day": 1000,
                                  "min_quality": 0.5, "max_response_s": 0.01})
    assert out.startswith("DATA_ERROR") and "max_response_s" in out


def test_compare_tool():
    out = compare_models.invoke({"models": ["GPT-5 (high)", "Small (minimal)"], "answer_length": "Medium",
                                 "requests_per_day": 1000})
    assert "| GPT-5 (high) |" in out and "| Small (minimal) |" in out
    assert "GPT-5 (high) uses 40.00x the energy per query of Small (minimal)." in out  # 20 Wh / 0.5 Wh
    assert "answer length Medium" in out


def test_compare_tool_unknown_model_suggests():
    out = compare_models.invoke({"models": "GPT-5 high, Tiny", "answer_length": "Medium"})
    assert out.startswith("DATA_ERROR") and "GPT-5 (high)" in out


def test_footprint_tool():
    out = footprint_at_scale.invoke({"model": "Mid Pro", "answer_length": "Medium", "requests_per_day": 50000})
    fp = engine.footprint("Mid Pro", "Medium", 50000)
    assert f"{fp['energy_kwh']:,.0f} kWh" in out
    assert "Baseline GPT-5 (high)" in out


def test_eco_ranking_tool():
    out = eco_ranking.invoke({"task": "general", "answer_length": "Short", "top": 3})
    first = engine.eco_ranking("general", "Short").iloc[0]["model"]
    assert f"| 1 | {first} |" in out


def test_tool_factory_includes_data_tools():
    from rag_agent.tools import ToolFactory
    names = {t.name for t in ToolFactory(collection=None).create_tools()}
    assert DATA_TOOL_NAMES <= names and {"search_child_chunks", "retrieve_parent_chunks"} <= names


# --- ask(): one blocking turn, with the clarification pause ---------------------------

class StubGraph:
    """Mimics the compiled graph: first turn pauses for a clarification, second answers."""

    def __init__(self):
        self.messages, self.next = [], ()
        self.calls = []

    def get_state(self, config):
        return SimpleNamespace(next=self.next, values={"messages": list(self.messages)})

    def update_state(self, config, update):
        self.messages += update["messages"]

    def invoke(self, payload, config=None):
        self.calls.append(payload)
        if payload is not None:
            self.messages += payload["messages"]
            self.messages.append(AIMessage(content="What quality floor do you need (e.g. 70% or 85%)?",
                                           name="clarification"))
            self.next = ("request_clarification",)
        else:
            self.messages.append(AIMessage(content="Use Mid Pro."))
            self.next = ()


def _chat_with_stub():
    graph = StubGraph()
    rag = SimpleNamespace(agent_graph=graph, get_config=lambda thread_id=None: {"configurable": {"thread_id": thread_id}})
    return ChatInterface(rag), graph


def test_ask_returns_clarification_then_answer():
    chat, graph = _chat_with_stub()
    first = chat.ask("t1", "Which model for a FAQ bot at 50k/day, short answers?")
    assert first["needs_clarification"] is True
    assert "quality floor" in first["question"]
    second = chat.ask("t1", "85%, no wait limit")
    assert second == {"answer": "Use Mid Pro.", "needs_clarification": False, "question": None}
    assert graph.calls[1] is None  # resumed the paused graph instead of starting over
    assert isinstance(graph.messages[2], HumanMessage) and graph.messages[2].content == "85%, no wait limit"


def test_ask_rejects_empty_message():
    chat, _ = _chat_with_stub()
    with pytest.raises(ValueError):
        chat.ask("t1", "   ")


# --- POST /chat -------------------------------------------------------------------------

class FakeChat:
    def __init__(self):
        self.seen = []
        self.rag_system = SimpleNamespace(reset_thread=lambda thread_id=None: self.seen.append(("reset", thread_id)))

    def ask(self, thread_id, message):
        self.seen.append((thread_id, message))
        if "floor" not in message:
            return {"answer": "What quality floor?", "needs_clarification": True, "question": "What quality floor?"}
        return {"answer": "Use Mid Pro.", "needs_clarification": False, "question": None}


@pytest.fixture
def fake_chat():
    fake = FakeChat()
    agent.set_chat_for_tests(fake)
    yield fake
    agent.set_chat_for_tests(None)


def test_chat_endpoint_conversation(fake_chat):
    with TestClient(app) as client:
        r1 = client.post("/chat", json={"message": "Which model for my FAQ bot?"}).json()
        assert r1["needs_clarification"] is True and r1["thread_id"]
        r2 = client.post("/chat", json={"thread_id": r1["thread_id"], "message": "floor 0.85"}).json()
        assert r2 == {"thread_id": r1["thread_id"], "answer": "Use Mid Pro.", "needs_clarification": False,
                      "question": None}
        assert client.get("/chat/status").json() == {"agent": "ready"}
        assert client.delete(f"/chat/{r1['thread_id']}").json()["reset"] is True


def test_chat_rejects_empty_message(fake_chat):
    with TestClient(app) as client:
        assert client.post("/chat", json={"message": ""}).status_code == 422


def test_chat_503_when_agent_cannot_load(monkeypatch):
    agent.set_chat_for_tests(None)

    def boom():
        raise RuntimeError("Ollama not reachable")
    monkeypatch.setattr(agent, "_load", boom)
    with TestClient(app) as client:
        r = client.post("/chat", json={"message": "hi"})
        assert r.status_code == 503
        assert "Ollama not reachable" not in r.json()["detail"]  # details stay in the server log
        status = client.get("/chat/status").json()
        assert status["agent"] == "error" and "Ollama not reachable" not in status["error"]
        assert client.get("/health").status_code == 200  # the rest of the API is unaffected


def test_chat_503_when_ollama_fails_mid_turn(fake_chat, monkeypatch):
    def fail(thread_id, message):
        raise ConnectionError("connection refused")
    monkeypatch.setattr(fake_chat, "ask", fail)
    with TestClient(app) as client:
        assert client.post("/chat", json={"message": "hi"}).status_code == 503


def test_edited_knowledge_note_is_reindexed(tmp_path, monkeypatch):
    """An edited methodology.md must replace its old chunks, not be skipped."""
    import config
    from core.document_manager import DocumentManager
    from db.parent_store_manager import ParentStoreManager

    monkeypatch.setattr(config, "MARKDOWN_DIR", str(tmp_path / "md"))
    store = ParentStoreManager(tmp_path / "parents")
    deleted = []
    rag = SimpleNamespace(parent_store=store, collection_name="c",
                          vector_db=SimpleNamespace(delete_source=lambda c, s: deleted.append((c, s))))
    for pid in ("methodology_p0", "methodology_p1", "methodology_extra_p0"):
        store.save(pid, "old", {})
    note = tmp_path / "methodology.md"
    note.write_text("old", encoding="utf-8")
    manager = DocumentManager(rag)
    (manager.markdown_dir / "methodology.md").write_text("old", encoding="utf-8")

    assert not manager.is_stale(note)
    note.write_text("new formula", encoding="utf-8")
    assert manager.is_stale(note)
    manager.remove_document(note)
    assert deleted == [("c", "methodology.md")]
    assert sorted(p.stem for p in (tmp_path / "parents").iterdir()) == ["methodology_extra_p0"]
    assert not (manager.markdown_dir / "methodology.md").exists()


def test_data_dictionary_not_rewritten_when_unchanged(tmp_path, monkeypatch):
    """In Docker the copy in knowledge/ can be read-only: don't write it if it's identical."""
    from scripts import ingest_knowledge as ik

    src = tmp_path / "data_dictionary.md"
    src.write_text("columns", encoding="utf-8")
    kdir = tmp_path / "knowledge"
    kdir.mkdir()
    (kdir / "data_dictionary.md").write_text("columns", encoding="utf-8")
    monkeypatch.setattr(ik, "DATA_DICTIONARY", src)
    monkeypatch.setattr(ik, "knowledge_dir", lambda: kdir)
    writes = []
    monkeypatch.setattr(ik.shutil, "copyfile", lambda a, b: writes.append(b))
    ik.copy_data_dictionary()
    assert writes == []
    src.write_text("columns v2", encoding="utf-8")
    ik.copy_data_dictionary()
    assert writes == [kdir / "data_dictionary.md"]
