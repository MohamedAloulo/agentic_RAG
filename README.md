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
