"""GreenSpec API.

    uv run uvicorn api.main:app --app-dir greenspec --port 8000

Everything here except /chat works without Ollama: numbers come from the
decision engine (pandas), never from the LLM.
"""

from __future__ import annotations

import json
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

import yaml
from fastapi import Body, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from prometheus_client import Counter, Gauge
from prometheus_fastapi_instrumentator import Instrumentator

from decision import engine
from decision.evaluate import evaluate_spec
from decision.spec import SpecError

log = logging.getLogger("greenspec.api")

EXAMPLE_SPEC_PATH = Path(__file__).resolve().parents[2] / "examples" / "spec.yaml"
CORS_ORIGINS = [o.strip() for o in os.environ.get(
    "GREENSPEC_CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",") if o.strip()]

TaskParam = Literal["general", "reasoning", "coding", "agentic", "instruction", "long_context", "factual"]
LengthParam = Literal["Short", "Medium", "Long"]

# --- Business metrics (module level: registered once per process) ---------------
SPECS_EVALUATED = Counter(
    "greenspec_specs_evaluated", "Specs evaluated through /evaluate, by result status.", ["status"])
CO2_SAVED_KG = Gauge(
    "greenspec_co2_saved_kg", "Yearly kg CO2e saved vs the baseline by the last evaluated spec.")
CO2_SAVED_KG_TOTAL = Counter(
    "greenspec_co2_saved_kg_cumulative", "Sum of the yearly kg CO2e saved over every evaluated spec.")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Warm the Parquet cache so the first request is fast. Never fail startup:
    # /health must stay up and /ready reports whether the data is there.
    if engine.is_ready():
        log.info("GreenSpec data loaded (snapshot %s) from %s", engine.snapshot_date(), engine.data_dir())
    else:
        log.warning("GreenSpec data not found in %s; run greenspec/data/prepare.py", engine.data_dir())
    yield


app = FastAPI(
    title="GreenSpec API",
    description="Sustainability as code for LLM features: pick the lowest-footprint model "
                "that meets each feature's quality floor, and prove the savings.",
    version="0.1.0",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware, allow_origins=CORS_ORIGINS, allow_methods=["*"], allow_headers=["*"],
)
Instrumentator(excluded_handlers=["/metrics", "/health"]).instrument(app).expose(
    app, endpoint="/metrics", include_in_schema=False)


@app.exception_handler(engine.DataNotReady)
async def _data_not_ready(_, exc: engine.DataNotReady):
    return JSONResponse(status_code=503, content={"detail": str(exc)})


def _records(df) -> list[dict]:
    """DataFrame -> JSON-safe records (NaN -> null, numpy -> Python)."""
    return json.loads(df.to_json(orient="records", date_format="iso"))


# --- Endpoints ------------------------------------------------------------------

@app.get("/health", tags=["ops"])
def health():
    """Liveness: always 200 while the process runs."""
    return {"status": "ok"}


@app.get("/ready", tags=["ops"])
def ready():
    """Readiness: 200 once the cleaned data files are loaded, 503 before."""
    if not engine.is_ready():
        return JSONResponse(status_code=503, content={"status": "data not ready", "data_dir": str(engine.data_dir())})
    return {"status": "ready", "snapshot_date": engine.snapshot_date()}


@app.get("/models", tags=["data"])
def models(task: TaskParam | None = None, length: LengthParam | None = None):
    """Latest-snapshot rows for dropdowns and comparison tables.

    With `task`, each row has one `score` column for that task; without it, every `score_*` column.
    """
    df = engine.model_table(task=task, length=length)
    return {
        "snapshot_date": engine.snapshot_date(),
        "count": len(df),
        "providers": sorted(df["provider"].dropna().unique().tolist()),
        "models": _records(df),
    }


@app.get("/spec/example", tags=["spec"])
def example_spec():
    """The demo spec (examples/spec.yaml) as JSON: a starting point for the spec form."""
    return yaml.safe_load(EXAMPLE_SPEC_PATH.read_text(encoding="utf-8"))


@app.post("/evaluate", tags=["spec"])
def evaluate(
    spec: dict = Body(..., description="The spec as JSON (same fields as spec.yaml)."),
    days: int = Query(365, gt=0, le=3650, description="Period for the totals."),
):
    """Spec -> report: decisions, yearly footprint vs baseline, budget check, routing.yaml.

    - 200: the report. Check `status`: `ok`, `over_budget` or `infeasible`
      (a use case with no model has an `error` with the blocking constraint).
    - 422: invalid spec, with `errors` (readable, with field paths) and `missing` (absent required fields).
    - 503: the cleaned data files are missing.
    """
    try:
        report = evaluate_spec(spec, days=days)
    except SpecError as e:
        raise HTTPException(status_code=422, detail={"errors": e.errors, "missing": e.missing}) from None

    SPECS_EVALUATED.labels(status=report["status"]).inc()
    saved = max(report["totals"]["saved_year"]["carbon_kg"], 0.0) * 365 / days  # normalised to a year
    CO2_SAVED_KG.set(saved)
    CO2_SAVED_KG_TOTAL.inc(saved)
    return report


@app.post("/chat", tags=["agent"])
def chat(payload: dict = Body(..., examples=[{"thread_id": "abc", "message": "Which model for a FAQ bot?"}])):
    """Talk to the GreenSpec agent. Wired in the agent step (needs Ollama)."""
    raise HTTPException(status_code=501, detail="The chat agent is not wired yet.")
