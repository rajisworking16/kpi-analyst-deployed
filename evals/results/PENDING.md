# Tier 2 results: pending

No Tier 2 eval run has been made yet, so there are no measured numbers in this repo.
Every eval number in the README is `[TBD: measured by scripts/run_evals.py]`.

**Why:** Tier 2 runs on the real Olist data, and `data/raw/` was empty when this was
built. CI runs only Tier 1 (fixture data), and the freshness gate is set to
`enforce: false` in `evals/thresholds.yaml`, which makes CI print a warning instead
of failing.

## To produce the first real results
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

# 5. Turn the gate on, in the same commit as the results
#    edit evals/thresholds.yaml: enforce: true
git add evals/results/*.json evals/thresholds.yaml
git commit -m "Tier 2 eval results"

# 6. Copy the printed markdown summary into the README "Evals" section.
#    Headline numbers = the holdout column only.
```

If a holdout threshold is missed, CI fails once `enforce: true`. Don't lower a
threshold after seeing the holdout numbers; record the miss in the README instead.
