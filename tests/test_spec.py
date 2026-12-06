"""Spec validation: the example loads, invalid specs are rejected with readable errors."""

import copy
import typing
from pathlib import Path

import pytest

import config
from decision import engine
from decision.spec import Spec, SpecError, Task, dump_spec, load_spec, parse_spec

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "spec.yaml"

VALID = {
    "project": "Test app",
    "budget": {"max_co2_kg_per_year": 500},
    "use_cases": [{
        "id": "faq_bot",
        "business": {"requests_per_day": 50000, "min_quality": 0.85},
        "design": {"answer_length": "Short", "max_response_s": 4},
        "dev": {"task": "general", "allowed_providers": ["OpenAI", "Google"], "reasoning_level": "any"},
    }],
}


def _with(path: str, value):
    """Copy of VALID with one field changed (value=... deletes it). Path like 'use_cases.0.business.min_quality'."""
    data = copy.deepcopy(VALID)
    *parents, last = path.split(".")
    node = data
    for p in parents:
        node = node[int(p)] if p.isdigit() else node[p]
    if value is ...:
        del node[int(last) if last.isdigit() else last]
    else:
        node[int(last) if last.isdigit() else last] = value
    return data


def test_example_spec_loads():
    spec = load_spec(EXAMPLE)
    assert spec.project == "Acme support app"
    assert [uc.id for uc in spec.use_cases] == ["faq_bot", "contract_summary", "code_assistant"]
    assert spec.budget.max_co2_kg_per_year > 0


def test_defaults():
    data = _with("use_cases.0.dev", {"task": "coding"})
    del data["budget"]
    spec = parse_spec(data)
    uc = spec.use_cases[0]
    assert spec.baseline_model == config.BASELINE_MODEL
    assert spec.budget is None
    assert uc.dev.reasoning_level == "any"
    assert uc.dev.allowed_providers is None


def test_task_vocabulary_matches_engine():
    assert set(typing.get_args(Task)) == set(engine.TASKS)


def test_empty_provider_list_means_any():
    spec = parse_spec(_with("use_cases.0.dev.allowed_providers", [" ", ""]))
    assert spec.use_cases[0].dev.allowed_providers is None


def test_round_trip_yaml():
    spec = load_spec(EXAMPLE)
    assert load_spec(dump_spec(spec)) == spec


def test_load_from_yaml_text():
    assert isinstance(load_spec("project: x\nuse_cases:\n" + "\n".join([
        "  - id: a",
        "    business: {requests_per_day: 10, min_quality: 0.5}",
        "    design: {answer_length: Medium}",
        "    dev: {task: reasoning}",
    ])), Spec)


@pytest.mark.parametrize("path,value,expected", [
    ("use_cases.0.business.min_quality", 85, "write 0.85"),
    ("use_cases.0.business.min_quality", 0, "min_quality"),
    ("use_cases.0.business.min_quality", 1.5, "min_quality"),
    ("use_cases.0.business.requests_per_day", -10, "requests_per_day"),
    ("use_cases.0.design.answer_length", "Extra Long", "answer_length"),
    ("use_cases.0.design.max_response_s", 0, "max_response_s"),
    ("use_cases.0.dev.task", "cooking", "task"),
    ("use_cases.0.dev.reasoning_level", "extreme", "reasoning_level"),
    ("use_cases.0.id", "FAQ Bot", "id"),
    ("use_cases.0.business.min_qualty", 0.8, "min_qualty"),   # typo: unknown key
    ("budget.max_co2_kg_per_year", -1, "max_co2_kg_per_year"),
    ("use_cases", [], "use_cases"),
    ("project", "", "project"),
])
def test_invalid_values_are_rejected(path, value, expected):
    with pytest.raises(SpecError) as exc:
        parse_spec(_with(path, value))
    assert expected in str(exc.value)


@pytest.mark.parametrize("path", [
    "use_cases.0.business.requests_per_day",
    "use_cases.0.business.min_quality",
    "use_cases.0.design.answer_length",
    "use_cases.0.dev.task",
    "use_cases.0.dev",
])
def test_missing_fields_are_listed(path):
    with pytest.raises(SpecError) as exc:
        parse_spec(_with(path, ...))
    assert path.replace(".0.", "[0].") in exc.value.missing


def test_duplicate_ids_rejected():
    data = copy.deepcopy(VALID)
    data["use_cases"].append(copy.deepcopy(data["use_cases"][0]))
    with pytest.raises(SpecError, match="duplicate use case id"):
        parse_spec(data)


@pytest.mark.parametrize("text", ["", "- just\n- a list\n", "project: [unclosed"])
def test_not_a_spec(text):
    with pytest.raises(SpecError):
        load_spec(text)
