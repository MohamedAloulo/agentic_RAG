# The GreenSpec spec

A spec is one YAML file per product. It lists the product's LLM features ("use cases").
For each one, **business**, **design** and **dev** fill in only the part they own.
GreenSpec reads it, picks the lowest-footprint model that meets the quality floor,
and the CI fails if the yearly CO₂ goes over the budget.

Example: [`examples/spec.yaml`](../../examples/spec.yaml). Code: [`spec.py`](spec.py).

---

## 1. Full example

```yaml
project: Acme support app
baseline_model: GPT-5 (high)
budget:
  max_co2_kg_per_year: 5000

use_cases:
  - id: faq_bot
    description: Answers simple customer questions in the help widget.
    business:
      requests_per_day: 50000
      min_quality: 0.70
    design:
      answer_length: Short
      max_response_s: 15
    dev:
      task: general
      allowed_providers: [OpenAI, Google, Anthropic]
      reasoning_level: any
```

---

## 2. Fields

### Top level

| Field | Required | Type | Meaning |
|---|---|---|---|
| `project` | yes | text | Product name, shown in the report. |
| `baseline_model` | no | model name | What the team would use without GreenSpec. Savings are measured against it. Default `GPT-5 (high)`. |
| `budget.max_co2_kg_per_year` | no | number > 0 | Carbon budget for **all** use cases together, in kg CO₂e per year. Without a budget, the CI budget gate always passes. |
| `use_cases` | yes | list, at least 1 | One entry per LLM feature. |

### Per use case

| Field | Required | Type | Meaning |
|---|---|---|---|
| `id` | yes | `snake_case`, unique | Key in `routing.yaml` and in the report. Lowercase letters, digits and `_`, starting with a letter. |
| `description` | no | text | Free text for humans. |

### Business: how good and how much

| Field | Required | Values | Dataset column it checks |
|---|---|---|---|
| `requests_per_day` | yes | whole number > 0 | multiplies the per-query footprint into yearly totals |
| `min_quality` | yes | 0 < x ≤ 1 | `score_<task>` |

`min_quality` is a **share of the best model's score** for this task at this answer length.
`0.85` means "at least 85 % as good as the best model available". Write `0.85`, not `85`.
GreenSpec computes the floor as `min_quality × best score`, using every model, before the
provider or wait-time limits. So limiting providers never lowers the bar.

### Design: how long the answer and the wait

| Field | Required | Values | Dataset column it checks |
|---|---|---|---|
| `answer_length` | yes | `Short` · `Medium` · `Long` | `length` (≈ 300 / 1000 / 1500 output tokens) |
| `max_response_s` | no | number > 0, seconds | `response_time_s` = time to first answer token + tokens ÷ tokens per second |

Answer length is both a UX decision and one of the biggest energy levers: the same model
uses more energy for a longer answer. `max_response_s` is the wait for the **full**
answer, not the first token. Leave it out if any wait is fine.

### Dev: what kind of task and which vendors

| Field | Required | Values | Dataset column it checks |
|---|---|---|---|
| `task` | yes | see the table below | picks which `score_*` column to compare |
| `allowed_providers` | no | list of provider names | `provider`; matching ignores case; empty or missing = any |
| `reasoning_level` | no | `any` · `default` · `minimal` · `low` · `medium` · `high` | `reasoning_level`; default `any` = no filter |

| `task` | Score used | Benchmarks averaged |
|---|---|---|
| `general` | `score_general` | Artificial Analysis Intelligence Index |
| `reasoning` | `score_reasoning` | GPQA Diamond, Humanity's Last Exam, AIME 2025, CritPt |
| `coding` | `score_coding` | LiveCodeBench, SciCode, Terminal-Bench Hard |
| `agentic` | `score_agentic` | τ²-Bench Telecom, Terminal-Bench Hard |
| `instruction` | `score_instruction` | IFBench |
| `long_context` | `score_long_context` | AA-LCR |
| `factual` | `score_factual` | AA-Omniscience accuracy, non-hallucination rate |

Providers in the latest snapshot: `OpenAI`, `Meta`, `Anthropic`, `DeepSeek`, `xAI`, `Google`,
`Mistral AI`, `Moonshot`.

---

## 3. Choosing realistic values

These come from the 2026-11-18 snapshot (raw CSV, before cleaning).

- **Wait time.** Strong models need **12–30 s** to write a full Short answer, and
  `GPT-5 (high)` needs about 88 s. A `max_response_s` under ~10 s with a high
  `min_quality` usually leaves no candidate.
- **Quality floor.** `0.70`–`0.85` keeps most of the quality and still lets a much
  smaller model win. `0.95`+ often leaves only the flagship models.
- **Provider limits.** Every provider you remove shrinks the pool. Add only the
  ones you really cannot use.

What the demo spec gets (rough estimate on the raw CSV):

| Use case | Settings | Picked | Energy saved vs `GPT-5 (high)` |
|---|---|---|---|
| `faq_bot` | general, Short, 0.70, ≤ 15 s | Grok 3 mini Reasoning (high) | 98 % |
| `contract_summary` | long_context, Long, 0.85 | Gemini 2.5 Pro (AI Studio) | 88 % |
| `code_assistant` | coding, Medium, 0.90, OpenAI/Anthropic/Google | Gemini 2.5 Pro (AI Studio) | 92 % |

Total: about 4,200 kg CO₂e per year, against a 5,000 kg budget.

---

## 4. When a spec is rejected

GreenSpec checks the spec in two steps.

**1. Shape** (`spec.py`, before any data is read). Errors give the field location:

| Mistake | Message |
|---|---|
| `min_quality: 85` | `use_cases[0].business.min_quality: min_quality is a share between 0 and 1: write 0.85, not 85` |
| a typo such as `min_qualty` | `use_cases[0].business.min_qualty: Extra inputs are not permitted` |
| `answer_length: Extra Long` | `use_cases[0].design.answer_length: Input should be 'Short', 'Medium' or 'Long'` |
| a missing field | `use_cases[0].dev.task: required` |
| two use cases with the same `id` | `spec: duplicate use case id(s): faq_bot` |

Missing fields are also returned as a separate list (`SpecError.missing`). The chat
agent uses that list to ask for what's missing.

**2. Feasibility** (the engine). If no model meets all the constraints of a use case,
the engine names the constraint that removed the last models: `allowed_providers`,
`reasoning_level`, `max_response_s`, `task_score` or `min_quality`. Loosen that one.
The CLI exits with code 2 in both cases.

---

## 5. Using it from code

```python
from decision.spec import load_spec, parse_spec, dump_spec, SpecError

spec = load_spec("examples/spec.yaml")   # a file path, or YAML text
spec = parse_spec(request_json)          # a dict, e.g. the POST /evaluate body
text = dump_spec(spec)                   # back to YAML, for "export spec.yaml"

try:
    load_spec(text)
except SpecError as e:
    e.errors    # ["use_cases[0].business.min_quality: ...", ...]
    e.missing   # ["use_cases[0].dev.task", ...]
```

Tests: `tests/test_spec.py` (`uv run pytest tests/test_spec.py -q`).
