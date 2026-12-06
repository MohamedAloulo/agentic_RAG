"""GreenSpec command line: the CI quality gate.

    uv run python -m greenspec check examples/spec.yaml --out reports/

Exit codes:
    0  every use case has a model and the total CO2 is within budget
    1  over the carbon budget
    2  cannot evaluate: invalid spec, a use case with no candidate model,
       or the cleaned data files are missing
"""

from __future__ import annotations

import argparse
import json
import sys

from . import engine
from .evaluate import STATUS_INFEASIBLE, STATUS_OK, STATUS_OVER_BUDGET, evaluate_spec, write_outputs
from .spec import SpecError

EXIT_OK, EXIT_OVER_BUDGET, EXIT_INVALID = 0, 1, 2
_EXIT_FOR_STATUS = {STATUS_OK: EXIT_OK, STATUS_OVER_BUDGET: EXIT_OVER_BUDGET, STATUS_INFEASIBLE: EXIT_INVALID}


def _summary(report: dict) -> str:
    b, t = report["budget"], report["totals"]
    lines = [f"GreenSpec: {report['project']}  (snapshot {report['snapshot_date']}, baseline {report['baseline_model']})"]
    for uc in report["use_cases"]:
        if "error" in uc:
            lines.append(f"  x {uc['id']:<20} no model: {uc['error']['message']}")
        else:
            d = uc["decision"]
            lines.append(f"  - {uc['id']:<20} {d['model']}  ({d['energy_wh']} Wh/query, "
                         f"{uc['savings_pct']['energy']}% less energy than baseline)")
    sv = t["savings_pct"]
    lines.append(f"  Total: {t['footprint_year']['carbon_kg']:,.0f} kg CO2e/year, "
                 f"saves {sv['energy']}% energy / {sv['carbon']}% carbon / {sv['water']}% water")
    if b["max_co2_kg_per_year"] is not None:
        lines.append(f"  Budget: {b['actual_co2_kg_per_year']:,.0f} / {b['max_co2_kg_per_year']:,.0f} kg CO2e/year")
    verdict = {STATUS_OK: "PASS", STATUS_OVER_BUDGET: "FAIL: over the carbon budget",
               STATUS_INFEASIBLE: "FAIL: some use cases have no model"}[report["status"]]
    lines.append(verdict)
    return "\n".join(lines)


def _check(args) -> int:
    if args.data_dir:
        engine.set_data_dir(args.data_dir)
    try:
        report = evaluate_spec(args.spec, days=args.days)
    except SpecError as e:
        print(f"{args.spec}: {e}", file=sys.stderr)
        return EXIT_INVALID
    except FileNotFoundError as e:
        print(f"error: {e}", file=sys.stderr)
        return EXIT_INVALID
    except engine.DataNotReady as e:
        print(f"error: {e}", file=sys.stderr)
        return EXIT_INVALID

    if args.out:
        paths = write_outputs(report, args.out)
        written = ", ".join(str(p) for p in paths.values())
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(_summary(report))
        if args.out:
            print(f"Wrote {written}")
    return _EXIT_FOR_STATUS[report["status"]]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="greenspec", description="Sustainability as code for LLM features.")
    sub = parser.add_subparsers(dest="command", required=True)

    check = sub.add_parser("check", help="evaluate a spec and enforce its carbon budget (exit 0 / 1 / 2)")
    check.add_argument("spec", help="path to the spec YAML file, e.g. examples/spec.yaml")
    check.add_argument("--out", help="folder for report.json, report.md and routing.yaml")
    check.add_argument("--days", type=int, default=365, help="period for the totals (default 365)")
    check.add_argument("--data-dir", help="folder with the cleaned Parquet files (default greenspec/data/clean)")
    check.add_argument("--json", action="store_true", help="print the full report as JSON instead of a summary")
    check.set_defaults(func=_check)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
