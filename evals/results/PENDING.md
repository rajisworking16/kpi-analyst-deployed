# Tier 2 results: how to produce them

Tier 2 runs are committed in this folder, and the gate is `enforce: true`. The
freshness check reads the newest `*.json` here by git commit time. A new run is
required after any change to `app/planner`, `app/writer`, `app/tools`, `app/llm` or
`catalogue/`, otherwise the freshness check fails CI.

## To produce results
```bash
# 1. Get the CSVs (free Kaggle account): see scripts/get_data.md
#    Put the 9 Olist CSVs in data/raw/

# 2. Build the database
make data                         # -> data/olist.duckdb

# 3. Start Ollama with the model
ollama pull qwen2.5:7b
ollama serve                      # if it is not already running

# 4. Run every golden + holdout question (writes evals/results/<timestamp>.json)
make evals                        # or: .venv/bin/python -m scripts.run_evals --hardware-note "<your machine>"

# 5. Commit the results file
git add evals/results/*.json
git commit -m "Tier 2 eval results"

# 6. Copy the printed markdown summary into the README "Evals" section.
#    Headline numbers = the holdout column only.
```

If a holdout threshold is missed, CI fails once `enforce: true`. Don't lower a
threshold after seeing the holdout numbers; record the miss in the README instead.
