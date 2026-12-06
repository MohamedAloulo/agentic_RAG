"""Release gate against the data produced by greenspec/data/prepare.py."""

from fastapi.testclient import TestClient

from api.main import app


def test_example_spec_passes_on_prepared_dataset():
    with TestClient(app) as client:
        assert client.get("/ready").status_code == 200
        spec = client.get("/spec/example").json()
        response = client.post("/evaluate", json=spec)

        assert response.status_code == 200
        report = response.json()
        assert report["snapshot_date"] == "2026-11-18"
        assert report["status"] == "ok"
        assert report["budget"]["passed"]
        assert all(case["decision"]["model"] for case in report["use_cases"])
        assert report["totals"]["savings_pct"]["energy"] >= 60
        assert all(case["id"] + ":" in report["routing_yaml"] for case in report["use_cases"])

        metrics = client.get("/metrics").text
        assert 'greenspec_specs_evaluated_total{status="ok"}' in metrics
        assert "greenspec_co2_saved_kg" in metrics
