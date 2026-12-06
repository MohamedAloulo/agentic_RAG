"""API checks with FastAPI's TestClient on the synthetic dataset."""

from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from api.main import app
from decision import engine

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "spec.yaml"


@pytest.fixture
def client(fixture_data_dir):
    with TestClient(app) as c:
        yield c


@pytest.fixture
def empty_client(tmp_path):
    previous = engine.data_dir()
    empty = tmp_path / "empty"
    empty.mkdir()
    engine.set_data_dir(empty)
    with TestClient(app) as c:
        yield c
    engine.set_data_dir(previous)


def _example():
    return yaml.safe_load(EXAMPLE.read_text(encoding="utf-8"))


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_health_without_data(empty_client):
    assert empty_client.get("/health").status_code == 200


def test_ready(client):
    r = client.get("/ready")
    assert r.status_code == 200 and r.json()["snapshot_date"] == "2026-11-18"


def test_not_ready_without_data(empty_client):
    assert empty_client.get("/ready").status_code == 503


def test_models_filtered(client):
    body = client.get("/models", params={"task": "coding", "length": "Medium"}).json()
    assert body["count"] == len(body["models"]) == 6
    assert {m["length"] for m in body["models"]} == {"Medium"}
    assert all("score" in m for m in body["models"])
    assert "Google" in body["providers"]
    # NaN scores serialise as null, not as invalid JSON
    assert any(m["score"] is None for m in body["models"])


def test_models_all(client):
    body = client.get("/models").json()
    assert "score_general" in body["models"][0]


def test_models_bad_query(client):
    assert client.get("/models", params={"length": "Huge"}).status_code == 422


def test_example_spec(client):
    assert client.get("/spec/example").json()["project"] == "Acme support app"


def test_evaluate_example_spec(client):
    r = client.post("/evaluate", json=_example())
    assert r.status_code == 200
    report = r.json()
    assert {"snapshot_date", "use_cases", "totals", "budget", "routing_yaml", "status"} <= set(report)
    assert [u["id"] for u in report["use_cases"]] == ["faq_bot", "contract_summary", "code_assistant"]


def test_evaluate_invalid_spec(client):
    spec = _example()
    spec["use_cases"][0]["business"]["min_quality"] = 85
    del spec["use_cases"][0]["dev"]["task"]
    r = client.post("/evaluate", json=spec)
    assert r.status_code == 422
    detail = r.json()["detail"]
    assert any("write 0.85" in e for e in detail["errors"])
    assert detail["missing"] == ["use_cases[0].dev.task"]


def test_evaluate_without_data(empty_client):
    r = empty_client.post("/evaluate", json=_example())
    assert r.status_code == 503 and "prepare.py" in r.json()["detail"]


def test_metrics(client):
    client.post("/evaluate", json=_example())
    text = client.get("/metrics").text
    assert "greenspec_specs_evaluated_total" in text
    assert "greenspec_co2_saved_kg" in text
    assert "http_requests_total" in text


def test_cors_for_vite_dev_server(client):
    r = client.options("/evaluate", headers={
        "Origin": "http://localhost:5173", "Access-Control-Request-Method": "POST"})
    assert r.headers.get("access-control-allow-origin") == "http://localhost:5173"


def test_chat_not_wired_yet(client):
    assert client.post("/chat", json={"thread_id": "t", "message": "hi"}).status_code == 501
