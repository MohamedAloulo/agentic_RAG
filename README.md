<div align="center">

# 🌱 GreenSpec

**Sustainability as code for LLM features.**
Write one spec per product, get the lowest-footprint model that still meets your quality bar, and fail CI when you go over your carbon budget.

<p>
  <a href="#overview">Overview</a> •
  <a href="#how-it-works">How It Works</a> •
  <a href="#the-spec">The Spec</a> •
  <a href="#the-chat-agent">Chat Agent</a> •
  <a href="#architecture">Architecture</a> •
  <a href="#installation--usage">Installation & Usage</a> •
  <a href="#troubleshooting">Troubleshooting</a>
</p>

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-API-009688?logo=fastapi&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-Agent-1C3C3C?logo=langchain&logoColor=white)
![Qdrant](https://img.shields.io/badge/Qdrant-Vector%20DB-DC244C)
![React](https://img.shields.io/badge/React-TypeScript-61DAFB?logo=react&logoColor=black)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)
![Jenkins](https://img.shields.io/badge/Jenkins-CI%2FCD-D24939?logo=jenkins&logoColor=white)
![License](https://img.shields.io/badge/License-MIT-green)

<br/><br/>

<img src="assets/demo.gif" alt="GreenSpec demo: import a spec, evaluate it, compare against the GPT-5 baseline, download routing.yaml, then go over the carbon budget" width="900"/>

<sub>Import a spec → evaluate → pick the lowest-energy model per use case → download <code>routing.yaml</code> → tighten the budget and fail it. <a href="assets/demo.mp4">MP4 version</a></sub>

</div>

---

## Overview

Teams pick an LLM for a new feature the easy way: the biggest model available. For most features that is far more model, and far more energy, carbon and water, than the job needs. Nobody notices, because the footprint is never written down next to the requirements.

**GreenSpec** makes the footprint part of the spec. Each team describes its LLM features in one YAML file, where **business**, **design** and **dev** each fill in only their own part. GreenSpec checks the spec against `master_environmental_dataset.csv` (energy, carbon, water, latency and benchmark scores per model, per answer length), then:

1. picks the **lowest-energy model** that still reaches the quality floor and the wait-time limit;
2. shows the **savings** against a baseline (`GPT-5 (high)` by default);
3. writes a ready-to-use **`routing.yaml`** for the app;
4. **fails the CI build** when the yearly CO₂ goes over the budget.

> **Golden rule:** every number comes from plain Python code (pandas over the cleaned dataset), never from the LLM. The chat agent only talks to people, asks for missing information, and calls that code. Everything except `/chat` works with no LLM at all.

### What's inside

| Feature | Description |
|---|---|
| 📝 **Spec as code** | One YAML file per product; business, design and dev each own a block |
| ⚖️ **Decision engine** | Lowest `energy_wh` among models that pass the provider, reasoning, latency and quality filters |
| 📉 **Savings report** | Yearly kWh, kg CO₂e and litres of water vs the baseline, with a ± range |
| 🧭 **`routing.yaml`** | The chosen model, its API id, `max_output_tokens` and fallbacks, per use case |
| 🚦 **CI carbon gate** | `python -m greenspec check` exits `1` over budget, `2` on an invalid spec |
| 💬 **Chat agent** | LangGraph agent that asks for missing constraints, then calls the engine through data tools |
| 📚 **Method RAG** | Hybrid (dense + BM25) search over the source paper and data dictionary, to explain *how* numbers are computed |
| 🖥️ **React frontend** | Spec form, YAML import/export, decisions table, budget status, `routing.yaml` download |
| 📈 **Monitoring** | Prometheus `/metrics`, including specs evaluated and CO₂ saved |
| 🐳 **Delivery** | Docker Compose, Jenkins CI (4 quality gates) and CD with smoke test and rollback |

### Baseline, metric and result

| | |
|---|---|
| **Baseline** | Every use case runs on `GPT-5 (high)`: **21.72 Wh** per query at Medium length (snapshot 2026-11-18) |
| **Metric** | Wh and gCO₂e per 1,000 requests with every use case at or above its quality floor, plus yearly totals at the spec's volume |
| **Target** | At least **60 % less energy** on the demo spec, with no use case below its floor |
| **Result** | **96.7 % less energy, 97.1 % less carbon, 98.4 % less water** on [`examples/spec.yaml`](examples/spec.yaml) |

Output of `python -m greenspec check examples/spec.yaml` on the 2026-11-18 snapshot:

```text
GreenSpec: Acme support app  (snapshot 2026-11-18, baseline GPT-5 (high))
  - faq_bot              Grok 3 mini Reasoning (high)  (0.3207 Wh/query, 98.3% less energy than baseline)
  - contract_summary     Gemini 2.5 Pro (AI Studio)  (2.5377 Wh/query, 88.1% less energy than baseline)
  - code_assistant       Gemini 2.5 Pro (AI Studio)  (1.8089 Wh/query, 91.7% less energy than baseline)
  Total: 4,206 kg CO2e/year, saves 96.7% energy / 97.1% carbon / 98.4% water
  Budget: 4,206 / 5,000 kg CO2e/year
PASS
```

That is about **417 MWh, 142 t CO₂e and 1.96 million litres of water saved per year** for one demo product (± 21 %).

### 🎯 Three Ways to Use This Repo

**1️⃣ Product: web app.** Fill in or import a spec in the React frontend, evaluate it, and download `routing.yaml`. Run it with Docker Compose.

**2️⃣ Pipeline: CLI quality gate.** Commit `spec.yaml` next to your code and run `python -m greenspec check` in CI. The build fails when the spec goes over its carbon budget.

**3️⃣ Conversation: chat agent.** Ask *"Which model for a short FAQ bot at 50k requests/day?"*. The agent asks for what is missing, then answers with numbers from the engine and cites the snapshot date.

---

## How It Works

### Data Preparation

[`greenspec/data/prepare.py`](greenspec/data/prepare.py) turns the raw CSV (59,926 rows × 109 columns, snapshots from 2025-09-10 to 2026-11-18) into three Parquet files:

```
master_environmental_dataset.csv ─► prepare.py ─► greenspec/data/clean/
                                                    ├── snapshots.parquet   every cleaned row (trends)
                                                    ├── latest.parquet      newest snapshot (decisions)
                                                    └── models.parquet      one row per model (dropdowns)
```

Cleaning steps: normalise model names, parse percentages and `--`, the Unicode minus `−`, thousands separators and `4k`/`1m` context windows, keep the useful columns under short snake_case names, drop rows with no energy value, merge 519 duplicate keys, then derive:

- `reasoning_level` from the model name (`minimal`, `low`, `medium`, `high`, or `default`);
- `response_time_s = first_answer_s + output_tokens / tps_p50`: how long the user waits for the **full** answer;
- seven task scores (`score_general`, `score_reasoning`, `score_coding`, `score_agentic`, `score_instruction`, `score_long_context`, `score_factual`), each the mean of its benchmarks.

`tests/test_prepare.py` checks the result: no duplicate keys, positive impacts, scores in [0, 100], `carbon_g ≈ energy_wh × cif`, `water_ml ≈ site + source`, 61 models in the latest snapshot, and `GPT-5 (high)` at Medium ≈ 21.72 Wh. The column list is in [`knowledge/data_dictionary.md`](knowledge/data_dictionary.md).

### Model Selection: `recommend()`

```
Pool (latest snapshot, this answer length)
  → Quality floor = min_quality × best score for the task   (computed before any filter)
  → Filters: allowed_providers → reasoning_level → max_response_s → has a task score → ≥ floor
  → Choice: lowest energy_wh   (ties: lowest carbon_g, then name)
  → Top-3 alternatives, and the reason every other model was rejected
```

The floor is computed on **all** models, so limiting providers never lowers the bar. If nothing passes, the engine names the constraint that removed the last models, so you know what to relax. Details: [`greenspec/decision/README.md`](greenspec/decision/README.md).

### Footprint and Savings

With `N = requests_per_day × days`:

| Output | Formula |
|---|---|
| `energy_kwh` | `energy_wh × N / 1000` |
| `carbon_kg` | `carbon_g × N / 1000` |
| `water_l` | `water_ml × N / 1000` |
| range | `(mean ∓ std) × N / 1000` |
| `savings_pct` | `(baseline − model) / baseline × 100`, same length and volume |

The per-query values come from the paper's method (energy from latency, throughput, GPU/non-GPU power and PUE; carbon = energy × CIF; water = energy × (WUE site / PUE + WUE source)). GreenSpec reads them from the dataset and only scales them. The formulas in plain text: [`knowledge/methodology.md`](knowledge/methodology.md).

---

## The Spec

One YAML file per product, one entry per LLM feature. Each role fills only its block:

```yaml
project: Acme support app
baseline_model: GPT-5 (high)        # optional
budget:
  max_co2_kg_per_year: 5000         # business: carbon budget for the whole spec

use_cases:
  - id: faq_bot
    description: Answers simple customer questions in the help widget.
    business:
      requests_per_day: 50000
      min_quality: 0.70             # share of the best model's score for this task (0-1)
    design:
      answer_length: Short          # Short | Medium | Long
      max_response_s: 15            # wait for the full answer, not the first token
    dev:
      task: general                 # general|reasoning|coding|agentic|instruction|long_context|factual
      allowed_providers: [OpenAI, Google, Anthropic]
      reasoning_level: any          # any|default|minimal|low|medium|high
```

| Role | Owns | Why it matters |
|---|---|---|
| **Business** | volume, quality floor, carbon budget | Volume multiplies every per-query number |
| **Design** | answer length, maximum wait | Answer length is one of the biggest energy levers |
| **Dev** | task type, providers, reasoning level | Decides which benchmark score is used |

Unknown keys are refused, so a typo fails loudly. Writing `min_quality: 85` gets the hint *write 0.85*. Full field guide: [`greenspec/decision/SPEC.md`](greenspec/decision/SPEC.md).

**Generated `routing.yaml`:**

```yaml
# Generated by GreenSpec for Acme support app (dataset snapshot 2026-11-18). Regenerate instead of editing.
faq_bot:
  model: Grok 3 mini Reasoning (high)
  api_id: ...
  provider: ...
  answer_length: Short
  max_output_tokens: 300   # cap the answer: it is an energy lever
  fallbacks: [...]         # alternatives, lowest energy first
```

---

## The Chat Agent

The agent is a LangGraph graph (built on [agentic-rag-for-dummies](https://github.com/GiovanniPasq/agentic-rag-for-dummies)) with conversation memory and human-in-the-loop clarification. In GreenSpec it **never produces a number itself**.

```
User message
  → summarize_history       keeps constraints already given in the conversation
  → rewrite_query           recommendation without all its constraints? → pause and ask
      ↳ request_clarification   (graph interrupts; /chat returns needs_clarification = true)
  → agent (per question)    orchestrator ⇄ tools, up to MAX_TOOL_CALLS
  → aggregate_answers       final answer, numbers copied from tool outputs, Sources
```

| Tool | Calls | Used for |
|---|---|---|
| `recommend_model` | `engine.recommend` + `compare_to_baseline` | "Which model for …?" |
| `compare_models` | `engine.model_row`, `footprint` | Named models side by side |
| `footprint_at_scale` | `engine.compare_to_baseline` | One model at a volume, vs baseline |
| `eco_ranking` | `engine.eco_ranking` | Most eco-efficient models (`score / energy_wh`) |
| `search_child_chunks`, `retrieve_parent_chunks` | Qdrant hybrid search | Explaining the method from the paper and data dictionary |

A recommendation is only given once the task, answer length, volume, **quality floor** and **maximum wait** are known. The last two are never assumed: the agent asks.

### Example Conversations

**Asking for missing constraints:**

```
User:  "Which model for a short FAQ bot at 50k requests/day?"
Agent: "What quality floor do you need (share of the best model's score), and what is
        the longest acceptable wait for a full answer?"

User:  "70%, at most 15 seconds"
Agent: [Recommends a model, with energy ± range, yearly savings vs GPT-5 (high),
        answer length and snapshot date. Sources: GreenSpec dataset, snapshot 2026-11-18]
```

**Explaining the method:**

```
User:  "How is the water number computed?"
Agent: [Explains site and source water from WUE, PUE and energy, citing methodology.md
        and the paper]
```

**Comparing models:**

```
User:  "Compare GPT-5 (high) and GPT-5 (minimal) at Medium length."
Agent: [Table of energy, carbon, water and response time, plus the energy ratio]
```

### LLM Provider Configuration

The chat model comes from [`greenspec/rag_agent/llm.py`](greenspec/rag_agent/llm.py), chosen with `LLM_PROVIDER`:

| Provider | Model | Needs |
|---|---|---|
| `gemini` (default) | `GEMINI_MODEL`, default `gemini-3.5-flash-lite` | A key in `greenspec/secrets/google_api_key` |
| `ollama` | `LLM_MODEL`, default `granite4.1:8b`, at `OLLAMA_BASE_URL` | A local [Ollama](https://ollama.com); slow on a small GPU |

**Gemini (default):**

```bash
mkdir -p greenspec/secrets
echo "your-gemini-key" > greenspec/secrets/google_api_key   # one line, gitignored and docker-ignored
```

**Ollama (local, no key):**

```bash
ollama pull granite4.1:8b
# in greenspec/.env
LLM_PROVIDER=ollama
```

> 🔒 The Gemini key is a **server secret**. It is read only in `llm.py` as a `SecretStr`, mounted as a Docker secret (never an environment variable), never sent to the browser, and redacted from every log line. Provider errors reach the client only as a generic `503` with an error id. `/chat` is rate-limited per client IP. See [`greenspec/api/README.md`](greenspec/api/README.md#gemini-api-key).

---

## Architecture

```mermaid
flowchart LR
    CSV[(master_environmental_dataset.csv)] --> PREP[prepare.py]
    PREP --> PQ[(Parquet<br/>snapshots · latest · models)]

    subgraph API [FastAPI · greenspec/api]
        EVAL[POST /evaluate]
        MODELS[GET /models]
        CHAT[POST /chat]
        METRICS[GET /metrics]
    end

    PQ --> ENGINE[Decision engine<br/>pandas]
    ENGINE --> EVAL
    ENGINE --> MODELS
    ENGINE --> TOOLS[Data tools]

    KB[knowledge/<br/>paper · data dictionary · methodology] --> QD[(Qdrant<br/>hybrid search)]
    QD --> AGENT
    TOOLS --> AGENT[LangGraph agent]
    LLM[Gemini / Ollama] <--> AGENT
    AGENT --> CHAT

    FE[React frontend<br/>nginx] -->|/api| API
    CLI[python -m greenspec check] --> ENGINE
    CLI --> CI[Jenkins carbon gate]
    METRICS --> PROM[Prometheus]
```

### 📂 Project Structure

```
.
├── master_environmental_dataset.csv   # Input dataset
├── examples/spec.yaml                 # Demo spec: one app, three LLM features
├── knowledge/                         # Agent knowledge base (paper, data dictionary, methodology)
├── greenspec/                         # Python app (on sys.path)
│   ├── __main__.py                    # `python -m greenspec check ...`
│   ├── config.py                      # Central configuration (models, paths, limits)
│   ├── data/prepare.py                # Raw CSV → cleaned Parquet + data_dictionary.md
│   ├── decision/                      # engine.py · spec.py · evaluate.py · cli.py
│   ├── api/                           # FastAPI app, security (log redaction, rate limit)
│   ├── rag_agent/                     # LangGraph graph, nodes, prompts, data + retrieval tools, llm.py
│   ├── core/                          # RAG system bootstrap, document ingestion, chat interface
│   ├── db/                            # Qdrant wrapper, parent-chunk store
│   ├── scripts/ingest_knowledge.py    # Ingest knowledge/ into Qdrant
│   ├── ui/                            # Gradio developer UI (fallback)
│   └── Dockerfile
├── frontend/                          # React + TypeScript (Vite), served by nginx
├── tests/                             # Pytest: data, engine, spec, evaluate/CLI, API, agent, security
├── notebooks/                         # Agentic RAG walkthrough, PDF conversion, evaluation, observability
├── docker-compose.yml                 # api, frontend, optional ollama
├── Jenkinsfile                        # CI pipeline
├── Jenkinsfile.deploy                 # CD pipeline (main only, with rollback)
└── scripts/                           # deploy.sh, smoke-test.sh
```

### Tech Stack

| Layer | Choice |
|---|---|
| Data | pandas → Parquet (pyarrow) |
| Decision engine, spec, CLI | Python, Pydantic, PyYAML |
| Agent | LangGraph, LangChain, Gemini or Ollama |
| Retrieval | Qdrant (local), `Qwen/Qwen3-Embedding-0.6B` dense + `Qdrant/bm25` sparse, PyMuPDF |
| API | FastAPI, Uvicorn, `prometheus-fastapi-instrumentator` |
| Frontend | React, TypeScript, Vite, nginx |
| Tests | Pytest, httpx (`TestClient`) |
| Delivery | Docker Compose, Jenkins, Prometheus metrics |
| Observability (optional) | Langfuse |

Exact versions are pinned in [`pyproject.toml`](pyproject.toml), [`uv.lock`](uv.lock) and [`frontend/package-lock.json`](frontend/package-lock.json).

---

## Installation & Usage

**Prerequisites:** Python 3.11+ (3.13 in Docker and CI), [uv](https://docs.astral.sh/uv/), Node.js + npm for the frontend, Docker for the full stack, and a Gemini key (or a local Ollama) for the chat.

```bash
git clone https://github.com/MohamedAloulo/agentic_RAG.git
cd agentic_RAG
uv sync
uv run python greenspec/data/prepare.py      # once: builds greenspec/data/clean/*.parquet
```

### Option 1: Docker Compose (Recommended)

```bash
# Optional: the chat agent's key (everything else works without it)
mkdir -p greenspec/secrets && echo "your-gemini-key" > greenspec/secrets/google_api_key

docker compose up --build --wait
sh scripts/smoke-test.sh                       # liveness, readiness, example spec, metrics
```

- Frontend: http://127.0.0.1:8080
- API docs: http://127.0.0.1:8000/docs

Optional, non-secret settings go in `greenspec/.env` (copy [`greenspec/.env.example`](greenspec/.env.example)). For a local model instead of Gemini, set `LLM_PROVIDER=ollama` there, then:

```bash
docker compose --profile ollama up --build --wait
docker compose exec ollama ollama pull granite4.1:8b
```

### Option 2: Run Locally (Development)

**API:**

```bash
uv run uvicorn api.main:app --app-dir greenspec --port 8000
```

**Frontend** (in a second terminal):

```bash
cd frontend
npm ci
npm run dev          # http://localhost:5173, calls the API at http://localhost:8000
```

To point the frontend at another API, copy `frontend/.env.example` to `frontend/.env.local` and set `VITE_API_URL`.

### Option 3: CLI Quality Gate

```bash
uv run python -m greenspec check examples/spec.yaml --out reports/
```

| Option | Meaning |
|---|---|
| `--out DIR` | Write `report.json`, `report.md` and `routing.yaml` |
| `--days N` | Period for the totals (default 365) |
| `--data-dir DIR` | Cleaned files folder (default `greenspec/data/clean`) |
| `--json` | Print the full report as JSON |

| Exit code | Meaning |
|---|---|
| `0` | Every use case has a model and the yearly CO₂ is within budget |
| `1` | Over the carbon budget |
| `2` | Invalid spec, missing file, a use case with no model, or data not prepared |

### Option 4: Gradio Developer UI

The original agentic-RAG chat UI, kept as a developer fallback:

```bash
./start.sh           # Linux / macOS
start.bat            # Windows
# or
uv run greenspec/app.py      # http://localhost:7860
```

> Qdrant runs in local-file mode, which one process can open at a time: don't run the Gradio UI and the API together.

### API Endpoints

| Method and path | Purpose |
|---|---|
| `GET /health` | Liveness, always `200` |
| `GET /ready` | `200` once the Parquet files are loaded, else `503` |
| `GET /models?task=&length=` | Model table for dropdowns and comparisons |
| `GET /spec/example` | The demo spec as JSON |
| `POST /evaluate?days=365` | Spec JSON → report (`status`: `ok`, `over_budget` or `infeasible`) |
| `POST /chat` | `{thread_id, message}` → `{thread_id, answer, needs_clarification, question}` |
| `GET /chat/status` | `ready`, `loading`, `not loaded` or `error` |
| `DELETE /chat/{thread_id}` | Forget a conversation |
| `GET /metrics` | Prometheus, plus `greenspec_specs_evaluated_total` and `greenspec_co2_saved_kg` |

Full request and response shapes: [`greenspec/api/README.md`](greenspec/api/README.md).

### Tests

```bash
uv run pytest -q
```

About 110 tests over data cleaning, the engine (expected answers recomputed with plain pandas on a synthetic dataset), spec validation, the report and every CLI exit code, the API, the agent (no LLM needed: stub graph and fake agent), and key safety.

### CI/CD with Jenkins

Create two Multibranch Pipeline jobs, with script paths `Jenkinsfile` and `Jenkinsfile.deploy`.

| Pipeline | Stages |
|---|---|
| **CI** (`Jenkinsfile`, every push) | `uv sync` → **gate 1** pytest → **gate 2** `prepare.py` + data tests → **gate 3** carbon budget (`greenspec check`, report archived) → **gate 4** frontend build → Docker builds |
| **CD** (`Jenkinsfile.deploy`, `main` only) | Build and tag images → `docker compose up` → smoke test → roll back to the previous tag if it fails |

CI agents need Python 3.13 for uv, Node, npm and Docker Compose. The deploy job runs on the agent labelled `greenspec-deploy`; use a persistent Docker host so the previous images are available for rollback. Keep `greenspec/secrets/google_api_key` on that host (or write it from a Jenkins credential), never in the repository.

---

## Configuration

Main settings in [`greenspec/config.py`](greenspec/config.py), overridable through environment variables or `greenspec/.env`:

| Setting | Default | Meaning |
|---|---|---|
| `BASELINE_MODEL` | `GPT-5 (high)` | Model the savings are measured against |
| `GREENSPEC_CLEAN_DIR` | `greenspec/data/clean` | Cleaned Parquet files |
| `LLM_PROVIDER` | `gemini` | `gemini` or `ollama` |
| `GEMINI_MODEL` / `LLM_MODEL` | `gemini-3.5-flash-lite` / `granite4.1:8b` | Chat model |
| `GREENSPEC_CHAT_RATE_LIMIT` | `20` | `/chat` messages per minute per client (`0` = no limit) |
| `GREENSPEC_CORS_ORIGINS` | `http://localhost:5173,...` | Origins allowed to call the API |
| `GREENSPEC_AGENT_WARMUP` | `true` | Load the agent at startup instead of on the first `/chat` |
| `GREENSPEC_DOWNLOAD_PAPER` | `true` | Download the paper from arXiv if it is missing |
| `DENSE_MODEL` / `SPARSE_MODEL` | `Qwen/Qwen3-Embedding-0.6B` / `Qdrant/bm25` | Embeddings for the method search |
| `MAX_TOOL_CALLS` / `MAX_ITERATIONS` | `8` / `10` | Agent loop limits |
| `LANGFUSE_ENABLED` | `false` | Optional tracing with Langfuse |

Retrieval, chunking and agent tuning are documented in [`greenspec/README.md`](greenspec/README.md).

---

## Troubleshooting

| Area | Common problems | Suggested solutions |
|---|---|---|
| **Data not prepared** | `/ready` returns `503`; CLI exits `2` with "data files missing" | Run `uv run python greenspec/data/prepare.py` from the repo root |
| **No candidate model** | A use case is `infeasible` | Read `error.constraint` and relax it: lower `min_quality`, raise `max_response_s`, allow more providers, or set `reasoning_level: any` |
| **Spec rejected (422)** | `min_quality` out of range, unknown key, missing field | Use a share (`0.85`, not `85`); check spelling; see `detail.missing` |
| **Chat not configured** | `/chat` returns `503` "API key is not set" | Put the key alone in `greenspec/secrets/google_api_key`, or switch to `LLM_PROVIDER=ollama` |
| **Chat too slow** | Answers take minutes with Ollama | Use Gemini, or a larger GPU; local 8B models are slow on small GPUs |
| **Too many requests** | `/chat` returns `429` | Wait for `Retry-After`, or raise `GREENSPEC_CHAT_RATE_LIMIT` |
| **Qdrant locked** | Agent fails to load because the local Qdrant folder is already open | Don't run the Gradio UI and the API at the same time |
| **Frontend can't reach the API** | CORS errors in the browser | Add the frontend origin to `GREENSPEC_CORS_ORIGINS`, or set `VITE_API_URL` |
| **Docker network** | Compose fails: address pools exhausted | Set `GREENSPEC_NETWORK_SUBNET` to a free subnet |
| **Key mounted as a folder** | Docker created `greenspec/secrets/google_api_key/` | Delete the folder and create the file (`scripts/deploy.sh` creates an empty one) |

---

## Data Disclosure

- **Dataset:** [`master_environmental_dataset.csv`](master_environmental_dataset.csv), provided by the hackathon. Per-query energy, carbon and water, latency, throughput and benchmark scores for LLMs, by answer length, snapshots 2025-09-10 to 2026-11-18. GreenSpec uses the latest snapshot (2026-11-18) for decisions and the full history for trends. Cleaning rules: [`knowledge/data_dictionary.md`](knowledge/data_dictionary.md).
- **Method:** Nidhal Jegham, Marwan Abdelatti, Chan Young Koh, Lassad Elmoubarki, Abdeltawab Hendawi. *How Hungry is AI? Benchmarking Energy, Water, and Carbon Footprint of LLM Inference.* arXiv:[2505.09598v6](https://arxiv.org/abs/2505.09598v6), 2025. Licensed [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The PDF is downloaded from arXiv at ingestion and is not committed.
- **Limits:** numbers are estimates with a ± range (shown everywhere), valid for the snapshot date printed next to them. Scores are benchmark results, not a guarantee of quality on your own task.

## License

MIT. See [LICENSE](LICENSE).

The agentic RAG core (LangGraph graph, parent/child chunking, hybrid retrieval, Gradio UI, notebooks) comes from [agentic-rag-for-dummies](https://github.com/GiovanniPasq/agentic-rag-for-dummies) by Giovanni Pasqualino, MIT licensed; the original copyright notice is kept.

<div align="center">

If GreenSpec helped you ship a lighter LLM feature, a star ⭐️ would mean a lot :)

</div>
