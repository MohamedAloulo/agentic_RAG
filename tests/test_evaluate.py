"""evaluate_spec, routing.yaml, Markdown and the CLI exit codes, on the synthetic dataset."""

import copy
import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from decision import engine
from decision.cli import main
from decision.evaluate import evaluate_spec, to_markdown

pytestmark = pytest.mark.usefixtures("fixture_data_dir")

ROOT = Path(__file__).resolve().parents[1]

SPEC = {
    "project": "Test app",
    "baseline_model": "GPT-5 (high)",
    "budget": {"max_co2_kg_per_year": 100_000},
    "use_cases": [
        {"id": "faq_bot",
         "business": {"requests_per_day": 50_000, "min_quality": 0.7},
         "design": {"answer_length": "Short", "max_response_s": 4},
         "dev": {"task": "general"}},
        {"id": "code_assistant",
         "business": {"requests_per_day": 10_000, "min_quality": 0.8},
         "design": {"answer_length": "Medium"},
         "dev": {"task": "coding", "allowed_providers": ["Google", "Anthropic"]}},
    ],
}


def _spec(**changes):
    data = copy.deepcopy(SPEC)
    data.update(changes)
    return data


def test_report_follows_contract():
    r = evaluate_spec(SPEC)
    assert set(r) >= {"snapshot_date", "baseline_model", "use_cases", "totals", "budget", "routing_yaml", "status"}
    uc = r["use_cases"][0]
    assert set(uc) >= {"id", "decision", "alternatives", "footprint_year", "baseline_year", "savings_pct"}
    assert set(uc["footprint_year"]) >= {"energy_kwh", "carbon_kg", "water_l", "range_pct"}
    assert set(r["totals"]) >= {"footprint_year", "baseline_year", "savings_pct", "saved_year", "per_1k_requests"}
    assert set(r["budget"]) == {"max_co2_kg_per_year", "actual_co2_kg_per_year", "passed"}
    assert r["snapshot_date"] == "2026-11-18"
    json.dumps(r)  # serialisable as is


def test_decisions_match_engine():
    r = evaluate_spec(SPEC)
    expected = engine.recommend("general", "Short", 0.7, max_response_s=4)
    assert r["use_cases"][0]["decision"]["model"] == expected.decision["model"]
    assert r["use_cases"][1]["decision"]["model"] == "Mid Pro"  # lowest energy among Google/Anthropic >= floor


def test_footprint_and_totals_add_up():
    r = evaluate_spec(SPEC)
    for uc in r["use_cases"]:
        fp = engine.footprint(uc["decision"]["model"], uc["answer_length"], uc["requests_per_day"])
        assert uc["footprint_year"]["carbon_kg"] == pytest.approx(fp["carbon_kg"], rel=1e-3)
    total = sum(uc["footprint_year"]["energy_kwh"] for uc in r["use_cases"])
    assert r["totals"]["footprint_year"]["energy_kwh"] == pytest.approx(total, rel=1e-3)
    base = sum(uc["baseline_year"]["energy_kwh"] for uc in r["use_cases"])
    assert r["totals"]["savings_pct"]["energy"] == pytest.approx((base - total) / base * 100, abs=0.1)
    assert r["budget"]["actual_co2_kg_per_year"] == r["totals"]["footprint_year"]["carbon_kg"]


def test_per_1k_requests_metric():
    r = evaluate_spec(SPEC)
    uc = r["use_cases"][0]
    assert uc["per_1k_requests"]["energy_wh"] == pytest.approx(uc["decision"]["energy_wh"] * 1000, rel=1e-3)


def test_budget_pass_and_fail():
    assert evaluate_spec(SPEC)["status"] == "ok"
    over = evaluate_spec(_spec(budget={"max_co2_kg_per_year": 1}))
    assert over["status"] == "over_budget"
    assert over["budget"]["passed"] is False


def test_no_budget_passes():
    data = _spec()
    del data["budget"]
    r = evaluate_spec(data)
    assert r["status"] == "ok" and r["budget"]["passed"] is True and r["budget"]["max_co2_kg_per_year"] is None


