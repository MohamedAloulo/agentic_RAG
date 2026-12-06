"""Decision engine: pure pandas functions over the cleaned Parquet files.

Every number GreenSpec shows comes from here. The files are produced by
``data/prepare.py`` and follow the column contract in PLAN.md section 3.A.
They are loaded once and cached; call ``set_data_dir`` to point the engine
at another folder (tests use this).
"""

from __future__ import annotations

import difflib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

import pandas as pd

import config

# --- Vocabulary -------------------------------------------------------------

TASKS: dict[str, str] = {
    "general": "score_general",
    "reasoning": "score_reasoning",
    "coding": "score_coding",
    "agentic": "score_agentic",
    "instruction": "score_instruction",
    "long_context": "score_long_context",
    "factual": "score_factual",
}
LENGTHS = ("Short", "Medium", "Long")
OUTPUT_TOKENS = {"Short": 300, "Medium": 1000, "Long": 1500}  # dataset `Query Length` per category
REASONING_LEVELS = ("default", "minimal", "low", "medium", "high")

# Columns the engine relies on. If prepare.py drifts from the contract, fail loudly.
LATEST_COLUMNS = {
    "snapshot_date", "model", "api_id", "provider", "host", "hardware", "length",
    "output_tokens", "context_window", "reasoning_level", "response_time_s",
    "energy_wh", "energy_wh_std", "carbon_g", "carbon_g_std", "water_ml", "water_ml_std",
    *TASKS.values(),
}
TREND_METRICS = (
    "energy_wh", "carbon_g", "water_ml", "response_time_s", "ttft_p50_s", "tps_p50", *TASKS.values(),
)

EQUIVALENT_KEYS = {
    # output key: (factor key in equivalents.json, footprint quantity it divides)
    "households": ("household_mwh", "energy_mwh"),
    "universities": ("university_mwh", "energy_mwh"),
    "cars": ("car_tons", "carbon_t"),
    "flights": ("flight_tons", "carbon_t"),
    "pools": ("pool_kl", "water_kl"),
    "people_water": ("person_water_kl", "water_kl"),
}


# --- Errors -----------------------------------------------------------------

class DataNotReady(RuntimeError):
    """The cleaned Parquet files are missing or do not follow the contract."""


class UnknownModel(LookupError):
    """No row for this model (and length) in the latest snapshot."""


class NoCandidate(ValueError):
    """No model satisfies the use case. ``constraint`` names the filter that removed the last models."""

    def __init__(self, constraint: str, message: str):
        super().__init__(message)
        self.constraint = constraint


# --- Data loading -----------------------------------------------------------

_data_dir = Path(config.CLEAN_DIR)
_cache: dict[str, object] = {}


def set_data_dir(path: str | Path) -> None:
    """Point the engine at another folder of cleaned files and drop the cache."""
    global _data_dir
    _data_dir = Path(path)
    _cache.clear()


def data_dir() -> Path:
    return _data_dir


def _read_parquet(name: str) -> pd.DataFrame:
    if name not in _cache:
        path = _data_dir / f"{name}.parquet"
        if not path.exists():
            raise DataNotReady(f"{path} not found. Run `uv run python greenspec/data/prepare.py` first.")
        _cache[name] = pd.read_parquet(path)
    return _cache[name]  # type: ignore[return-value]


def latest() -> pd.DataFrame:
    df = _read_parquet("latest")
    missing = LATEST_COLUMNS - set(df.columns)
    if missing:
        raise DataNotReady(f"latest.parquet is missing columns: {sorted(missing)}")
    return df


def snapshots() -> pd.DataFrame:
    return _read_parquet("snapshots")


def models() -> pd.DataFrame:
    return _read_parquet("models")


def equivalents() -> dict:
    if "equivalents" not in _cache:
        path = _data_dir / "equivalents.json"
        if not path.exists():
            raise DataNotReady(f"{path} not found. Run `uv run python greenspec/data/prepare.py` first.")
        _cache["equivalents"] = json.loads(path.read_text(encoding="utf-8"))
    return _cache["equivalents"]  # type: ignore[return-value]


