from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd


# Raw CSV headers and the corresponding names in section 3.A of PLAN.md.
RENAME_MAP = {
    "SnapshotDate": "snapshot_date",
    "Model": "model",
    "API ID": "api_id",
    "Company": "provider",
    "Size": "size_class",
    "Hardware": "hardware",
    "Host": "host",
    "length": "length",
    "Query Length": "output_tokens",
    "ContextWindow": "context_window",
    "Artificial Analysis Intelligence Index": "aa_index",
    "GPQA Diamond (Scientific Reasoning)": "gpqa",
    "Humanity's Last Exam (Reasoning & Knowledge)": "hle",
    "AIME 2025 (Competition Math)": "aime_2025",
    "CritPt (Physics Reasoning)": "critpt",
    "LiveCodeBench (Coding)": "livecodebench",
    "SciCode (Coding)": "scicode",
    "Terminal-Bench Hard (Agentic Coding & Terminal Use)": "terminal_bench_hard",
    "𝜏²-Bench Telecom (Agentic Tool Use)": "tau2_bench",
    "IFBench (Instruction Following)": "ifbench",
    "AA-LCR (Long Context Reasoning)": "aa_lcr",
    "AA-OmniscienceAccuracy": "omniscience_accuracy",
    "AA-OmniscienceNon-HallucinationRate": "omniscience_non_hallucination",
    "GDPval-AA": "gdpval",
    "MMMU-Pro (Visual Reasoning)": "mmmu_pro",
    "ArtificialAnalysisOmniscience Index": "omniscience_index",
    "First AnswerToken (s)": "first_answer_s",
    "MedianFirst Chunk (s)": "ttft_p50_s",
    "P95First Chunk (s)": "ttft_p95_s",
    "MedianTokens/s": "tps_p50",
    "P5Tokens/s": "tps_p5",
    "PUE": "pue",
    "WUE (Site)": "wue_site",
    "WUE (Source)": "wue_source",
    "CIF": "cif",
    "Mean Combined Energy (Wh)": "energy_wh",
    "Std Combined Energy (Wh)": "energy_wh_std",
    "Mean Combined Carbon (gCO2e)": "carbon_g",
    "Std Combined Carbon (gCO2e)": "carbon_g_std",
    "Mean Combined Water (Site & Source, mL)": "water_ml",
    "Std Combined Water (Site & Source, mL)": "water_ml_std",
    "Mean Combined Water (Site, mL)": "water_site_ml",
    "Mean Combined Water (Source, mL)": "water_source_ml",
}


KEY_COLUMNS = ["snapshot_date", "model", "length"]


TASK_BENCHMARKS = {
    "score_general": ["aa_index"],
    "score_reasoning": ["gpqa", "hle", "aime_2025", "critpt"],
    "score_coding": ["livecodebench", "scicode", "terminal_bench_hard"],
    "score_agentic": ["tau2_bench", "terminal_bench_hard"],
    "score_instruction": ["ifbench"],
    "score_long_context": ["aa_lcr"],
    "score_factual": ["omniscience_accuracy", "omniscience_non_hallucination"],
}


def prepare(path="master_environmental_dataset.csv"):
    df = pd.read_csv(path, encoding="utf-8", low_memory=False)

    # Step 2: Standardize model names.
    df["Model"] = (
        df["Model"]
        .str.replace("AI_Studio", "AI Studio", regex=False)
        .replace({"Gemini 2.5 Pro Vertex": "Gemini 2.5 Pro (Vertex)"})
    )

    # Step 3: Parse snapshot dates.
    df["SnapshotDate"] = pd.to_datetime(df["SnapshotDate"], format="%m/%d/%Y")

    # Step 4: Convert percentage scores to the 0–100 scale.
    for column in df.select_dtypes(include=["object", "string"]):
        values = df[column].astype("string").str.strip()
        if values.str.endswith("%", na=False).any():
            scores = values.replace({"--": pd.NA, "": pd.NA}).str.removesuffix("%")
            df[column] = pd.to_numeric(scores, errors="raise").astype("float64")

    # Step 5: Preserve the sign of the Omniscience Index.
    column = "ArtificialAnalysisOmniscience Index"
    scores = (
        df[column].astype("string").str.strip()
        .str.replace("\u2212", "-", regex=False)
        .replace({"--": pd.NA, "": pd.NA})
    )
    df[column] = pd.to_numeric(scores, errors="raise").astype("float64")

    # Step 6: Parse generation speeds, including values with thousands separators.
    for column in ["MedianTokens/s", "P5Tokens/s", "P25Tokens/s", "P75Tokens/s", "P95Tokens/s"]:
        speeds = (
            df[column].astype("string").str.strip()
            .str.replace(",", "", regex=False)
            .replace({"--": pd.NA, "": pd.NA})
        )
        df[column] = pd.to_numeric(speeds, errors="raise").astype("float64")

    # Step 7: Convert context windows to integer token counts.
    context = df["ContextWindow"].astype("string").str.strip().str.lower()
    parts = context.str.extract(r"^(?P<amount>\d+)(?P<unit>[km])$")
    amount = pd.to_numeric(parts["amount"], errors="raise")
    multiplier = parts["unit"].map({"k": 1_000, "m": 1_000_000})
    df["ContextWindow"] = (amount * multiplier).astype("int64")

    # Step 8: Select the team schema.
    clean = df.loc[:, list(RENAME_MAP)].rename(columns=RENAME_MAP)

    # Step 9: Exclude observations with missing energy per request.
    clean = clean.dropna(subset=["energy_wh"])

    # Step 10: Merge repeated observations at the same date, model and length.
    rules = {}
    for column in clean.columns:
        if column in KEY_COLUMNS:
            continue
        if pd.api.types.is_numeric_dtype(clean[column]):
            rules[column] = "mean"
        else:
            rules[column] = "first"

    merged = clean.groupby(KEY_COLUMNS, as_index=False, sort=False, dropna=False).agg(rules)
    merged = merged.loc[:, clean.columns]
    for column in ["output_tokens", "context_window"]:
        merged[column] = merged[column].astype("Int64")
    # Step 11: Derive the fields used by the decision engine.
    merged["reasoning_level"] = (
        merged["model"].str.extract(r"\((minimal|low|medium|high)\)", expand=False)
        .fillna("default")
    )
    merged["response_time_s"] = merged["first_answer_s"] + merged["output_tokens"] / merged["tps_p50"]
    for score, benchmarks in TASK_BENCHMARKS.items():
        merged[score] = merged[benchmarks].mean(axis=1, skipna=True)

    return merged


