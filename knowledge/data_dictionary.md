# GreenSpec data dictionary

The master CSV supplies all history. Dates use month/day/year in the source. Model aliases are normalized. Percentage strings become points, missing scores stay missing, Unicode minus signs retain their sign, throughput commas are removed, and context suffixes use decimal multipliers. Rows missing energy are excluded. Repeated date/model/length observations use numeric means and first text values.

snapshots.parquet contains every cleaned snapshot. latest.parquet selects the maximum date. models.parquet summarizes latest rows by model, taking the first available identity fields in ascending output-length order, averaging each task score across available lengths and listing those lengths in available_lengths. Use latest.parquet for length-specific decisions.

| Column | Unit | Meaning | Source |
|---|---|---|---|
| snapshot_date | date | Measurement snapshot date | SnapshotDate |
| model | text | Normalized model variant | Model |
| api_id | text | Provider API identifier | API ID |
| provider | text | Model provider | Company |
| size_class | text | Model size category | Size |
| hardware | text | Inferred hardware | Hardware |
| host | text | Hosting platform | Host |
| length | text | Output-length bucket | length |
| output_tokens | tokens | Generated answer length | Query Length |
| context_window | tokens | Model context capacity | ContextWindow |
| aa_index | index points | Artificial Analysis Intelligence Index | Artificial Analysis Intelligence Index |
| gpqa | points (0–100) | GPQA Diamond (Scientific Reasoning) | GPQA Diamond (Scientific Reasoning) |
| hle | points (0–100) | Humanity's Last Exam (Reasoning & Knowledge) | Humanity's Last Exam (Reasoning & Knowledge) |
| aime_2025 | points (0–100) | AIME 2025 (Competition Math) | AIME 2025 (Competition Math) |
| critpt | points (0–100) | CritPt (Physics Reasoning) | CritPt (Physics Reasoning) |
| livecodebench | points (0–100) | LiveCodeBench (Coding) | LiveCodeBench (Coding) |
| scicode | points (0–100) | SciCode (Coding) | SciCode (Coding) |
| terminal_bench_hard | points (0–100) | Terminal-Bench Hard (Agentic Coding & Terminal Use) | Terminal-Bench Hard (Agentic Coding & Terminal Use) |
| tau2_bench | points (0–100) | 𝜏²-Bench Telecom (Agentic Tool Use) | 𝜏²-Bench Telecom (Agentic Tool Use) |
| ifbench | points (0–100) | IFBench (Instruction Following) | IFBench (Instruction Following) |
| aa_lcr | points (0–100) | AA-LCR (Long Context Reasoning) | AA-LCR (Long Context Reasoning) |
| omniscience_accuracy | points (0–100) | AA-OmniscienceAccuracy | AA-OmniscienceAccuracy |
| omniscience_non_hallucination | points (0–100) | AA-OmniscienceNon-HallucinationRate | AA-OmniscienceNon-HallucinationRate |
| gdpval | text | GDPval-AA | GDPval-AA |
| mmmu_pro | text | MMMU-Pro (Visual Reasoning) | MMMU-Pro (Visual Reasoning) |
| omniscience_index | signed index points | ArtificialAnalysisOmniscience Index | ArtificialAnalysisOmniscience Index |
| first_answer_s | s | First AnswerToken (s) | First AnswerToken (s) |
| ttft_p50_s | s | MedianFirst Chunk (s) | MedianFirst Chunk (s) |
| ttft_p95_s | s | P95First Chunk (s) | P95First Chunk (s) |
| tps_p50 | tokens/s | MedianTokens/s | MedianTokens/s |
| tps_p5 | tokens/s | P5Tokens/s | P5Tokens/s |
| pue | ratio | PUE | PUE |
| wue_site | L/kWh | WUE (Site) | WUE (Site) |
| wue_source | L/kWh | WUE (Source) | WUE (Source) |
| cif | kg CO₂e/kWh | CIF | CIF |
| energy_wh | Wh/query | Mean Combined Energy (Wh) | Mean Combined Energy (Wh) |
| energy_wh_std | Wh/query | Std Combined Energy (Wh) | Std Combined Energy (Wh) |
| carbon_g | g CO₂e/query | Mean Combined Carbon (gCO2e) | Mean Combined Carbon (gCO2e) |
| carbon_g_std | g CO₂e/query | Std Combined Carbon (gCO2e) | Std Combined Carbon (gCO2e) |
| water_ml | mL/query | Mean Combined Water (Site & Source, mL) | Mean Combined Water (Site & Source, mL) |
| water_ml_std | mL/query | Std Combined Water (Site & Source, mL) | Std Combined Water (Site & Source, mL) |
| water_site_ml | mL/query | Mean Combined Water (Site, mL) | Mean Combined Water (Site, mL) |
| water_source_ml | mL/query | Mean Combined Water (Source, mL) | Mean Combined Water (Source, mL) |
| reasoning_level | text | Reasoning setting from model name, otherwise default | model |
| response_time_s | s | Estimated seconds until the full output is generated | first_answer_s + output_tokens / tps_p50 |
| score_general | points | Mean of available benchmarks | aa_index |
| score_reasoning | points | Mean of available benchmarks | gpqa, hle, aime_2025, critpt |
| score_coding | points | Mean of available benchmarks | livecodebench, scicode, terminal_bench_hard |
| score_agentic | points | Mean of available benchmarks | tau2_bench, terminal_bench_hard |
| score_instruction | points | Mean of available benchmarks | ifbench |
| score_long_context | points | Mean of available benchmarks | aa_lcr |
| score_factual | points | Mean of available benchmarks | omniscience_accuracy, omniscience_non_hallucination |
| available_lengths | list | Output lengths available per model on the latest date | length |