def test_infeasible_use_case_is_reported_not_raised():
    data = _spec()
    data["use_cases"][1]["dev"]["allowed_providers"] = ["Nobody"]
    r = evaluate_spec(data)
    assert r["status"] == "infeasible"
    assert r["use_cases"][1]["error"]["constraint"] == "allowed_providers"
    assert "decision" not in r["use_cases"][1]
    assert r["budget"]["passed"] is False
    # totals only count the use cases that have a model
    assert r["totals"]["footprint_year"]["energy_kwh"] == r["use_cases"][0]["footprint_year"]["energy_kwh"]


def test_unknown_baseline_is_reported():
    r = evaluate_spec(_spec(baseline_model="GPT-9"))
    assert r["status"] == "infeasible"
    assert r["use_cases"][0]["error"]["constraint"] == "baseline_model"


def test_routing_yaml():
    r = evaluate_spec(SPEC)
    routes = yaml.safe_load(r["routing_yaml"])
    assert list(routes) == ["faq_bot", "code_assistant"]
    assert routes["code_assistant"]["model"] == "Mid Pro"
    assert routes["faq_bot"]["max_output_tokens"] == 300
    assert routes["code_assistant"]["fallbacks"] == [a["api_id"] for a in r["use_cases"][1]["alternatives"]]


def test_markdown_mentions_every_use_case():
    md = to_markdown(evaluate_spec(SPEC))
    assert "faq_bot" in md and "code_assistant" in md and "PASS" in md and "```yaml" in md


# --- CLI ------------------------------------------------------------------------

def _write(tmp_path, data, name="spec.yaml"):
    path = tmp_path / name
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    return str(path)


def test_cli_pass_writes_outputs(tmp_path, fixture_data_dir, capsys):
    out = tmp_path / "reports"
    code = main(["check", _write(tmp_path, SPEC), "--out", str(out), "--data-dir", str(fixture_data_dir)])
    assert code == 0
    assert {p.name for p in out.iterdir()} == {"report.json", "report.md", "routing.yaml"}
    assert json.loads((out / "report.json").read_text(encoding="utf-8"))["status"] == "ok"
    assert "PASS" in capsys.readouterr().out


def test_cli_over_budget_exits_1(tmp_path, fixture_data_dir):
    spec = _write(tmp_path, _spec(budget={"max_co2_kg_per_year": 1}))
    assert main(["check", spec, "--data-dir", str(fixture_data_dir)]) == 1


def test_cli_infeasible_exits_2(tmp_path, fixture_data_dir):
    data = _spec()
    data["use_cases"][0]["design"]["max_response_s"] = 0.01
    assert main(["check", _write(tmp_path, data), "--data-dir", str(fixture_data_dir)]) == 2


def test_cli_invalid_spec_exits_2(tmp_path, fixture_data_dir, capsys):
    data = _spec()
    data["use_cases"][0]["business"]["min_quality"] = 85
    assert main(["check", _write(tmp_path, data), "--data-dir", str(fixture_data_dir)]) == 2
    assert "write 0.85" in capsys.readouterr().err


def test_cli_missing_file_exits_2(tmp_path, fixture_data_dir):
    assert main(["check", str(tmp_path / "nope.yaml"), "--data-dir", str(fixture_data_dir)]) == 2


def test_cli_missing_data_exits_2(tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    assert main(["check", _write(tmp_path, SPEC), "--data-dir", str(empty)]) == 2


def test_cli_json_output(tmp_path, fixture_data_dir, capsys):
    main(["check", _write(tmp_path, SPEC), "--json", "--data-dir", str(fixture_data_dir)])
    assert json.loads(capsys.readouterr().out)["project"] == "Test app"


def test_python_m_greenspec_from_repo_root(tmp_path, fixture_data_dir):
    spec = _write(tmp_path, SPEC)
    proc = subprocess.run([sys.executable, "-m", "greenspec", "check", spec, "--data-dir", str(fixture_data_dir)],
                          cwd=ROOT, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    assert "PASS" in proc.stdout
