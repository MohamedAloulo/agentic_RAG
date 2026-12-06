# How GreenSpec computes energy, carbon and water

This note restates, in plain text, the per-query method of the paper *How Hungry is AI?
Benchmarking Energy, Water, and Carbon Footprint of LLM Inference* (Jegham et al., arXiv
2505.09598v6, CC BY 4.0), which the GreenSpec dataset follows, and how GreenSpec scales it
to a deployment. The formulas below were checked against the dataset columns
(`greenspec/data/data_dictionary.md`). GreenSpec never recomputes per-query values: it
reads them from the dataset and multiplies by the request volume.

## Answer lengths

Every per-query figure depends on the prompt and answer length:

| Length | Input tokens | Output tokens |
|---|---|---|
| Short | 100 | 300 |
| Medium | 1,000 | 1,000 |
| Long | 10,000 | 1,500 |

## Energy per query (Wh), paper equations 1 and 2

For one query on model *i*:

E = (L_i + Output length / R_i) / 3600 × (P_GPU × U_GPU + P_nonGPU × U_nonGPU) × PUE

- L_i: time to the first token, in seconds (latency).
- R_i: output speed, in tokens per second.
- (L_i + Output length / R_i) is the time the hardware is busy for the query, in seconds;
  dividing by 3600 turns it into hours.
- P_GPU, P_nonGPU: power of the GPUs and of the rest of the server (CPU, memory, ...), in W.
- U_GPU, U_nonGPU: their utilisation during inference.
- PUE: power usage effectiveness of the data centre (cooling and power overhead, ≥ 1).

GPU utilisation is uncertain, so the paper computes E twice, with the lowest (U_GPU,min)
and highest (U_GPU,max) utilisation, and takes the expected value:

E_expected = 0.5 × E_max + 0.5 × E_min

The latency and speed inputs vary from run to run. The paper draws them 10,000 times
(Monte Carlo, Gaussian copula with a correlation of −0.3 between latency and speed) and
reports the mean and the standard deviation. These are the dataset columns `energy_wh`
and `energy_wh_std`.

## Water per query (mL), paper equation 4

Water has two parts:

- On-site cooling water: (E / PUE) × WUE_site. The energy is divided by PUE because
  cooling water is counted against the IT energy only.
- Off-site water, used to produce the electricity: E × WUE_source.

Water = (E / PUE) × WUE_site + E × WUE_source

WUE_site and WUE_source are in L/kWh, so Wh × L/kWh gives mL. The dataset columns are
`water_site_ml`, `water_source_ml`, and their sum `water_ml` (with `water_ml_std`).

## Carbon per query (g CO₂e), paper equation 5

Carbon = E × CIF

CIF is the carbon intensity of the electricity, in kg CO₂e/kWh, so Wh × kg/kWh gives g CO₂e.
Dataset columns: `carbon_g` and `carbon_g_std`.

PUE, WUE_site, WUE_source and CIF depend on the data centre and the region where the
provider runs the model (columns `pue`, `wue_site`, `wue_source`, `cif`).

## What is counted (scope)

The figures cover the inference phase only: running the query.

- Water is water **consumption** (water permanently removed from the source, mostly by
  evaporation), not withdrawal. It counts on-site cooling (Scope 1, WUE_site) and the
  water used to generate the electricity (Scope 2, WUE_source).
- Carbon counts the emissions of the electricity used (Scope 2). On-site combustion
  (Scope 1) is left out as negligible.
- Embodied water and carbon from manufacturing, transporting and retiring the hardware
  (Scope 3) are **not included**. The paper explains why in its Appendix B: they vary a
  lot between vendors and cannot be fairly assigned to a single query. The general
  definition of WUE in the paper mentions Scope 3, but the study's numbers do not
  include it.

## From one query to a deployment (GreenSpec)

GreenSpec multiplies the per-query values by the number of requests:

- requests = requests per day × days (365 for a year).
- energy (kWh) = energy_wh × requests / 1000
- carbon (kg CO₂e) = carbon_g × requests / 1000
- water (L) = water_ml × requests / 1000

The range given with every footprint is mean ± one standard deviation, scaled the same
way (the low end is never below zero). The "±" percentage is the largest of std / mean
across energy, carbon and water.

Savings against the baseline model (GPT-5 (high) by default) are
(baseline − chosen) / baseline × 100, per metric, at the same length and volume.

## Response time and quality

- `response_time_s` estimates the seconds until the full answer is generated:
  time to first answer + output tokens / median output speed (`tps_p50`).
- Quality scores are benchmark means per task (for example `score_general` is the
  Artificial Analysis index; `score_reasoning` averages GPQA, HLE, AIME 2025 and CritPt).
  The quality floor in a request is a share of the best model's score for that task.
- The eco-efficiency ranking divides the task score by `energy_wh`: a simple form of the
  paper's eco-efficiency idea.

## Where the numbers come from

All per-query values come from the latest snapshot of the GreenSpec dataset
(`latest.parquet`, built by `greenspec/data/prepare.py`). The agent reports them through its
data tools, which state the snapshot date; it never computes them itself.
