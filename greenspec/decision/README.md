# `decision/`: the GreenSpec decision layer

Every number GreenSpec shows comes from this folder: plain pandas over the cleaned
dataset, never from the LLM. The agent, the API and the CLI only call these functions.
It works without Ollama.

| File | What it does |
|---|---|
| `engine.py` | Picks models and computes footprints from the cleaned Parquet files |
| `spec.py` | Validates the spec (`examples/spec.yaml`) that business, design and dev fill in. Guide: [SPEC.md](SPEC.md) |
| `evaluate.py` | Spec → report (JSON), `routing.yaml` and a Markdown report |
| `cli.py` | `python -m greenspec check`: the CI quality gate (exit 0 / 1 / 2) |

Imports assume `greenspec/` is on `sys.path` (pytest does this through `pyproject.toml`):

```python
from decision import engine
from decision.spec import load_spec
```

---

## 1. Input data

The engine reads the files written by `greenspec/data/prepare.py` (Data workstream):

| File | Used for |
|---|---|
| `greenspec/data/clean/latest.parquet` | every decision (rows of the newest snapshot, 2026-11-18) |
| `greenspec/data/clean/snapshots.parquet` | `trend()` only |
| `greenspec/data/clean/models.parquet` | API dropdowns |
| `greenspec/data/clean/equivalents.json` | everyday equivalents (households, cars, pools…) |

The folder comes from `config.CLEAN_DIR` (env `GREENSPEC_CLEAN_DIR` overrides it).
Tests call `engine.set_data_dir(path)` to point at a synthetic dataset.

Files are loaded once and cached. If a file is missing, or `latest.parquet` lacks a
contract column (PLAN.md §3.A), the engine raises `DataNotReady` with the fix.
`engine.is_ready()` returns `False` instead of raising (used by `GET /ready`).

Columns the engine relies on in `latest.parquet`:
`snapshot_date, model, api_id, provider, host, hardware, length, output_tokens,
context_window, reasoning_level, response_time_s, energy_wh, energy_wh_std, carbon_g,
carbon_g_std, water_ml, water_ml_std`, and the seven `score_*` columns.

---

## 2. Vocabulary

| Name | Values |
|---|---|
| task → score column | `general`→`score_general`, `reasoning`, `coding`, `agentic`, `instruction`, `long_context`, `factual` (`engine.TASKS`) |
| length | `Short` (300 output tokens), `Medium` (1000), `Long` (1500). `Extra Long` is not in the latest snapshot. |
| reasoning level | `any` (no filter), `default`, `minimal`, `low`, `medium`, `high` |
| baseline | `config.BASELINE_MODEL` = `GPT-5 (high)` |

Scores belong to the model and are the same at every length. Energy, carbon, water
and response time change with length. Not every model has every length (latest
snapshot: 57 models at Short, 55 at Medium, 52 at Long).

---

## 3. How a model is chosen: `recommend()`

```python
rec = engine.recommend(task="general", length="Short", min_quality=0.70,
                       max_response_s=15, providers=None, reasoning="any")
rec.decision       # the chosen model (dict)
rec.alternatives   # next 3 passing models, lowest energy first
rec.rejected       # [{"model", "constraint", "reason"}] for every other model
rec.quality_floor  # the score a model needed
```

1. **Pool:** all latest rows at this `length`.
2. **Quality floor:** `min_quality × best score_<task> in the pool`. The best score is
   taken **before** the provider / reasoning / latency filters, so limiting providers
   never lowers the bar.
3. **Filters, in this order.** The first one a model fails is its rejection reason:
   `allowed_providers` (case-insensitive) → `reasoning_level` → `max_response_s`
   (on `response_time_s`, the full answer, not the first token) → `task_score`
   (a model with no score for the task is never chosen) → `min_quality`.
4. **Choice:** the lowest `energy_wh`; ties → lowest `carbon_g`, then model name.
5. **Nothing left:** raises `NoCandidate`; `.constraint` names the filter that removed
   the last models (`"allowed_providers"`, `"reasoning_level"`, `"max_response_s"`,
   `"task_score"`, `"min_quality"`, or `"task"` if no model has a score for the task).

`decision` and each `alternatives` item have the shape of the report contract (PLAN.md §3.B):
`model, api_id, provider, host, reasoning_level, score, quality_floor, energy_wh,
energy_wh_std, carbon_g, water_ml, response_time_s`. NaN becomes `None`, so it serialises to JSON.

