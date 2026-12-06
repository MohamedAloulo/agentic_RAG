# GreenSpec chat agent

A LangGraph agent (the existing graph in `graph.py`) that talks to people, asks for missing
constraints, and calls the decision engine. **It never produces a number itself**: every
number comes from a data tool, which calls `decision/engine.py`. Document search is only
used to explain the method.

## Chat model

[`llm.py`](llm.py) builds it from `LLM_PROVIDER` (team decision, 2026-12-06):

| Provider | Model | Needs |
|---|---|---|
| `gemini` (default) | `GEMINI_MODEL`, default `gemini-3.5-flash-lite` | the key in `greenspec/secrets/google_api_key` (a Docker secret in Compose) |
| `ollama` | `LLM_MODEL`, default `granite4.1:8b`, at `OLLAMA_BASE_URL` | a local Ollama; slow on a small GPU |

The key is read only in `llm.py`, as a `SecretStr`. A missing key is an `LLMConfigError`
raised before the embedding model loads, so `/chat/status` explains it at once. Key safety
in the API: [`../api/README.md`](../api/README.md#gemini-api-key). Everything else in
GreenSpec (`/evaluate`, the CLI) works without an LLM.

List types in the data tools are `list[str]` that also accept a comma-separated string,
because Gemini's function schema doesn't take `Union` types.

## Flow

```
user message
  → summarize_history          keeps the constraints already given in the conversation
  → rewrite_query              recommendation without all its constraints? → pause and ask
      ↳ request_clarification  (graph interrupts; /chat returns needs_clarification = true)
  → agent (per question)       orchestrator ⇄ tools, up to MAX_TOOL_CALLS
  → aggregate_answers          final answer, numbers copied from tool outputs, Sources
```

## Asking for missing information

A **recommendation** is answered only when all of these are known (from this message or
earlier in the conversation). Otherwise the agent asks for every missing one in one question:

| Field | Notes |
|---|---|
| task type | inferred from a clear description (FAQ bot → general, code assistant → coding, contract summary → long_context); asked only if the use case isn't described |
| answer length | Short / Medium / Long |
| requests per day | |
| quality floor | share of the best model's score, e.g. 85 %. **Never assumed** (team decision). |
| maximum wait | seconds, or "no limit". **Never assumed** (team decision). |

Comparison, footprint and ranking questions need the answer length (a footprint also needs
the volume). Method questions need nothing more.

The `recommend_model` tool also makes `min_quality` a required argument, so the model
cannot skip the question.

## Tools

| Tool | Calls | Use for |
|---|---|---|
| `recommend_model(task, answer_length, requests_per_day, min_quality, max_response_s, allowed_providers, reasoning_level)` | `engine.recommend` + `compare_to_baseline` | "which model for …" |
| `compare_models(models, answer_length, requests_per_day?)` | `engine.model_row`, `footprint` | named models side by side, energy ratio |
| `footprint_at_scale(model, answer_length, requests_per_day, days=365)` | `engine.compare_to_baseline` | one model at a volume, vs baseline |
| `eco_ranking(task, answer_length, top=10)` | `engine.eco_ranking` | most eco-efficient models |
| `search_child_chunks`, `retrieve_parent_chunks` | Qdrant | the paper and the data dictionary, for method questions |

Code: data tools in [`data_tools.py`](data_tools.py), retrieval tools in [`tools.py`](tools.py).
Every data tool output starts with `[GreenSpec data · snapshot <date> · answer length <L>]`
and gives ± ranges, so the agent can state them. Errors come back as text starting with
`DATA_ERROR:` (unknown model with close names, the constraint that blocked every model, …)
instead of crashing the graph.

## Prompts

[`prompts.py`](prompts.py): numbers only from data tools, copied exactly; always state the
answer length, the snapshot date and the ± range; explain a `DATA_ERROR` and suggest
relaxing the blocking constraint; document search only for the method; end with
`Sources:` (`GreenSpec dataset, snapshot <date>` and/or document file names).

`nodes.py`: the agent's first step used to be forced to `search_child_chunks`. It now has
to call *a* tool first: a data tool for numbers, or the search for the method (team decision).

## Knowledge base

`knowledge/` (see [`knowledge/README.md`](../../knowledge/README.md)): the paper
*How Hungry is AI?* (arXiv 2505.09598v6, CC BY 4.0), downloaded from arXiv on first
ingestion (not committed), `data_dictionary.md`, copied from `greenspec/data/`, and
`methodology.md`, the paper's formulas in clean text (the PDF's equations come out garbled
when converted, which led the model to a wrong water formula) plus how GreenSpec scales them.

```powershell
uv run python greenspec/scripts/ingest_knowledge.py
```

The API runs the same ingestion when the agent loads; files already ingested are skipped.
Qdrant runs in local-file mode (`qdrant_db/`), which one process can open at a time: don't
run the Gradio UI and the API at the same time.

## Conversations

One conversation per `thread_id` (`RAGSystem.get_config(thread_id)`), kept in memory
(`InMemorySaver`): restarting the API forgets them. `ChatInterface.ask(thread_id, message)`
runs one blocking turn and returns `{answer, needs_clarification, question}`. When the
previous turn asked a clarification, the next message on the same thread resumes the
paused graph. The Gradio UI keeps its single default thread.

## Acceptance questions (PLAN.md §3.C)

To run once the real data files exist (`prepare.py`) and the LLM is configured:

1. "Which model for a short FAQ bot at 50k requests/day?" → the agent asks for the quality
   floor and the maximum wait; after the reply, it recommends a model with its savings.
2. "How is the water number computed?" → method from the paper / data dictionary.
3. "Compare GPT-5 (high) and GPT-5 (minimal) at Medium length." → table and energy ratio.

## Tests

`tests/test_agent.py` runs without any LLM: each data tool against the engine on the
synthetic dataset, `ask()` with a stub graph (clarification pause, then resume), and
`POST /chat` with a fake agent (conversation, 422, 503 when the agent can't load or
the provider fails). `tests/test_security.py` covers the provider factory and the key safety.