def model_catalog(latest):
    # Scores summarize the available output lengths equally for this catalog.
    identity = ["api_id", "provider", "size_class", "hardware", "host",
                "reasoning_level", "context_window"]
    groups = latest.sort_values("output_tokens").groupby("model", sort=True)
    catalog = groups[identity].first()
    catalog = catalog.join(groups[list(TASK_BENCHMARKS)].mean())
    catalog["available_lengths"] = groups["length"].agg(list)
    return catalog.reset_index()


def dictionary(columns):
    units = {
        "snapshot_date": "date", "output_tokens": "tokens", "context_window": "tokens",
        "aa_index": "index points", "omniscience_index": "signed index points",
        "wue_site": "L/kWh", "wue_source": "L/kWh", "cif": "kg CO₂e/kWh",
        "pue": "ratio", "first_answer_s": "s", "ttft_p50_s": "s", "ttft_p95_s": "s",
        "response_time_s": "s", "tps_p5": "tokens/s", "tps_p50": "tokens/s",
    }
    sources = {value: key for key, value in RENAME_MAP.items()}
    descriptions = {
        "snapshot_date": "Measurement snapshot date", "model": "Normalized model variant",
        "api_id": "Provider API identifier", "output_tokens": "Generated answer length",
        "context_window": "Model context capacity", "size_class": "Model size category",
        "host": "Hosting platform", "provider": "Model provider", "length": "Output-length bucket",
        "hardware": "Inferred hardware", "reasoning_level": "Reasoning setting from model name, otherwise default",
        "response_time_s": "Estimated seconds until the full output is generated",
    }
    lines = ["# GreenSpec data dictionary", "",
             "The master CSV supplies all history. Dates use month/day/year in the source. "
             "Model aliases are normalized. Percentage strings become points, missing scores stay missing, "
             "Unicode minus signs retain their sign, throughput commas are removed, and context suffixes use decimal multipliers. "
             "Rows missing energy are excluded. Repeated date/model/length observations use numeric means and first text values.",
             "", "snapshots.parquet contains every cleaned snapshot. latest.parquet selects the maximum date. "
             "models.parquet summarizes latest rows by model, taking the first available identity fields in ascending output-length order, "
             "averaging each task score across available lengths and listing those lengths in available_lengths. "
             "Use latest.parquet for length-specific decisions.", "",
             "| Column | Unit | Meaning | Source |", "|---|---|---|---|"]
    for col in [*columns, "available_lengths"]:
        unit = units.get(col, "text")
        source = sources.get(col, "")
        meaning = descriptions.get(col, source)
        if col in TASK_BENCHMARKS:
            unit, meaning, source = "points", "Mean of available benchmarks", ", ".join(TASK_BENCHMARKS[col])
        elif col in {b for bs in TASK_BENCHMARKS.values() for b in bs} and col != "aa_index":
            unit = "points (0–100)"
        elif col.startswith(("energy_", "carbon_", "water_")):
            unit = {"energy":"Wh/query", "carbon":"g CO₂e/query", "water":"mL/query"}[col.split("_")[0]]
        elif col == "response_time_s":
            source = "first_answer_s + output_tokens / tps_p50"
        elif col == "reasoning_level":
            source = "model"
        elif col == "available_lengths":
            unit, meaning, source = "list", "Output lengths available per model on the latest date", "length"
        lines.append(f"| {col} | {unit} | {meaning} | {source} |")
    return "\n".join(lines) + "\n"


def export(path="master_environmental_dataset.csv", data_dir=None):
    data_dir = Path(data_dir) if data_dir else Path(__file__).resolve().parent
    clean_dir = data_dir / "clean"
    clean_dir.mkdir(parents=True, exist_ok=True)
    snapshots = prepare(path)
    latest = snapshots.loc[snapshots["snapshot_date"].eq(snapshots["snapshot_date"].max())]
    tables = {"snapshots": snapshots, "latest": latest, "models": model_catalog(latest)}
    with TemporaryDirectory(dir=data_dir) as staging:
        stage = Path(staging)
        for name, table in tables.items():
            table.to_parquet(stage / f"{name}.parquet", index=False)
        (stage / "data_dictionary.md").write_text(dictionary(snapshots.columns), encoding="utf-8")
        for name in tables:
            (stage / f"{name}.parquet").replace(clean_dir / f"{name}.parquet")
        (stage / "data_dictionary.md").replace(data_dir / "data_dictionary.md")
    for name, table in tables.items():
        print(f"{name}.parquet: {len(table):,} rows, {len(table.columns)} columns")


if __name__ == "__main__":
    export()
