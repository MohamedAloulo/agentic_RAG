# Agentic RAG Blueprint

A domain-agnostic Agentic RAG skeleton (LangGraph + Qdrant + Ollama) to build on once the hackathon problem is known.

It ships with **no sample data**: add your own documents, prompts and evaluation set.

## Quick start

```bash
start.bat          # Windows
./start.sh         # Linux / macOS
# or
uv run greenspec/app.py
```

Then open http://localhost:7860, upload PDFs or Markdown files, and chat.

Prerequisites: Python 3.11+, [uv](https://docs.astral.sh/uv/), and [Ollama](https://ollama.com) with the models named in `greenspec/config.py` pulled (`LLM_MODEL`, `JUDGE_MODEL`), or an API key for another provider.

## Repository layout

| Path | What it is |
|---|---|
| `greenspec/` | The runnable app (agent graph, retrieval, storage, Gradio UI) |
| `greenspec/README.md` | **Main documentation**: architecture, configuration, customization, Docker, troubleshooting |
| `notebooks/agentic_rag.ipynb` | Step-by-step walkthrough of every pipeline component |
| `notebooks/pdf_to_markdown.ipynb` | Guide to PDF conversion strategies (PyMuPDF, Docling, VLMs) |
| `notebooks/evaluation.ipynb` | RAGAS evaluation of the running system |
| `notebooks/observability.ipynb` | Tracing with Langfuse: concepts and setup |
| `notebooks/data/curated_ragas_qa.json` | Evaluation set **template**: replace it with QA pairs about your documents |

## Adapting it to a new problem

1. **Documents**: put source files in `docs/` or upload them in the UI.
2. **Prompts**: edit `greenspec/rag_agent/prompts.py` for the domain, tone and refusal rules.
3. **Settings**: tune models, chunk sizes and retrieval thresholds in `greenspec/config.py`.
4. **Tools**: add domain tools in `greenspec/rag_agent/tools.py` and wire them in `graph.py`.
5. **Evaluation**: write 10–30 QA records in `curated_ragas_qa.json` and run `evaluation.ipynb`.

## License

MIT. See [LICENSE](LICENSE). Based on the open-source *agentic-rag-for-dummies* project; keep the original copyright notice.

## Docker and Jenkins

Run the frontend and API together with
`docker compose up --build --wait`. Open http://127.0.0.1:8080 for
the frontend or http://127.0.0.1:8000/docs for the API. The API image
prepares the checked-in CSV during the build. To verify the deployment,
run `sh scripts/smoke-test.sh`. It checks liveness, data readiness, the
example spec, and Prometheus metrics through the frontend proxy.

The chat agent uses Gemini by default. On the Docker host, put the key alone
in `greenspec/secrets/google_api_key` (gitignored). Compose mounts it as a
Docker secret at `/run/secrets/google_api_key`: it is never copied into an
image or exposed as an environment variable. Optional non-secret settings go
in `greenspec/.env` (copy `greenspec/.env.example`). Without the key,
everything except `/chat` works. To use a local model
instead, set `LLM_PROVIDER=ollama` in that file, start Compose with
`--profile ollama`, and pull the model with
`docker compose exec ollama ollama pull granite4.1:8b`. On the deployment
agent, keep `greenspec/secrets/google_api_key` on the host (or write it from
a Jenkins credential before deploying), never in the repository.

Create two Jenkins Multibranch Pipeline jobs with script paths
`Jenkinsfile` and `Jenkinsfile.deploy`. CI agents need Python 3.13
available to uv, Node, npm, and Docker Compose. The deployment job
runs on the agent labeled `greenspec-deploy` and only deploys `main`.
Use a persistent Docker host for this agent so the previous release's
images are available for rollback. Configure the main CI job to run
before deployment. Prometheus metrics are served at `/metrics` on the
API.

If Docker has exhausted its automatic address pools, set
`GREENSPEC_NETWORK_SUBNET` to a subnet that does not overlap any existing
network before running Compose.
