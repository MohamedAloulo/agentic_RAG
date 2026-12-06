"""Data tools for the agent: thin wrappers over decision.engine that return short text.

The LLM never computes a number. It calls these tools and repeats what they return.
Every output states the dataset snapshot date, the answer length and the ± range.
Errors are returned as text starting with "DATA_ERROR:" so the agent can explain
them or ask the user for a missing constraint, instead of crashing the graph.
"""

from __future__ import annotations

from typing import Optional, Union

from langchain_core.tools import tool

import config
from core.execution_logger import log_tool_end, log_tool_start
from decision import engine

TASK_HELP = ("general (chat, FAQ, support), reasoning (analysis, math, science), coding, "
             "agentic (tool use, multi-step), instruction (strict formats), "
             "long_context (long documents, contracts), factual (low hallucination)")


def _n(x, digits=2) -> str:
    if x is None:
        return "n/a"
    x = float(x)
    if abs(x) >= 100:
        return f"{x:,.0f}"
    if abs(x) >= 1:
        return f"{x:,.{digits}f}"
    return f"{x:.{digits + 1}f}"


def _providers(value: Union[list, str, None]) -> Optional[list[str]]:
    """Small LLMs sometimes send 'OpenAI, Google' instead of a list."""
    if not value:
        return None
    if isinstance(value, str):
        value = value.split(",")
    cleaned = [p.strip() for p in value if p and str(p).strip()]
    return cleaned or None


def _header(length: str) -> str:
    return f"[GreenSpec data · snapshot {engine.snapshot_date()} · answer length {length}]"


def _fp_lines(fp: dict, label: str) -> list[str]:
    return [
        f"{label}: {_n(fp['energy_kwh'])} kWh (range {_n(fp['energy_kwh_low'])}-{_n(fp['energy_kwh_high'])}), "
        f"{_n(fp['carbon_kg'])} kg CO2e (range {_n(fp['carbon_kg_low'])}-{_n(fp['carbon_kg_high'])}), "
        f"{_n(fp['water_l'])} L water (range {_n(fp['water_l_low'])}-{_n(fp['water_l_high'])}); ±{fp['range_pct']}%",
    ]


def _equivalents_line(eq: dict, prefix: str) -> str:
    parts = []
    for key, label in (("households", "households' yearly electricity"), ("cars", "gasoline cars per year"),
                       ("flights", "transatlantic flights"), ("pools", "Olympic pools of water")):
        if key in eq:
            parts.append(f"{_n(eq[key])} {label}")
    return f"{prefix}: " + ", ".join(parts) if parts else ""


def _guard(name: str, args: dict, fn):
    log_tool_start(name, args)
    try:
        out = fn()
    except engine.NoCandidate as e:
        out = (f"DATA_ERROR: no model meets all constraints. Blocking constraint: {e.constraint}. {e} "
               f"Ask the user to relax {e.constraint}.")
    except (engine.UnknownModel, ValueError) as e:
        out = f"DATA_ERROR: {e}"
    except engine.DataNotReady as e:
        out = f"DATA_ERROR: the dataset is not loaded ({e})."
    except Exception as e:  # never crash the graph
        out = f"DATA_ERROR: {type(e).__name__}: {e}"
    log_tool_end(name, out)
    return out


# --- Tools ----------------------------------------------------------------------

@tool
def recommend_model(task: str, answer_length: str, requests_per_day: int, min_quality: float,
                    max_response_s: Optional[float] = None, allowed_providers: Optional[Union[list[str], str]] = None,
                    reasoning_level: str = "any") -> str:
    """Pick the lowest-energy LLM that still meets a quality floor, and compare it to the baseline.

    Use this for "which model should I use for ..." questions. Returns the choice, 3 alternatives,
    and the yearly footprint vs the baseline (GPT-5 (high)) at the given volume.

    Args:
        task: one of general, reasoning, coding, agentic, instruction, long_context, factual.
            Map the use case: FAQ/chat/support -> general; code -> coding; long documents/contracts -> long_context.
        answer_length: Short (~300 tokens), Medium (~1000) or Long (~1500).
        requests_per_day: expected volume, e.g. 50000.
        min_quality: share of the best model's score for this task, between 0 and 1. Required:
            never guess it; ask the user. Convert "85%" to 0.85.
        max_response_s: longest acceptable wait for the full answer, in seconds. Ask the user;
            pass null only if they said any wait is fine.
        allowed_providers: optional list of providers, e.g. ["OpenAI", "Google"]. Omit for any.
        reasoning_level: any (default), default, minimal, low, medium or high.
    """
    args = locals().copy()

    def run():
        rec = engine.recommend(task, answer_length, min_quality, max_response_s=max_response_s,
                               providers=_providers(allowed_providers), reasoning=reasoning_level)
        cmp = engine.compare_to_baseline(rec.decision["model"], answer_length, requests_per_day)
        d, sv = rec.decision, cmp["savings_pct"]
        lines = [
            _header(answer_length),
            f"Task {task}: quality floor {_n(rec.quality_floor)} = {min_quality:.0%} of the best score {_n(rec.best_score)}.",
            f"RECOMMENDED: {d['model']} ({d['provider']}, host {d['host']}, api_id {d['api_id']}, "
            f"reasoning {d['reasoning_level']}): score {_n(d['score'])}, {_n(d['energy_wh'], 3)} ± "
            f"{_n(d['energy_wh_std'], 3)} Wh/query, {_n(d['carbon_g'], 3)} gCO2e/query, {_n(d['water_ml'], 3)} mL/query, "
            f"full answer in {_n(d['response_time_s'], 1)} s.",
            "Alternatives (next lowest energy that pass): " + ("; ".join(
                f"{a['model']} (score {_n(a['score'])}, {_n(a['energy_wh'], 3)} Wh)" for a in rec.alternatives) or "none"),
            f"Rejected {len(rec.rejected)} models (most common reasons: "
            + ", ".join(sorted({r['constraint'] for r in rec.rejected})) + ").",
            f"At {requests_per_day:,} requests/day for one year:",
            *_fp_lines(cmp["footprint"], f"  {d['model']}"),
            *_fp_lines(cmp["baseline"], f"  Baseline {cmp['baseline_model']}"),
            f"  Savings vs baseline: {sv['energy']}% energy, {sv['carbon']}% carbon, {sv['water']}% water.",
        ]
        saved = {k: cmp["baseline"][k] - cmp["footprint"][k] for k in ("energy_kwh", "carbon_kg", "water_l")}
        eq = _equivalents_line(engine.to_equivalents(saved), "  The savings equal")
        if eq:
            lines.append(eq)
        return "\n".join(lines)

    return _guard("recommend_model", args, run)