def is_ready() -> bool:
    try:
        latest()
        equivalents()
        return True
    except DataNotReady:
        return False


def snapshot_date() -> str:
    return pd.Timestamp(latest()["snapshot_date"].max()).date().isoformat()


# --- Helpers ----------------------------------------------------------------

def score_column(task: str) -> str:
    try:
        return TASKS[task]
    except KeyError:
        raise ValueError(f"Unknown task {task!r}. Use one of: {', '.join(TASKS)}") from None


def _check_length(length: str) -> None:
    if length not in LENGTHS:
        raise ValueError(f"Unknown length {length!r}. Use one of: {', '.join(LENGTHS)}")


def _at_length(length: str) -> pd.DataFrame:
    _check_length(length)
    return latest()[latest()["length"] == length]


def _normalise_reasoning(reasoning: str | None) -> str | None:
    if reasoning in (None, "", "any"):
        return None
    if reasoning not in REASONING_LEVELS:
        raise ValueError(f"Unknown reasoning level {reasoning!r}. Use any or one of: {', '.join(REASONING_LEVELS)}")
    return reasoning


def _provider_mask(df: pd.DataFrame, providers: Iterable[str] | None) -> pd.Series:
    if not providers:
        return pd.Series(True, index=df.index)
    wanted = {p.strip().lower() for p in providers}
    return df["provider"].str.lower().isin(wanted)


def model_row(model: str, length: str) -> pd.Series:
    """The latest row for (model, length). Raises UnknownModel with close matches."""
    _check_length(length)
    df = latest()
    rows = df[(df["model"] == model) & (df["length"] == length)]
    if rows.empty:
        known = sorted(df["model"].unique())
        if model in known:
            raise UnknownModel(f"{model!r} has no {length} row in the {snapshot_date()} snapshot.")
        close = difflib.get_close_matches(model, known, n=3, cutoff=0.5)
        hint = f" Did you mean: {', '.join(close)}?" if close else ""
        raise UnknownModel(f"Unknown model {model!r}.{hint}")
    return rows.iloc[0]


def _sort_by_footprint(df: pd.DataFrame) -> pd.DataFrame:
    return df.sort_values(["energy_wh", "carbon_g", "model"], kind="mergesort")


def _clean(value):
    """NaN -> None and numpy scalars -> Python, so results serialise to JSON."""
    if value is None:
        return None
    if isinstance(value, float) and pd.isna(value):
        return None
    if hasattr(value, "item"):
        value = value.item()
        if isinstance(value, float) and pd.isna(value):
            return None
    return value


def _option(row: pd.Series, score_col: str, floor: float | None) -> dict:
    """Shape of `decision` / `alternatives` items in the report contract."""
    keys = ("model", "api_id", "provider", "host", "reasoning_level", "energy_wh", "energy_wh_std",
            "carbon_g", "water_ml", "response_time_s")
    out = {k: _clean(row[k]) for k in keys}
    out["score"] = _clean(row[score_col])
    out["quality_floor"] = None if floor is None else round(floor, 2)
    return out


# --- Public API -------------------------------------------------------------

def candidates(task: str, length: str, max_response_s: float | None = None,
               providers: Iterable[str] | None = None, reasoning: str | None = None) -> pd.DataFrame:
    """Rows of `latest` at this length that pass the hard filters (no quality floor)."""
    score_column(task)
    df = _at_length(length)
    reasoning = _normalise_reasoning(reasoning)
    mask = _provider_mask(df, providers)
    if reasoning:
        mask &= df["reasoning_level"] == reasoning
    if max_response_s is not None:
        mask &= df["response_time_s"] <= max_response_s
    return df[mask]


