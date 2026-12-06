"""Engine tests: each expected answer is recomputed directly with pandas."""

from pathlib import Path

import pandas as pd
import pytest

import config
from decision import engine
from conftest import EQUIVALENTS

pytestmark = pytest.mark.usefixtures("fixture_data_dir")


def _expected_choice(df, task, length, min_quality, providers=None, reasoning=None, max_response_s=None):
    col = engine.TASKS[task]
    pool = df[df["length"] == length]
    floor = min_quality * pool[col].max()
    ok = pool[col] >= floor
    if providers:
        ok &= pool["provider"].isin(providers)
    if reasoning:
        ok &= pool["reasoning_level"] == reasoning
    if max_response_s is not None:
        ok &= pool["response_time_s"] <= max_response_s
    passing = pool[ok].sort_values(["energy_wh", "carbon_g", "model"])
    return passing, floor


# --- candidates ---------------------------------------------------------------

def test_candidates_apply_hard_filters(latest_df):
    got = engine.candidates("general", "Medium", max_response_s=4, providers=["openai", "Anthropic"])
    pool = latest_df[latest_df["length"] == "Medium"]
    expected = pool[pool["provider"].isin(["OpenAI", "Anthropic"]) & (pool["response_time_s"] <= 4)]
    assert sorted(got["model"]) == sorted(expected["model"])


def test_candidates_reasoning_any_means_no_filter(latest_df):
    assert len(engine.candidates("general", "Short", reasoning="any")) == (latest_df["length"] == "Short").sum()


# --- recommend ----------------------------------------------------------------

@pytest.mark.parametrize("task,length,min_quality,kwargs", [
    ("general", "Medium", 0.85, {}),
    ("general", "Short", 0.6, {}),
    ("general", "Long", 0.3, {}),
    ("coding", "Medium", 0.8, {}),
    ("general", "Medium", 0.5, {"providers": ["OpenAI"]}),
    ("general", "Medium", 0.5, {"max_response_s": 2.5}),
    ("general", "Medium", 0.5, {"reasoning": "default"}),
])
def test_recommend_is_lowest_energy_row_passing_filters(latest_df, task, length, min_quality, kwargs):
    rec = engine.recommend(task, length, min_quality, **kwargs)
    passing, floor = _expected_choice(latest_df, task, length, min_quality, **kwargs)
    assert rec.decision["model"] == passing.iloc[0]["model"]
    assert rec.quality_floor == pytest.approx(floor, abs=0.01)
    assert [a["model"] for a in rec.alternatives] == list(passing["model"].iloc[1:4])
    # every model at this length is either chosen, an alternative candidate, or rejected with a reason
    pool = latest_df[latest_df["length"] == length]
    assert len(rec.rejected) == len(pool) - len(passing)


def test_floor_uses_best_model_at_length_before_provider_filter():
    rec = engine.recommend("general", "Medium", 0.5, providers=["Meta", "Google"])
    assert rec.best_score == 45.0             # GPT-5 (high), even though OpenAI is not allowed
    assert rec.decision["model"] == "Mid Pro"  # Tiny (15) < floor 22.5


def test_model_without_score_is_never_chosen():
    rec = engine.recommend("general", "Medium", 0.01)
    assert rec.decision["model"] == "Tiny"     # NoScore has lower energy but no score
    assert any(r["model"] == "NoScore" and r["constraint"] == "task_score" for r in rec.rejected)


def test_decision_has_report_contract_keys():
    d = engine.recommend("general", "Short", 0.85).decision
    assert set(d) >= {"model", "api_id", "provider", "host", "reasoning_level", "score", "quality_floor",
                      "energy_wh", "energy_wh_std", "carbon_g", "water_ml", "response_time_s"}


@pytest.mark.parametrize("kwargs,constraint", [
    ({"providers": ["Nobody"]}, "allowed_providers"),
    ({"reasoning": "low"}, "reasoning_level"),
    ({"max_response_s": 0.01}, "max_response_s"),
    ({"providers": ["Meta"], "min_quality": 0.9}, "min_quality"),
])
def test_no_candidate_names_the_last_constraint(kwargs, constraint):
    kwargs = {"min_quality": 0.5, **kwargs}
    with pytest.raises(engine.NoCandidate) as exc:
        engine.recommend("general", "Medium", **kwargs)
    assert exc.value.constraint == constraint


def test_no_candidate_when_task_has_no_scores():
    with pytest.raises(engine.NoCandidate) as exc:
        engine.recommend("factual", "Medium", 0.5)
    assert exc.value.constraint == "task"


@pytest.mark.parametrize("args", [
    ("cooking", "Medium", 0.5), ("general", "Extra Long", 0.5), ("general", "Medium", 0), ("general", "Medium", 1.5),
])
def test_recommend_rejects_bad_input(args):
    with pytest.raises(ValueError):
        engine.recommend(*args)


# --- footprint / baseline -------------------------------------------------------