@tool
def compare_models(models: Union[list[str], str], answer_length: str, requests_per_day: Optional[int] = None) -> str:
    """Compare named models side by side: quality scores, energy, carbon, water and wait time per query.

    Use this when the user names two or more models, e.g. "compare GPT-5 (high) and GPT-5 (minimal)".
    Use the exact model names from the dataset (e.g. "GPT-5 (high)", "Claude 4.5 Sonnet").

    Args:
        models: list of model names.
        answer_length: Short, Medium or Long.
        requests_per_day: optional volume; adds the yearly footprint of each model.
    """
    args = locals().copy()

    def run():
        names = [m.strip() for m in (models.split(",") if isinstance(models, str) else models) if m and m.strip()]
        if len(names) < 2:
            raise ValueError("give at least two model names to compare.")
        rows = [engine.model_row(m, answer_length) for m in names]
        lines = [_header(answer_length),
                 "| Model | Provider | General | Reasoning | Coding | Wh/query (± std) | gCO2e/query | mL water/query | Full answer (s) |",
                 "|---|---|---|---|---|---|---|---|---|"]
        for r in rows:
            lines.append(
                f"| {r['model']} | {r['provider']} | {_n(r['score_general'])} | {_n(r['score_reasoning'])} | "
                f"{_n(r['score_coding'])} | {_n(r['energy_wh'], 3)} ± {_n(r['energy_wh_std'], 3)} | "
                f"{_n(r['carbon_g'], 3)} | {_n(r['water_ml'], 3)} | {_n(r['response_time_s'], 1)} |")
        base = rows[0]
        for r in rows[1:]:
            ratio = base["energy_wh"] / r["energy_wh"] if r["energy_wh"] else float("nan")
            lines.append(f"{base['model']} uses {_n(ratio)}x the energy per query of {r['model']}.")
        if requests_per_day:
            lines.append(f"At {requests_per_day:,} requests/day for one year:")
            for m in names:
                lines += _fp_lines(engine.footprint(m, answer_length, requests_per_day), f"  {m}")
        return "\n".join(lines)

    return _guard("compare_models", args, run)


@tool
def footprint_at_scale(model: str, answer_length: str, requests_per_day: int, days: int = 365) -> str:
    """Footprint of one model at a given volume: kWh, kg CO2e and litres of water, with range,
    everyday equivalents, and savings vs the baseline (GPT-5 (high)).

    Args:
        model: exact model name from the dataset, e.g. "Gemini 2.5 Pro (AI Studio)".
        answer_length: Short, Medium or Long.
        requests_per_day: expected volume.
        days: period, default 365.
    """
    args = locals().copy()

    def run():
        cmp = engine.compare_to_baseline(model, answer_length, requests_per_day, days)
        fp, sv = cmp["footprint"], cmp["savings_pct"]
        lines = [_header(answer_length), f"{model} at {requests_per_day:,} requests/day for {days} days:",
                 *_fp_lines(fp, "  Footprint"),
                 _equivalents_line(fp["equivalents"], "  Equals"),
                 *_fp_lines(cmp["baseline"], f"  Baseline {cmp['baseline_model']}"),
                 f"  Difference vs baseline: {sv['energy']}% energy, {sv['carbon']}% carbon, {sv['water']}% water "
                 "(positive = saving)."]
        return "\n".join(line for line in lines if line)

    return _guard("footprint_at_scale", args, run)


@tool
def eco_ranking(task: str, answer_length: str, top: int = 10) -> str:
    """Rank models by eco-efficiency for a task: task score divided by Wh per query (higher is better).

    Args:
        task: general, reasoning, coding, agentic, instruction, long_context or factual.
        answer_length: Short, Medium or Long.
        top: how many models to list (default 10).
    """
    args = locals().copy()

    def run():
        df = engine.eco_ranking(task, answer_length, top=max(1, min(int(top), 30)))
        lines = [_header(answer_length), f"Eco-efficiency for task {task} (score / Wh per query):",
                 "| # | Model | Provider | Score | Wh/query | Score per Wh |", "|---|---|---|---|---|---|"]
        for i, r in df.iterrows():
            lines.append(f"| {i + 1} | {r['model']} | {r['provider']} | {_n(r['score'])} | "
                         f"{_n(r['energy_wh'], 3)} | {_n(r['eco_score'])} |")
        return "\n".join(lines)

    return _guard("eco_ranking", args, run)


DATA_TOOLS = [recommend_model, compare_models, footprint_at_scale, eco_ranking]
DATA_TOOL_NAMES = {t.name for t in DATA_TOOLS}
