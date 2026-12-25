# CI eval gate

The GitHub Actions workflow in `.github/workflows/eval-gate.yml` runs on every
pull request, every push to `main`, and manual dispatch.

## What runs

1. `uv run pytest -q` — unit tests.
2. **Deterministic self-check** — the `echo` suite followed by
   `verdict compare --fail-on-regression`.
3. **Live Natural Plan gate** — 10 stratified meeting tasks and 10 stratified
   calendar tasks, each compared against a stored baseline:
   - `ci/baseline/meeting_stratified_10.jsonl`
   - `ci/baseline/calendar_stratified_10.jsonl`

   Candidate runs use the same command as the baseline, for example:

   ```bash
   uv run verdict run --suite natural_plan --subset meeting \
     --limit 10 --stratify --concurrency 2 --output runs/ci-meeting
   ```

   Each comparison fails the job when any task regresses.

## Credentials

The live gate is skipped with a notice when no API key secret is configured, or
on pull requests from forks (where repository secrets are not available). Unit
tests and the deterministic echo gate always run.

Add one of these repository secrets:

- `DEEPSEEK_API_KEY` — default provider, model `deepseek-chat`
- `OPENAI_API_KEY`
- `VERDICT_LLM_API_KEY`

Optional repository variables: `VERDICT_LLM_MODEL`, `VERDICT_LLM_BASE_URL`.

## Refreshing the baseline

The stratified sampler is deterministic: the task set depends only on the
suite, subset, `--limit`, and `--stratify`. Refresh a baseline with the exact
command the workflow uses:

```bash
uv run verdict run --suite natural_plan --subset meeting --limit 10 --stratify --output runs/baseline-meeting
cp runs/baseline-meeting/results.jsonl ci/baseline/meeting_stratified_10.jsonl

uv run verdict run --suite natural_plan --subset calendar --limit 10 --stratify --output runs/baseline-calendar
cp runs/baseline-calendar/results.jsonl ci/baseline/calendar_stratified_10.jsonl
```

Refresh a baseline in its own pull request so baseline changes are reviewed
separately from agent or prompt changes.

## Artifacts

Every workflow run uploads the JSONL results, Markdown reports, and
self-contained HTML reports (`report.html`, `compare.html`) as the
`verdict-reports` artifact.

## Notes

- Live gates call a real LLM, so a flipped task can occasionally be sampling
  noise rather than a true regression. For higher confidence, rerun the job, or
  increase `--limit` and use `--trials` when refreshing the baseline.
- The stored baselines were recorded with `deepseek-chat` at temperature `0.0`.
