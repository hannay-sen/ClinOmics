
# ClinOmics

Tracks Alzheimer's, Parkinson's and ALS clinical trials with weekly data updates, quality checks and plain-English summaries.

## How it works

```
ClinicalTrials.gov API -> DuckDB SQL tables -> data checks -> local LLM summaries -> Streamlit dashboard
```

GitHub Actions runs this every Monday and saves the results in `data/` as Parquet files. The dashboard reads those files.

| Path | What it does |
|---|---|
| `pipeline/fetch.py` | Downloads every trial for each condition, page by page |
| `sql/build.sql` | Cleans dates and builds the tables |
| `sql/checks.sql` | Runs the data checks |
| `pipeline/summarize.py` | Writes summaries with Ollama |
| `pipeline/run.py` | Runs all the steps and records status changes |
| `app.py` | The dashboard |

## Run it

Needs Python 3.11 or newer.

```bash
pip install -r requirements-dev.txt
python -m pipeline.run
streamlit run app.py
```

Summaries are optional. To get them, install [Ollama](https://ollama.com) and run `ollama pull llama3.2:3b` before the pipeline.

Run the tests with `python -m pytest`.

## Data checks

| Check | What happens |
|---|---|
| Missing start or completion date | Flagged |
| Duplicate ID | Flagged, copies merged |
| Possible duplicate (same title and sponsor) | Flagged |
| Invalid status | Flagged and left out |
| Completion before start | Flagged |
| Outdated status (still "recruiting" after its completion date) | Flagged |

## Limits

- Summaries come from a small AI model. The code rejects a summary containing a number that is not in the official text, but other mistakes can get through.
- Each run writes up to 40 summaries, recruiting trials first, so most trials will not have one at the start.
- This is a student project, not medical advice.

Data from [ClinicalTrials.gov](https://clinicaltrials.gov), U.S. National Library of Medicine.