`candidates(task, length, max_response_s, providers, reasoning)` returns the rows that
pass the hard filters only (no quality floor), as a DataFrame.

---

## 4. Footprint and savings

```python
fp  = engine.footprint("Gemini 2.5 Pro (AI Studio)", "Medium", requests_per_day=10_000, days=365)
cmp = engine.compare_to_baseline("Gemini 2.5 Pro (AI Studio)", "Medium", 10_000)
cmp["savings_pct"]   # {"energy": 91.7, "carbon": ..., "water": ...}
```

With `N = requests_per_day × days`:

| Output | Formula |
|---|---|
| `energy_kwh` | `energy_wh × N / 1000` |
| `carbon_kg` | `carbon_g × N / 1000` |
| `water_l` | `water_ml × N / 1000` |
| `*_low` / `*_high` | `(mean ∓ std) × N / 1000`, low clipped at 0 |
| `range_pct` | largest `std / mean` of the three, in % |
| `equivalents` | quantity ÷ factor from `equivalents.json` (see below) |

| Equivalent | = |
|---|---|
| `households`, `universities` | energy in MWh ÷ `household_mwh`, `university_mwh` |
| `cars`, `flights` | carbon in tonnes ÷ `car_tons`, `flight_tons` |
| `pools`, `people_water` | water in kL ÷ `pool_kl`, `person_water_kl` |

`savings_pct = (baseline − model) / baseline × 100`, at the same length and volume.
The baseline defaults to `config.BASELINE_MODEL`; pass `baseline_model=` to change it.

An unknown model raises `UnknownModel`, with close names suggested
(`"GPT-5 high"` → *Did you mean: GPT-5 (high)?*), or says which length is missing.

---

## 5. Other functions

