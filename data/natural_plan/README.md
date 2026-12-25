# Natural Plan data

Verdict uses the **meeting planning** and **calendar scheduling** subsets of
[Natural Plan](https://github.com/google-deepmind/natural-plan) so the public
benchmark stays non-travel.

## Download

```bash
uv run python scripts/download_natural_plan.py
```

This writes:

```text
data/natural_plan/meeting_planning.json
data/natural_plan/calendar_scheduling.json
```

The files are gitignored. The data is licensed CC-BY 4.0 by DeepMind; see the
upstream repository for details.

## Metrics

Verdict adapts the official evaluation logic:

- **Meeting planning:** parse the proposed schedule, count valid meetings, and
  compare that count with the golden plan's valid-meeting count.
- **Calendar scheduling:** parse the proposed day and time range, then compare
  it with the golden solution.

This is intentionally not exact string matching. A different valid schedule can
earn the same meeting score as the golden plan.

## Run

```bash
export VERDICT_LLM_API_KEY="..."
export VERDICT_LLM_BASE_URL="https://api.deepseek.com"
export VERDICT_LLM_MODEL="deepseek-chat"

uv run verdict run --suite natural_plan --subset meeting --limit 10 --stratify
uv run verdict run --suite natural_plan --subset calendar --limit 10 --stratify
```

Use `prompt_0shot` instead of `prompt_5shot` if you want a cheaper baseline:

```bash
uv run verdict run --suite natural_plan --subset meeting --prompt-field prompt_0shot --limit 10
```

Measure consistency with repeated trials:

```bash
uv run verdict run --suite natural_plan --subset calendar --limit 5 --trials 3 --concurrency 2
```
