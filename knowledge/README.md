# Agent knowledge base

The GreenSpec chat agent searches these documents **only to explain the method**
(how energy, carbon and water are computed, what PUE, WUE and CIF mean, where the data
comes from). Every number it gives comes from the data tools, not from these files.

| File | Source | In git |
|---|---|---|
| `how_hungry_is_ai_2505.09598v6.pdf` | downloaded from arXiv by `greenspec/scripts/ingest_knowledge.py` the first time it runs | no (gitignored) |
| `data_dictionary.md` | copied from `greenspec/data/data_dictionary.md`, written by `prepare.py` | yes |
| `methodology.md` | written by the team: the paper's energy, water and carbon formulas in clean text, checked against the dataset, and how GreenSpec scales them to a deployment | yes |

Ingest (from the repo root; the API also does it when the agent starts):

```powershell
uv run python greenspec/scripts/ingest_knowledge.py
```

Set `GREENSPEC_DOWNLOAD_PAPER=false` to skip the download (for example offline); put the
PDF in this folder by hand instead.

## Credit

Nidhal Jegham, Marwan Abdelatti, Chan Young Koh, Lassad Elmoubarki, Abdeltawab Hendawi.
*How Hungry is AI? Benchmarking Energy, Water, and Carbon Footprint of LLM Inference.*
arXiv:2505.09598v6, 2025. https://arxiv.org/abs/2505.09598v6

Licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The PDF is
used unchanged; it is converted to Markdown and split into chunks for search.
