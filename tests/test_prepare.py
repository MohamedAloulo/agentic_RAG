from pathlib import Path

import numpy as np
import pandas as pd
import pytest

DATA = Path(__file__).resolve().parents[1] / "greenspec" / "data" / "clean"


@pytest.fixture(scope="module")
def history():
    return pd.read_parquet(DATA / "snapshots.parquet")


def test_history(history):
    assert history.shape == (59402, 52)
    assert history.snapshot_date.nunique() == 402
    assert not history.duplicated(["snapshot_date", "model", "length"]).any()


def test_positive_impacts(history):
    impact = history[["energy_wh", "carbon_g", "water_ml"]]
    assert impact.notna().all().all() and (impact > 0).all().all()


def test_benchmarks(history):
    benchmarks = list(history.loc[:, "aa_index":"mmmu_pro"].columns)
    for col in benchmarks + list(history.filter(regex="^score_").columns):
        assert history[col].dropna().between(0, 100).all(), col


def test_carbon_formula(history):
    np.testing.assert_allclose(history.carbon_g, history.energy_wh * history.cif, rtol=0.02)


def test_water_formula(history):
    np.testing.assert_allclose(history.water_ml, history.water_site_ml + history.water_source_ml, rtol=0.02)


def test_latest(history):
    latest = pd.read_parquet(DATA / "latest.parquet")
    expected = history.loc[history.snapshot_date == pd.Timestamp("2026-11-18")].reset_index(drop=True)
    pd.testing.assert_frame_equal(latest, expected)
    assert len(latest) == 164 and latest.model.nunique() == 61
    assert set(latest.length) == {"Short", "Medium", "Long"}
    gpt = latest[(latest.model == "GPT-5 (high)") & (latest.length == "Medium")]
    assert gpt.energy_wh.item() == pytest.approx(21.72, abs=0.01)


def test_catalog():
    latest = pd.read_parquet(DATA / "latest.parquet")
    catalog = pd.read_parquet(DATA / "models.parquet").set_index("model")
    assert catalog.index.is_unique and set(catalog.index) == set(latest.model)
    for model, rows in latest.groupby("model"):
        assert list(catalog.loc[model, "available_lengths"]) == rows.sort_values("output_tokens").length.tolist()
    scores = latest.filter(regex="^score_").columns.tolist()
    pd.testing.assert_frame_equal(catalog[scores].sort_index(), latest.groupby("model")[scores].mean())
