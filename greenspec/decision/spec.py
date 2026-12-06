"""GreenSpec spec format: what business, design and dev each decide for one LLM feature.

The spec is plain YAML (see examples/spec.yaml). This module only validates
its shape; it does not read the dataset. Whether a use case has a candidate
model is the engine's job.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

import config

Task = Literal["general", "reasoning", "coding", "agentic", "instruction", "long_context", "factual"]
AnswerLength = Literal["Short", "Medium", "Long"]
ReasoningLevel = Literal["any", "default", "minimal", "low", "medium", "high"]


class _Strict(BaseModel):
    # Reject unknown keys so a typo like `min_qualty` fails instead of being ignored.
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Business(_Strict):
    requests_per_day: int = Field(gt=0, description="Expected volume, requests per day.")
    min_quality: float = Field(
        gt=0, le=1,
        description="Share of the best model's score for this task (0-1). 0.85 = at least 85 % of the best.")

    @field_validator("min_quality", mode="before")
    @classmethod
    def _not_a_percent(cls, v):
        if isinstance(v, (int, float)) and 1 < v <= 100:
            raise ValueError(f"min_quality is a share between 0 and 1: write {v / 100:g}, not {v}")
        return v


class Design(_Strict):
    answer_length: AnswerLength = Field(description="Short (~300 tokens), Medium (~1000) or Long (~1500).")
    max_response_s: float | None = Field(
        default=None, gt=0, description="Longest acceptable wait for the full answer, in seconds.")


class Dev(_Strict):
    task: Task
    allowed_providers: list[str] | None = Field(default=None, description="Empty or missing = any provider.")
    reasoning_level: ReasoningLevel = "any"

    @field_validator("allowed_providers")
    @classmethod
    def _clean_providers(cls, v):
        if v is None:
            return None
        cleaned = [p.strip() for p in v if p and p.strip()]
        return cleaned or None


class UseCase(_Strict):
    id: str = Field(pattern=r"^[a-z][a-z0-9_]*$", description="snake_case key, used in routing.yaml.")
    description: str | None = None
    business: Business
    design: Design
    dev: Dev


class Budget(_Strict):
    max_co2_kg_per_year: float = Field(gt=0)


class Spec(_Strict):
    project: str = Field(min_length=1)
    baseline_model: str = config.BASELINE_MODEL
    budget: Budget | None = None
    use_cases: list[UseCase] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique_ids(self):
        seen, dupes = set(), set()
        for uc in self.use_cases:
            (dupes if uc.id in seen else seen).add(uc.id)
        if dupes:
            raise ValueError(f"duplicate use case id(s): {', '.join(sorted(dupes))}")
        return self


# --- Loading ------------------------------------------------------------------

class SpecError(ValueError):
    """Invalid spec. `errors` is a list of readable messages; `missing` lists absent required fields."""

    def __init__(self, errors: list[str], missing: list[str] | None = None):
        self.errors = errors
        self.missing = missing or []
        super().__init__("Invalid spec:\n" + "\n".join(f"  - {e}" for e in errors))


def _path(loc: tuple) -> str:
    out = ""
    for part in loc:
        out += f"[{part}]" if isinstance(part, int) else (f".{part}" if out else str(part))
    return out or "spec"


def parse_spec(data: dict) -> Spec:
    """Validate a spec dict (from YAML or the API). Raises SpecError."""
    if not isinstance(data, dict):
        raise SpecError(["the spec must be a mapping with project and use_cases"])
    try:
        return Spec.model_validate(data)
    except ValidationError as e:
        errors, missing = [], []
        for err in e.errors():
            path = _path(err["loc"])
            if err["type"] == "missing":
                missing.append(path)
                errors.append(f"{path}: required")
            else:
                msg = err["msg"].removeprefix("Value error, ")
                errors.append(f"{path}: {msg}")
        raise SpecError(errors, missing) from None


def load_spec(source: str | Path) -> Spec:
    """Load a spec from a YAML file path, or from YAML text if `source` is not an existing file."""
    if isinstance(source, Path) or (isinstance(source, str) and "\n" not in source and Path(source).is_file()):
        text = Path(source).read_text(encoding="utf-8")
    else:
        text = str(source)
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as e:
        raise SpecError([f"not valid YAML: {e}"]) from None
    return parse_spec(data)


def dump_spec(spec: Spec) -> str:
    """Spec back to YAML (front 'export spec.yaml')."""
    return yaml.safe_dump(spec.model_dump(exclude_none=True), sort_keys=False, allow_unicode=True)