def test_footprint_is_per_query_times_volume(latest_df):
    fp = engine.footprint("Mid Pro", "Medium", 50_000, days=365)
    row = latest_df[(latest_df["model"] == "Mid Pro") & (latest_df["length"] == "Medium")].iloc[0]
    n = 50_000 * 365
    assert fp["energy_kwh"] == pytest.approx(row["energy_wh"] * n / 1000)
    assert fp["carbon_kg"] == pytest.approx(row["carbon_g"] * n / 1000)
    assert fp["water_l"] == pytest.approx(row["water_ml"] * n / 1000)
    assert fp["energy_kwh_low"] == pytest.approx((row["energy_wh"] - row["energy_wh_std"]) * n / 1000)
    assert fp["energy_kwh_high"] == pytest.approx((row["energy_wh"] + row["energy_wh_std"]) * n / 1000)
    assert fp["range_pct"] == pytest.approx(20.0)  # water std is 20 % in the fixture, the widest


def test_equivalents_divide_by_factors():
    fp = engine.footprint("GPT-5 (high)", "Medium", 1_000_000)
    eq = fp["equivalents"]
    assert eq["households"] == pytest.approx(fp["energy_kwh"] / 1000 / EQUIVALENTS["household_mwh"]["value"])
    assert eq["cars"] == pytest.approx(fp["carbon_kg"] / 1000 / EQUIVALENTS["car_tons"]["value"])
    assert eq["pools"] == pytest.approx(fp["water_l"] / 1000 / EQUIVALENTS["pool_kl"]["value"])


def test_compare_to_baseline_savings(latest_df):
    cmp = engine.compare_to_baseline("Mid Pro", "Medium", 50_000)
    assert cmp["baseline_model"] == config.BASELINE_MODEL
    medium = latest_df[latest_df["length"] == "Medium"].set_index("model")
    expected = (1 - medium.loc["Mid Pro", "energy_wh"] / medium.loc["GPT-5 (high)", "energy_wh"]) * 100
    assert cmp["savings_pct"]["energy"] == pytest.approx(expected, abs=0.05)


def test_baseline_against_itself_saves_nothing():
    cmp = engine.compare_to_baseline(config.BASELINE_MODEL, "Short", 1000)
    assert cmp["savings_pct"] == {"energy": 0.0, "carbon": 0.0, "water": 0.0}


def test_unknown_model_suggests_close_names():
    with pytest.raises(engine.UnknownModel, match="GPT-5 \\(high\\)"):
        engine.footprint("GPT-5 high", "Medium", 100)


def test_model_missing_at_one_length():
    with pytest.raises(engine.UnknownModel, match="no Long row"):
        engine.footprint("Tiny", "Long", 100)


# --- ranking / trend / table -----------------------------------------------------

def test_eco_ranking_is_score_over_energy(latest_df):
    got = engine.eco_ranking("general", "Medium")
    pool = latest_df[(latest_df["length"] == "Medium") & latest_df["score_general"].notna()]
    expected = (pool["score_general"] / pool["energy_wh"]).sort_values(ascending=False)
    assert list(got["eco_score"]) == pytest.approx(list(expected))
    assert "NoScore" not in set(got["model"])


def test_trend_is_sorted_history():
    t = engine.trend("Mid Pro", "Medium", "energy_wh")
    assert list(t["snapshot_date"]) == sorted(t["snapshot_date"])
    assert len(t) == 2
    assert t["energy_wh"].iloc[0] == pytest.approx(t["energy_wh"].iloc[1] * 1.2)


def test_model_table_for_task():
    table = engine.model_table("coding", "Short")
    assert set(table["length"]) == {"Short"}
    assert "score" in table.columns


def test_snapshot_date():
    assert engine.snapshot_date() == "2026-11-18"


def test_missing_files_raise_data_not_ready(tmp_path):
    previous = engine.data_dir()
    empty = tmp_path / "empty"
    empty.mkdir()
    engine.set_data_dir(empty)
    try:
        assert not engine.is_ready()
        with pytest.raises(engine.DataNotReady):
            engine.recommend("general", "Medium", 0.5)
    finally:
        engine.set_data_dir(previous)


# --- real data (skips until prepare.py has run) ----------------------------------

real_data = pytest.mark.skipif(
    not (Path(config.CLEAN_DIR) / "latest.parquet").exists(), reason="run prepare.py first")


@real_data
def test_real_baseline_energy():
    engine.set_data_dir(config.CLEAN_DIR)
    assert engine.model_row("GPT-5 (high)", "Medium")["energy_wh"] == pytest.approx(21.72, abs=0.01)


@real_data
def test_real_recommendation_beats_baseline():
    engine.set_data_dir(config.CLEAN_DIR)
    rec = engine.recommend("general", "Short", 0.85)
    cmp = engine.compare_to_baseline(rec.decision["model"], "Short", 50_000)
    assert cmp["savings_pct"]["energy"] > 0
