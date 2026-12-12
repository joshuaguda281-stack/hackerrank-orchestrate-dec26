# Token usage and cost report — final scored run

This report covers the run that generated the submitted `output.csv`.

## Provider and model usage

No model calls were made in the final scored run. The pipeline ran its deterministic evidence, allocation, and validation tiers only; the optional Gemini tiers (`--use-model`) are implemented in `code/agents/model_client.py` but were not enabled because no `GEMINI_API_KEY` was configured in this environment.

## Token totals

- Input tokens: 0
- Output tokens: 0
- Total tokens: 0
- Scored requests in the run: 500
- Average tokens per scored request: 0.0

## Cost

- Estimated total cost (USD): 0.0
- Estimated cost per scored request (USD): 0.0
- Pricing basis: provider list prices per 1M tokens; marked as estimates because no usage-metered call was made in this run.

## Reliability

- Model failures recorded: 0
- Model retries recorded: 0
- Cache hits recorded: 0
- Deterministic-only case decisions: 500

## Notes on measurement availability

- Token counts, costs, retries, and cache figures come from the run tracker (`code/evaluation/usage_run.json`). Zeros reflect a genuinely model-free run, not unreported usage; no usage figure in this file is estimated beyond the labelled list-price cost basis.