@dataclass
class Recommendation:
    task: str
    length: str
    best_score: float
    quality_floor: float
    decision: dict
    alternatives: list[dict] = field(default_factory=list)
    rejected: list[dict] = field(default_factory=list)  # {"model", "reason"}

    def to_dict(self) -> dict:
        return {
            "task": self.task, "length": self.length, "best_score": self.best_score,
            "quality_floor": self.quality_floor, "decision": self.decision,
            "alternatives": self.alternatives, "rejected": self.rejected,
        }


def recommend(task: str, length: str, min_quality: float, max_response_s: float | None = None,
              providers: Iterable[str] | None = None, reasoning: str | None = None,
              n_alternatives: int = 3) -> Recommendation:
    """Lowest-energy model whose task score is >= min_quality x the best score at this length.

    The floor is relative to the best model *available at this length* among all
    latest models, before the provider / reasoning / latency filters, so
    restricting providers never lowers the quality bar.
    """
    if not 0 < min_quality <= 1:
        raise ValueError("min_quality must be in (0, 1].")
    col = score_column(task)
    reasoning = _normalise_reasoning(reasoning)
    pool = _at_length(length)

    best = pool[col].max()
    if pd.isna(best):
        raise NoCandidate("task", f"No model has a {task} score at {length} length.")
    best = float(best)
    floor = min_quality * best

    # Apply the filters in order; the first one a model fails is its rejection reason.
    providers = list(providers) if providers else None
    checks = [
        ("allowed_providers",
         _provider_mask(pool, providers),
         lambda r: f"provider {r['provider']} not in allowed_providers"),
        ("reasoning_level",
         (pool["reasoning_level"] == reasoning) if reasoning else pd.Series(True, index=pool.index),
         lambda r: f"reasoning level {r['reasoning_level']} is not {reasoning}"),
        ("max_response_s",
         (pool["response_time_s"] <= max_response_s) if max_response_s is not None
         else pd.Series(True, index=pool.index),
         lambda r: (f"response time {r['response_time_s']:.1f}s > {max_response_s}s"
                    if pd.notna(r["response_time_s"]) else "no response-time data")),
        ("task_score",
         pool[col].notna(),
         lambda r: f"no {task} score"),
        ("min_quality",
         pool[col] >= floor,
         lambda r: f"{task} score {r[col]:.1f} < floor {floor:.1f}"),
    ]

    remaining = pool
    rejected: list[dict] = []
    for name, mask, reason in checks:
        mask = mask.reindex(remaining.index).fillna(False).astype(bool)
        dropped = remaining[~mask]
        for _, row in _sort_by_footprint(dropped).iterrows():
            rejected.append({"model": row["model"], "constraint": name, "reason": reason(row)})
        remaining = remaining[mask]
        if remaining.empty:
            raise NoCandidate(name, f"No model left at {length} length after the {name} constraint "
                                    f"(task={task}, floor={floor:.1f} = {min_quality:.0%} of best {best:.1f}).")

    ranked = _sort_by_footprint(remaining)
    choice = ranked.iloc[0]
    return Recommendation(
        task=task, length=length, best_score=best, quality_floor=round(floor, 2),
        decision=_option(choice, col, floor),
        alternatives=[_option(r, col, floor) for _, r in ranked.iloc[1:1 + n_alternatives].iterrows()],
        rejected=rejected,
    )


def footprint(model: str, length: str, requests_per_day: float, days: int = 365) -> dict:
    """Yearly (or `days`) footprint at this volume, with a (mean +/- std) x N range and equivalents."""
    if requests_per_day < 0:
        raise ValueError("requests_per_day must be >= 0.")
    row = model_row(model, length)
    n = requests_per_day * days
    out: dict = {"model": model, "length": length, "requests": n}
    for name, mean_col, std_col, unit_div in (
        ("energy_kwh", "energy_wh", "energy_wh_std", 1000),   # Wh -> kWh
        ("carbon_kg", "carbon_g", "carbon_g_std", 1000),      # g -> kg
        ("water_l", "water_ml", "water_ml_std", 1000),        # mL -> L
    ):
        mean = float(row[mean_col]) * n / unit_div
        std = float(row[std_col]) * n / unit_div if pd.notna(row[std_col]) else 0.0
        out[name] = mean
        out[f"{name}_low"] = max(mean - std, 0.0)
        out[f"{name}_high"] = mean + std
    out["range_pct"] = _range_pct(out)
    out["equivalents"] = to_equivalents(out)
    return out


