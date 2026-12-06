"""Spec -> report: decisions, yearly footprint vs baseline, budget gate, routing.yaml, Markdown.

The report is a plain JSON-ready dict following the contract in PLAN.md section 3.B.
The API returns it as is; the CLI writes it to disk and turns `status` into an exit code.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import yaml

from . import engine
from .spec import Spec, load_spec, parse_spec

STATUS_OK = "ok"                    # every use case has a model, total CO2 within budget
STATUS_OVER_BUDGET = "over_budget"  # every use case has a model, total CO2 over budget
STATUS_INFEASIBLE = "infeasible"    # at least one use case has no model meeting its constraints

_FOOTPRINT_KEYS = ("energy_kwh", "carbon_kg", "water_l")


def _year(fp: dict) -> dict:
    """The footprint fields the report keeps (contract keys + the low/high range)."""
    out = {k: fp[k] for k in _FOOTPRINT_KEYS}
    for k in _FOOTPRINT_KEYS:
        out[f"{k}_low"] = fp[f"{k}_low"]
        out[f"{k}_high"] = fp[f"{k}_high"]
    out["range_pct"] = fp["range_pct"]
    return out


def _sum_years(years: list[dict]) -> dict:
    out = {k: sum(y[k] for y in years) for k in years[0] if k != "range_pct"} if years else \
        {k: 0.0 for k in _FOOTPRINT_KEYS}
    pcts = [(out[f"{k}_high"] - out[k]) / out[k] * 100 for k in _FOOTPRINT_KEYS if out.get(k)]
    out["range_pct"] = round(max(pcts), 1) if pcts else 0.0
    return out


def _per_1k(fp: dict) -> dict:
    """Wh and gCO2e per 1,000 requests: the brief's metric."""
    n = fp["requests"]
    if not n:
        return {"energy_wh": 0.0, "carbon_g": 0.0, "water_ml": 0.0}
    return {"energy_wh": fp["energy_kwh"] * 1000 / n * 1000,
            "carbon_g": fp["carbon_kg"] * 1000 / n * 1000,
            "water_ml": fp["water_l"] * 1000 / n * 1000}


