"""Shared fixtures.

`fixture_data_dir` writes a small synthetic dataset that follows the column
contract of PLAN.md section 3.A, so engine tests run before prepare.py exists.
Tests on the real files (data/clean/) are marked `real_data` and skip when the
files are missing.
"""

import json
import math
import os

# Tests never load the real chat agent (embedding model, Qdrant, Ollama).
os.environ.setdefault("GREENSPEC_AGENT_WARMUP", "false")

import pandas as pd
import pytest

from decision import engine

CIF = 0.35            # kgCO2e/kWh -> gCO2e per Wh
WATER_PER_WH = 3.5    # mL per Wh
LATEST = "2026-11-18"
OLDER = "2026-10-01"

# model, provider, reasoning, score_general, score_coding, energy_wh at Medium, response_time_s at Medium
MODELS = [
    ("GPT-5 (high)",    "OpenAI",    "high",    45.0, 60.0,  20.0,  30.0),
    ("Fast Sonnet",     "Anthropic", "default", 40.0, 55.0,   3.0,   3.0),
    ("Mid Pro",         "Google",    "default", 35.0, 50.0,   2.0,   5.0),
    ("Small (minimal)", "OpenAI",    "minimal", 30.0, 30.0,   0.5,   2.0),
    ("Tiny",            "Meta",      "default", 15.0, None,   0.1,   1.0),
    ("NoScore",         "Meta",      "default", None, None,   0.05,  0.8),
]
LENGTH_FACTOR = {"Short": 0.4, "Medium": 1.0, "Long": 1.6}

EQUIVALENTS = {
    "household_mwh": {"value": 1.095, "label": "household energy per year"},
    "university_mwh": {"value": 1202.0, "label": "university energy per year"},
    "car_tons": {"value": 4.6, "label": "gasoline car per year"},
    "flight_tons": {"value": 504.0, "label": "transatlantic flight"},
    "pool_kl": {"value": 2500.0, "label": "olympic swimming pool"},
    "person_water_kl": {"value": 1.2, "label": "person drinking water per year"},
}


def _rows(date: str, energy_scale: float = 1.0, skip=()):
    rows = []
    for model, provider, reasoning, general, coding, energy, rt in MODELS:
        for length, f in LENGTH_FACTOR.items():
            if (model, length) in skip:
                continue
            e = energy * f * energy_scale
            nan = float("nan")
            rows.append({
                "snapshot_date": pd.Timestamp(date), "model": model, "api_id": model.lower().replace(" ", "-"),
                "provider": provider, "host": f"{provider} cloud", "hardware": "H100", "size_class": "Large",
                "length": length, "output_tokens": {"Short": 300, "Medium": 1000, "Long": 1500}[length],
                "context_window": 128_000, "reasoning_level": reasoning,
                "response_time_s": rt * f,
                "energy_wh": e, "energy_wh_std": e * 0.1,
                "carbon_g": e * CIF, "carbon_g_std": e * CIF * 0.1,
                "water_ml": e * WATER_PER_WH, "water_ml_std": e * WATER_PER_WH * 0.2,
                "score_general": general if general is not None else nan,
                "score_reasoning": general if general is not None else nan,
                "score_coding": coding if coding is not None else nan,
                "score_agentic": nan, "score_instruction": nan,
                "score_long_context": nan, "score_factual": nan,
            })
    return rows


@pytest.fixture
def fixture_data_dir(tmp_path):
    # "Tiny" has no Long row, like real models that skip a length.
    latest = pd.DataFrame(_rows(LATEST, skip={("Tiny", "Long")}))
    older = pd.DataFrame(_rows(OLDER, energy_scale=1.2))
    snapshots = pd.concat([older, latest], ignore_index=True)
    models = latest.drop_duplicates("model")[["model", "provider", "reasoning_level", "context_window"]]

    latest.to_parquet(tmp_path / "latest.parquet")
    snapshots.to_parquet(tmp_path / "snapshots.parquet")
    models.to_parquet(tmp_path / "models.parquet")
    (tmp_path / "equivalents.json").write_text(json.dumps(EQUIVALENTS), encoding="utf-8")

    previous = engine.data_dir()
    engine.set_data_dir(tmp_path)
    yield tmp_path
    engine.set_data_dir(previous)


@pytest.fixture
def latest_df(fixture_data_dir):
    return pd.read_parquet(fixture_data_dir / "latest.parquet")


def approx(x, rel=1e-9):
    return pytest.approx(x, rel=rel)


def isnan(x):
    return x is None or (isinstance(x, float) and math.isnan(x))