def _range_pct(fp: dict) -> float:
    """Largest relative half-width (std / mean) across energy, carbon and water, in %."""
    pcts = [(fp[f"{k}_high"] - fp[k]) / fp[k] * 100 for k in ("energy_kwh", "carbon_kg", "water_l") if fp[k] > 0]
    return round(max(pcts), 1) if pcts else 0.0


def to_equivalents(fp: dict) -> dict:
    """Everyday equivalents for a footprint dict with energy_kwh / carbon_kg / water_l."""
    factors = equivalents()
    amounts = {
        "energy_mwh": fp["energy_kwh"] / 1000,
        "carbon_t": fp["carbon_kg"] / 1000,
        "water_kl": fp["water_l"] / 1000,
    }
    out = {}
    for key, (factor_key, quantity) in EQUIVALENT_KEYS.items():
        factor = factors.get(factor_key, {}).get("value")
        if factor:
            out[key] = amounts[quantity] / factor
    return out


def savings_pct(fp: dict, base: dict) -> dict:
    def pct(k):
        return round((base[k] - fp[k]) / base[k] * 100, 1) if base[k] else 0.0
    return {"energy": pct("energy_kwh"), "carbon": pct("carbon_kg"), "water": pct("water_l")}


def compare_to_baseline(model: str, length: str, requests_per_day: float, days: int = 365,
                        baseline_model: str | None = None) -> dict:
    """Footprint of `model` vs the baseline at the same length and volume."""
    baseline_model = baseline_model or config.BASELINE_MODEL
    fp = footprint(model, length, requests_per_day, days)
    base = footprint(baseline_model, length, requests_per_day, days)
    return {"baseline_model": baseline_model, "footprint": fp, "baseline": base,
            "savings_pct": savings_pct(fp, base)}


def eco_ranking(task: str, length: str, top: int | None = None) -> pd.DataFrame:
    """score_<task> / energy_wh, highest first: the simple form of the paper's eco-efficiency."""
    col = score_column(task)
    df = _at_length(length)
    df = df[df[col].notna() & (df["energy_wh"] > 0)]
    out = df[["model", "provider", "reasoning_level", col, "energy_wh", "carbon_g", "water_ml"]].rename(
        columns={col: "score"})
    out = out.assign(eco_score=out["score"] / out["energy_wh"])
    out = out.sort_values(["eco_score", "model"], ascending=[False, True], kind="mergesort").reset_index(drop=True)
    return out.head(top) if top else out


def trend(model: str, length: str, metric: str = "energy_wh") -> pd.DataFrame:
    """Time series of one metric for (model, length) across every snapshot."""
    _check_length(length)
    if metric not in TREND_METRICS:
        raise ValueError(f"Unknown metric {metric!r}. Use one of: {', '.join(TREND_METRICS)}")
    df = snapshots()
    rows = df[(df["model"] == model) & (df["length"] == length)]
    if rows.empty:
        raise UnknownModel(f"No history for {model!r} at {length} length.")
    return rows[["snapshot_date", metric]].sort_values("snapshot_date").reset_index(drop=True)


def model_table(task: str | None = None, length: str | None = None) -> pd.DataFrame:
    """Latest rows for dropdowns / comparison tables, optionally narrowed to one task and length."""
    df = latest()
    if length:
        df = _at_length(length)
    cols = ["model", "api_id", "provider", "host", "length", "reasoning_level", "context_window",
            "energy_wh", "energy_wh_std", "carbon_g", "water_ml", "response_time_s"]
    if task:
        col = score_column(task)
        out = df[cols + [col]].rename(columns={col: "score"})
    else:
        out = df[cols + list(TASKS.values())]
    return out.sort_values(["length", "energy_wh", "model"]).reset_index(drop=True)