def _round(value):
    """Round floats for display: 1 decimal above 1000, 3 significant-ish decimals below."""
    if isinstance(value, dict):
        return {k: _round(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_round(v) for v in value]
    if isinstance(value, float):
        return round(value, 1) if abs(value) >= 1000 else round(value, 4)
    return value


def _evaluate_use_case(uc, baseline_model: str, days: int) -> dict:
    out: dict = {
        "id": uc.id,
        "description": uc.description,
        "task": uc.dev.task,
        "answer_length": uc.design.answer_length,
        "requests_per_day": uc.business.requests_per_day,
        "min_quality": uc.business.min_quality,
    }
    try:
        rec = engine.recommend(
            task=uc.dev.task, length=uc.design.answer_length, min_quality=uc.business.min_quality,
            max_response_s=uc.design.max_response_s, providers=uc.dev.allowed_providers,
            reasoning=uc.dev.reasoning_level,
        )
    except engine.NoCandidate as e:
        out["error"] = {"constraint": e.constraint, "message": str(e)}
        return out

    fp = engine.footprint(rec.decision["model"], uc.design.answer_length, uc.business.requests_per_day, days)
    try:
        base = engine.footprint(baseline_model, uc.design.answer_length, uc.business.requests_per_day, days)
    except engine.UnknownModel as e:
        out["error"] = {"constraint": "baseline_model", "message": str(e)}
        return out

    out.update({
        "decision": rec.decision,
        "alternatives": rec.alternatives,
        "rejected_count": len(rec.rejected),
        "best_score": rec.best_score,
        "footprint_year": _year(fp),
        "baseline_year": _year(base),
        "savings_pct": engine.savings_pct(fp, base),
        "per_1k_requests": _per_1k(fp),
        "baseline_per_1k_requests": _per_1k(base),
    })
    return out


def evaluate_spec(spec: Spec | dict | str | Path, days: int = 365) -> dict:
    """Evaluate every use case of a spec. Raises SpecError for an invalid spec and
    engine.DataNotReady when the cleaned files are missing; an infeasible use case
    is reported in the result (`status = "infeasible"`), not raised."""
    if isinstance(spec, dict):
        spec = parse_spec(spec)
    elif not isinstance(spec, Spec):
        spec = load_spec(spec)

    use_cases = [_evaluate_use_case(uc, spec.baseline_model, days) for uc in spec.use_cases]
    ok = [u for u in use_cases if "error" not in u]

    fp_total = _sum_years([u["footprint_year"] for u in ok])
    base_total = _sum_years([u["baseline_year"] for u in ok])
    requests = sum(u["requests_per_day"] for u in ok) * days
    saved = {k: base_total[k] - fp_total[k] for k in _FOOTPRINT_KEYS}
    totals = {
        "footprint_year": fp_total,
        "baseline_year": base_total,
        "savings_pct": engine.savings_pct(fp_total, base_total) if ok else {"energy": 0.0, "carbon": 0.0, "water": 0.0},
        "saved_year": saved,
        "per_1k_requests": _per_1k({**fp_total, "requests": requests}),
        "baseline_per_1k_requests": _per_1k({**base_total, "requests": requests}),
        # What the savings equal in everyday terms (the pitch), and what the remaining footprint equals.
        "equivalents": engine.to_equivalents(saved),
        "footprint_equivalents": engine.to_equivalents(fp_total),
    }

    max_co2 = spec.budget.max_co2_kg_per_year if spec.budget else None
    actual = fp_total["carbon_kg"]
    within = max_co2 is None or actual <= max_co2
    budget = {"max_co2_kg_per_year": max_co2, "actual_co2_kg_per_year": actual,
              "passed": within and len(ok) == len(use_cases)}

    if len(ok) < len(use_cases):
        status = STATUS_INFEASIBLE
    elif not within:
        status = STATUS_OVER_BUDGET
    else:
        status = STATUS_OK

    report = _round({
        "project": spec.project,
        "snapshot_date": engine.snapshot_date(),
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "baseline_model": spec.baseline_model,
        "days": days,
        "status": status,
        "use_cases": use_cases,
        "totals": totals,
        "budget": budget,
    })
    report["routing_yaml"] = to_routing_yaml(report)
    return report


# --- Outputs ------------------------------------------------------------------

def to_routing_yaml(report: dict) -> str:
    """Config the developer drops into the app: one block per feasible use case."""
    routes = {}
    for uc in report["use_cases"]:
        d = uc.get("decision")
        if not d:
            continue
        routes[uc["id"]] = {
            "model": d["model"],
            "api_id": d["api_id"],
            "provider": d["provider"],
            "host": d["host"],
            "reasoning_level": d["reasoning_level"],
            "answer_length": uc["answer_length"],
            "max_output_tokens": engine.OUTPUT_TOKENS[uc["answer_length"]],
            "fallbacks": [a["api_id"] or a["model"] for a in uc.get("alternatives", [])],
        }
    header = (f"# Generated by GreenSpec for {report['project']} "
              f"(dataset snapshot {report['snapshot_date']}). Regenerate instead of editing.\n")
    return header + yaml.safe_dump(routes, sort_keys=False, allow_unicode=True)


def _fmt(x, unit="") -> str:
    if x is None:
        return "-"
    if isinstance(x, float):
        s = f"{x:,.0f}" if abs(x) >= 100 else f"{x:,.2f}"
    else:
        s = f"{x:,}"
    return f"{s} {unit}".strip()


def to_markdown(report: dict) -> str:
    """Human-readable report (CI artifact, PR comment)."""
    b, t = report["budget"], report["totals"]
    icon = {"ok": "PASS", "over_budget": "FAIL: over budget", "infeasible": "FAIL: no model for some use cases"}
    lines = [
        f"# GreenSpec report: {report['project']}",
        "",
        f"**Status: {icon[report['status']]}** · dataset snapshot {report['snapshot_date']} · "
        f"baseline {report['baseline_model']} · {report['days']} days",
        "",
        f"Carbon budget: {_fmt(b['actual_co2_kg_per_year'], 'kg CO2e/year')} used of "
        f"{_fmt(b['max_co2_kg_per_year'], 'kg') if b['max_co2_kg_per_year'] else 'no budget set'}.",
        "",
        "## Decisions",
        "",
        "| Use case | Model | Provider | Score / floor | Wh per query (± std) | Response time | Energy saved |",
        "|---|---|---|---|---|---|---|",
    ]
    for uc in report["use_cases"]:
        if "error" in uc:
            lines.append(f"| `{uc['id']}` | **no model** | | | | | blocked by `{uc['error']['constraint']}` |")
            continue
        d = uc["decision"]
        lines.append(
            f"| `{uc['id']}` | {d['model']} | {d['provider']} | {_fmt(d['score'])} / {_fmt(d['quality_floor'])} | "
            f"{_fmt(d['energy_wh'])} ± {_fmt(d['energy_wh_std'])} | {_fmt(d['response_time_s'], 's')} | "
            f"{uc['savings_pct']['energy']} % |")

    errors = [uc for uc in report["use_cases"] if "error" in uc]
    if errors:
        lines += ["", "## Use cases without a model", ""]
        lines += [f"- `{uc['id']}`: {uc['error']['message']}" for uc in errors]

    fp, base, sv = t["footprint_year"], t["baseline_year"], t["savings_pct"]
    lines += [
        "",
        "## Yearly totals vs baseline",
        "",
        "| | GreenSpec | Baseline | Saved |",
        "|---|---|---|---|",
        f"| Energy | {_fmt(fp['energy_kwh'], 'kWh')} | {_fmt(base['energy_kwh'], 'kWh')} | {sv['energy']} % |",
        f"| Carbon | {_fmt(fp['carbon_kg'], 'kg CO2e')} | {_fmt(base['carbon_kg'], 'kg CO2e')} | {sv['carbon']} % |",
        f"| Water | {_fmt(fp['water_l'], 'L')} | {_fmt(base['water_l'], 'L')} | {sv['water']} % |",
        f"| Per 1,000 requests | {_fmt(t['per_1k_requests']['energy_wh'], 'Wh')}, "
        f"{_fmt(t['per_1k_requests']['carbon_g'], 'g CO2e')} | "
        f"{_fmt(t['baseline_per_1k_requests']['energy_wh'], 'Wh')}, "
        f"{_fmt(t['baseline_per_1k_requests']['carbon_g'], 'g CO2e')} | |",
        "",
        f"Range on the GreenSpec footprint: ± {t['footprint_year']['range_pct']} % (mean ± std of the measurements).",
    ]
    eq = t["equivalents"]
    if eq:
        lines += ["", "**The savings equal, per year:** " + ", ".join(
            f"{_fmt(eq[k])} {label}" for k, label in (
                ("households", "households' electricity"), ("cars", "gasoline cars"),
                ("flights", "transatlantic flights"), ("pools", "Olympic pools of water"),
            ) if k in eq)]
    lines += ["", "## routing.yaml", "", "```yaml", report["routing_yaml"].rstrip(), "```", ""]
    return "\n".join(lines)


def write_outputs(report: dict, out_dir: str | Path) -> dict[str, Path]:
    """Write report.json, report.md and routing.yaml; return their paths."""
    import json

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    paths = {"json": out / "report.json", "markdown": out / "report.md", "routing": out / "routing.yaml"}
    paths["json"].write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    paths["markdown"].write_text(to_markdown(report), encoding="utf-8")
    paths["routing"].write_text(report["routing_yaml"], encoding="utf-8")
    return paths
