# GreenSpec API

FastAPI app in [`main.py`](main.py). Everything except `/chat` works **without the LLM**:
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
| `LLM_PROVIDER` | `gemini` | chat model provider: `gemini` or `ollama` (local, no key) |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | Gemini model id |
| `GOOGLE_API_KEY_FILE` | `greenspec/secrets/google_api_key` (Docker: `/run/secrets/google_api_key`) | file holding the Gemini key, a **server secret**, see [Gemini API key](#gemini-api-key). Without it `/chat` returns 503 with "API key is not set"; everything else works. `GOOGLE_API_KEY` (env) is only a fallback |
| `LLM_TIMEOUT_S`, `LLM_MAX_RETRIES` | `60`, `2` | per-call timeout and retries for Gemini |
| `GREENSPEC_CHAT_RATE_LIMIT` | `20` | `/chat` messages per minute per client IP (`0` = no limit); above it, `429` with `Retry-After` |
| `LLM_MODEL`, `OLLAMA_BASE_URL` | `granite4.1:8b`, `http://localhost:11434` | with `LLM_PROVIDER=ollama`: the model and where Ollama runs |

Settings are read from the environment, then from `greenspec/.env` (copy
[`../.env.example`](../.env.example)); real environment variables win over the file.

The app starts even when the data files are missing: `/health` stays 200, `/ready` returns
503, and data endpoints return 503 with the command to run.

## Gemini API key

The key is a server secret. The browser only talks to this API; the API calls Gemini.

- Put it alone in `greenspec/secrets/google_api_key` (one line). The folder is gitignored
  and excluded from Docker images by `.dockerignore` (`tests/test_security.py` checks both).
- In Docker it is a **Docker secret**: Compose mounts that file read-only at
  `/run/secrets/google_api_key`. It is not an environment variable, so `docker inspect`
  and `docker compose config` don't show it. `scripts/deploy.sh` creates an empty file if
  it is missing (otherwise Docker would create a directory in its place).
- Never give it to the frontend: no `VITE_*` variable, no endpoint returns it.
- It is read only in `rag_agent/llm.py`, held as a `SecretStr`, and never logged.
- Errors from the provider (which can quote a request URL with `key=...`) never reach a
  client: `/chat` answers `503` with a generic message and an error id, and the details go
  to the server log under that id, with the key and any `AIza...` string replaced by
  `[REDACTED]` ([`security.py`](security.py), a filter on every log handler that keeps
  each record's arguments, so uvicorn's access log still formats).
- `/chat` is rate-limited per client IP so nobody can burn the quota. Behind a reverse
  proxy, start uvicorn with `--proxy-headers --forwarded-allow-ips=<proxy ip>` so the limit
  sees the real client address (the Docker image does this behind nginx).
- In Google AI Studio, restrict the key to the Generative Language API and set a quota.

## Endpoints

| Method and path | Purpose | Responses |
|---|---|---|
| `GET /health` | liveness (Docker healthcheck, CD smoke test) | always `200 {"status": "ok"}` |
| `GET /ready` | readiness: data files loaded | `200 {"status": "ready", "snapshot_date"}` or `503` |
| `GET /models?task=&length=` | dropdowns and comparison table | `200`, `422` for an unknown task or length, `503` |
| `GET /spec/example` | the demo spec (`examples/spec.yaml`) as JSON, to prefill the form | `200` |
| `POST /evaluate?days=365` | spec JSON → report | `200`, `422` invalid spec, `503` |
| `POST /chat` | talk to the agent | `200`, `422` empty message, `429` rate limit, `503` agent loading / not configured / provider failed |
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
ingestion). Until it is ready, `/chat` waits for it on the first call. If the key is
missing, `/chat` and `/chat/status` say so. Any other failure (provider down, quota, bad
key) returns `503` with an error id only; the rest of the API keeps working. Conversations live in memory and are lost on restart. Details:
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
contains `greenspec_`. `tests/test_security.py` checks that the key never appears in a
response, a log line, a tracked file, and that `.env` is gitignored and docker-ignored,
plus the rate limit.