| Function | Returns |
|---|---|
| `eco_ranking(task, length, top=None)` | DataFrame sorted by `eco_score = score / energy_wh`, highest first (the simple form of the paper's eco-efficiency). Models without a score are left out. |
| `trend(model, length, metric="energy_wh")` | `snapshot_date, <metric>` over every snapshot, for charts. Metrics: `engine.TREND_METRICS`. |
| `model_table(task=None, length=None)` | latest rows for dropdowns and comparison tables; with `task`, one `score` column. |
| `model_row(model, length)` | the raw latest row. |
| `snapshot_date()` | `"2026-11-18"`, to print next to every number. |
| `to_equivalents(fp)`, `savings_pct(fp, base)` | the helpers used above, reused by `evaluate.py` for totals. |

Bad input (unknown task, length, reasoning level, `min_quality` outside (0, 1]) raises `ValueError`.

---

## 6. The spec: `spec.py`

Full guide for the people who write specs (every field, realistic values, error messages): [SPEC.md](SPEC.md).

```yaml
project: Acme support app
baseline_model: GPT-5 (high)        # optional, default config.BASELINE_MODEL
budget:                             # optional; without it the CI budget gate passes
  max_co2_kg_per_year: 5000
use_cases:
  - id: faq_bot                     # snake_case, unique; key in routing.yaml
    description: ...                # optional
    business: {requests_per_day: 50000, min_quality: 0.70}
    design:   {answer_length: Short, max_response_s: 15}   # max_response_s optional
    dev:      {task: general, allowed_providers: [OpenAI, Google], reasoning_level: any}
```

| Function | Does |
|---|---|
| `load_spec(path_or_yaml_text)` | reads YAML and validates it → `Spec` |
| `parse_spec(dict)` | validates a dict (API body) → `Spec` |
| `dump_spec(spec)` | `Spec` → YAML text (export) |

Rules: unknown keys are refused (a typo fails instead of being ignored);
`min_quality` is a share in (0, 1] (writing `85` gets the hint *write 0.85*);
`requests_per_day > 0`; `max_response_s > 0`; empty `allowed_providers` means any provider.

Errors raise `SpecError`: `.errors` is a list of readable messages such as
`use_cases[0].business.min_quality: ...`, and `.missing` lists absent required fields,
which the agent turns into clarification questions.

The spec does not read the dataset. Whether a use case has a candidate model is decided
by `recommend()`.

---

## 7. The report: `evaluate.py`

```python
from decision.evaluate import evaluate_spec, to_markdown, to_routing_yaml, write_outputs

report = evaluate_spec("examples/spec.yaml")   # a Spec, a dict (API body), a path or YAML text
report["status"]                               # "ok" | "over_budget" | "infeasible"
write_outputs(report, "reports/")              # report.json, report.md, routing.yaml
```

`evaluate_spec` raises `SpecError` for an invalid spec and `DataNotReady` when the files are
missing. A use case with no model does **not** raise: it gets an `error` entry and the report
status becomes `infeasible`, so the frontend can show which one failed and why.

The report follows the contract in PLAN.md §3.B, with a few extra keys:

| Key | Content |
|---|---|
| `project`, `snapshot_date`, `baseline_model`, `days`, `generated_at` | context; print `snapshot_date` next to every number |
| `status` | `ok`: every use case has a model and the total CO₂ is within budget. `over_budget`: same but over. `infeasible`: at least one use case has no model. |
| `use_cases[]` | `id, description, task, answer_length, requests_per_day, min_quality`, then either `error: {constraint, message}` or the fields below |
| `use_cases[].decision`, `.alternatives` | from `recommend()` (section 3); `rejected_count`, `best_score` |
| `use_cases[].footprint_year`, `.baseline_year` | `energy_kwh, carbon_kg, water_l`, each with `_low` / `_high`, and `range_pct` |
| `use_cases[].savings_pct` | `{energy, carbon, water}` in % vs the baseline at the same length and volume |
| `use_cases[].per_1k_requests`, `.baseline_per_1k_requests` | the brief's metric: `energy_wh`, `carbon_g`, `water_ml` per 1,000 requests |
| `totals.footprint_year`, `.baseline_year`, `.savings_pct`, `.per_1k_requests` | the same, summed over the use cases that have a model |
| `totals.saved_year` | baseline − GreenSpec, in kWh, kg CO₂e and L |
| `totals.equivalents` | what the **savings** equal per year: `households, universities, cars, flights, pools, people_water` |
| `totals.footprint_equivalents` | what the remaining footprint equals |
| `budget` | `max_co2_kg_per_year` (or `null`), `actual_co2_kg_per_year`, `passed` (false if over budget **or** infeasible) |
| `routing_yaml` | the text of `routing.yaml` |

Floats are rounded for display: 1 decimal at 1,000 and above, 4 decimals below.

**`routing.yaml`**, one block per use case that has a model:

```yaml
# Generated by GreenSpec for Acme support app (dataset snapshot 2026-11-18). Regenerate instead of editing.
faq_bot:
  model: ...
  api_id: ...            # what the app sends to the provider
  provider: ...
  host: ...
  reasoning_level: ...
  answer_length: Short
  max_output_tokens: 300 # Short 300, Medium 1000, Long 1500: cap the answer, it is an energy lever
  fallbacks: [...]       # api_ids of the alternatives, lowest energy first
```

**`report.md`**: status, budget, a decisions table, use cases without a model and why,
yearly totals vs baseline, the per-1,000-requests metric, the ± range, the equivalents of
the savings, and the routing config. Meant as a CI artifact or a PR comment.

---

## 8. The CLI: `cli.py`

```powershell
uv run python -m greenspec check examples/spec.yaml --out reports/
```

| Option | Meaning |
|---|---|
| `spec` | path to the spec YAML |
| `--out DIR` | write `report.json`, `report.md`, `routing.yaml` there |
| `--days N` | period for the totals (default 365) |
| `--data-dir DIR` | cleaned files folder (default `greenspec/data/clean`) |
| `--json` | print the full report as JSON instead of the summary |

| Exit code | When | Jenkins |
|---|---|---|
| `0` | every use case has a model and the total CO₂ is within budget (or no budget) | pass |
| `1` | over the carbon budget | fail the build |
| `2` | invalid spec, spec file not found, a use case with no model, or data files missing | fail the build |

Run it from the repo root. `greenspec/__main__.py` puts `greenspec/` on `sys.path`, so
no install step is needed (the folder is a namespace package, no `__init__.py`).

---

## 9. Tests

```powershell
uv run pytest -q
```

- `tests/test_engine.py`: each expected answer is recomputed with plain pandas on a
  synthetic dataset (`tests/conftest.py`) that follows the column contract. Two checks on
  the real files (`GPT-5 (high)` at Medium ≈ 21.72 Wh; the recommendation beats the
  baseline) skip until `prepare.py` has run.
- `tests/test_spec.py`: the example spec loads; invalid and incomplete specs are rejected.
- `tests/test_evaluate.py`: the report follows the contract, totals add up, budget pass / fail,
  infeasible use cases, `routing.yaml`, and every CLI exit code (including `python -m greenspec`
  run from the repo root).
