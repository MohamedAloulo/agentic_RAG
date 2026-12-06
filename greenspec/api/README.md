# GreenSpec API

FastAPI app in [`main.py`](main.py). Everything except `/chat` works **without Ollama**:
the numbers come from the decision engine ([`../decision/README.md`](../decision/README.md)).

## Run

From the repo root:

```powershell
uv run uvicorn api.main:app --app-dir greenspec --port 8000
```

Interactive docs: http://localhost:8000/docs (Swagger) and http://localhost:8000/redoc.

| Environment variable | Default | Meaning |
|---|---|---|
| `GREENSPEC_CLEAN_DIR` | `greenspec/data/clean` | folder with the cleaned Parquet files from `prepare.py` |
| `GREENSPEC_CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | comma-separated origins allowed to call the API (the Vite dev server) |
| `GREENSPEC_AGENT_WARMUP` | `true` | load the chat agent in a background thread at startup (`false`: load on the first `/chat`) |
| `GREENSPEC_DOWNLOAD_PAPER` | `true` | let the agent download the paper from arXiv when it is missing from `knowledge/` |
| `LLM_MODEL`, `OLLAMA_BASE_URL` | `granite4.1:8b`, `http://localhost:11434` | the chat model and where Ollama runs (in Docker: `http://ollama:11434`) |

The app starts even when the data files are missing: `/health` stays 200, `/ready` returns
503, and data endpoints return 503 with the command to run.

## Endpoints

| Method and path | Purpose | Responses |
|---|---|---|
| `GET /health` | liveness (Docker healthcheck, CD smoke test) | always `200 {"status": "ok"}` |
| `GET /ready` | readiness: data files loaded | `200 {"status": "ready", "snapshot_date"}` or `503` |
| `GET /models?task=&length=` | dropdowns and comparison table | `200`, `422` for an unknown task or length, `503` |
| `GET /spec/example` | the demo spec (`examples/spec.yaml`) as JSON, to prefill the form | `200` |
| `POST /evaluate?days=365` | spec JSON → report | `200`, `422` invalid spec, `503` |
| `POST /chat` | talk to the agent | `200`, `422` empty message, `503` agent loading / Ollama unreachable |
| `GET /chat/status` | `ready`, `loading`, `not loaded` or `error` (with the reason) | `200` |
| `DELETE /chat/{thread_id}` | forget a conversation | `200`, `503` |
| `GET /metrics` | Prometheus metrics | `200` text |

### `GET /models`

Query parameters, both optional:
- `task`: `general`, `reasoning`, `coding`, `agentic`, `instruction`, `long_context`, `factual`
- `length`: `Short`, `Medium`, `Long`

```json
{
  "snapshot_date": "2026-11-18",
  "count": 57,
  "providers": ["Anthropic", "DeepSeek", "Google", "..."],
  "models": [
    {"model": "...", "api_id": "...", "provider": "...", "host": "...", "length": "Short",
     "reasoning_level": "default", "context_window": 128000, "energy_wh": 0.32, "energy_wh_std": 0.03,
     "carbon_g": 0.1, "water_ml": 1.2, "response_time_s": 12.7, "score": 32.0}
  ]
}
```

With `task`, each row has one `score`. Without it, each row has every `score_*` column.
Rows are sorted by length, then energy (lowest first). Missing values are `null`.

### `POST /evaluate`

Body: the spec as JSON, with the same fields as `spec.yaml` (see
[`../decision/SPEC.md`](../decision/SPEC.md)). The frontend can convert an imported YAML
file to JSON before sending it.

```powershell
curl.exe -X POST http://localhost:8000/evaluate -H "Content-Type: application/json" -d '@spec.json'
```

**200**: the report described in [`../decision/README.md`](../decision/README.md) §7.
Always read `status`:

| `status` | Meaning | What the UI shows |
|---|---|---|
| `ok` | every use case has a model, CO₂ within budget | green |
| `over_budget` | every use case has a model, CO₂ over budget | red budget indicator |
| `infeasible` | at least one use case has no model | that use case's `error.message`, and which constraint to loosen (`error.constraint`) |

**422**: the spec is invalid. `detail.errors` holds readable messages with field paths, and
`detail.missing` lists the required fields that are absent:

```json
{"detail": {
  "errors": ["use_cases[0].business.min_quality: min_quality is a share between 0 and 1: write 0.85, not 85",
             "use_cases[0].dev.task: required"],
  "missing": ["use_cases[0].dev.task"]
}}
```

FastAPI's own 422 (for example a body that is not JSON) has the usual
`detail: [{loc, msg, type}]` list instead.

**503**: the data files are missing.

### `POST /chat`

```json
// request: omit thread_id on the first message, then reuse the one returned
{"thread_id": null, "message": "Which model for a short FAQ bot at 50k requests/day?"}

// response: the agent needs a constraint
{"thread_id": "8c1e…", "answer": "What quality floor do you need …?", "needs_clarification": true,
 "question": "What quality floor do you need …?"}

// next request on the same thread
{"thread_id": "8c1e…", "message": "85%, at most 15 seconds"}

// response: the answer
{"thread_id": "8c1e…", "answer": "Use …", "needs_clarification": false, "question": null}
```

The agent loads in a background thread at startup (embedding model, Qdrant, knowledge
ingestion). Until it is ready, `/chat` waits for it on the first call. If loading fails or
Ollama is not reachable, `/chat` returns `503` with the reason and the rest of the API keeps
working. Conversations live in memory and are lost on restart. Details:
[`../rag_agent/README.md`](../rag_agent/README.md).

### `GET /metrics`

Prometheus format. HTTP metrics come from `prometheus-fastapi-instrumentator`
(`http_requests_total`, `http_request_duration_seconds`, ...), plus:

| Metric | Type | Meaning |
|---|---|---|
| `greenspec_specs_evaluated_total{status}` | counter | specs evaluated, by `ok` / `over_budget` / `infeasible` |
| `greenspec_co2_saved_kg` | gauge | yearly kg CO₂e saved vs the baseline by the last evaluated spec |
| `greenspec_co2_saved_kg_cumulative_total` | counter | sum of the yearly savings over every evaluated spec |

`/metrics` and `/health` are left out of the HTTP metrics.

## Tests

```powershell
uv run pytest tests/test_api.py -q
```

`tests/test_api.py` uses `TestClient` on the synthetic dataset. It checks every endpoint,
the 422 / 503 cases, the CORS header for `http://localhost:5173`, and that `/metrics`
contains `greenspec_`.
