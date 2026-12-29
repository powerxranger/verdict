"""Command-line interface for Verdict."""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
from typing import Optional

import typer
from dotenv import load_dotenv

from verdict.agents.http import HttpAgent
from verdict.calibration import (
    build_calibration,
    format_calibration_markdown,
    load_labels,
)
from verdict.compare import compare_runs, load_results, write_compare_markdown
from verdict.html_report import write_compare_html, write_html
from verdict.judge import RubricJudge, judge_results
from verdict.metrics import result_passed
from verdict.report import write_jsonl, write_markdown
from verdict.runner import run_suite
from verdict.schemas import RunResult
from verdict.suites.loader import DeclarativeSuite

app = typer.Typer(
    help="Verdict: a lightweight, local-first evaluation harness for LLM agents.",
    add_completion=False,
)


@app.callback()
def _main() -> None:
    """Verdict command-line interface."""


def _rubric_judge(
    suite: DeclarativeSuite,
    *,
    model: str | None,
    threshold: float,
) -> RubricJudge:
    if not suite.judge:
        raise typer.BadParameter("This suite file has no judge config.")
    try:
        return RubricJudge(
            criteria=list(suite.judge["criteria"]),
            system_prompt=str(suite.judge["system_prompt"]),
            metric_name=str(suite.judge.get("metric") or "plan_quality"),
            when=list(suite.judge.get("when") or []),
            model=model,
            threshold=threshold,
        )
    except (RuntimeError, ValueError) as exc:
        raise typer.BadParameter(str(exc))


@app.command()
def run(
    suite_file: Path = typer.Option(
        ...,
        "--suite-file",
        exists=True,
        dir_okay=False,
        help="Suite JSON file (tasks, checks, optional judge rubric).",
    ),
    agent_url: str = typer.Option(..., "--agent-url", help="HTTP agent endpoint URL."),
    stream: bool = typer.Option(
        False, "--stream/--no-stream", help="Use the SSE streaming transport."
    ),
    api_key: Optional[str] = typer.Option(
        None, "--api-key", help="Optional API key (or VERDICT_AGENT_API_KEY)."
    ),
    auth_header: str = typer.Option("Authorization", help="Auth header name."),
    auth_scheme: str = typer.Option("Bearer", help="Auth scheme (blank for raw key)."),
    agent_timeout: float = typer.Option(180.0, help="Agent request timeout in seconds."),
    limit: Optional[int] = typer.Option(None, help="Maximum number of tasks to run."),
    output: Path = typer.Option(Path("runs"), help="Directory for JSONL and Markdown reports."),
    concurrency: int = typer.Option(1, help="Maximum number of tasks to run concurrently."),
    trials: int = typer.Option(1, help="Repeat each task N times for pass^k."),
    task: Optional[list[str]] = typer.Option(
        None,
        "--task",
        help="Run only these task ids (repeatable or comma-separated).",
    ),
    only_failed: Optional[Path] = typer.Option(
        None,
        "--only-failed",
        exists=True,
        dir_okay=False,
        help="Re-run only tasks that failed in this previous results.jsonl.",
    ),
    tier: Optional[str] = typer.Option(
        None,
        "--tier",
        help="Run only the named tier from the suite file (e.g. smoke).",
    ),
    use_judge: bool = typer.Option(
        False,
        "--judge",
        help="Add rubric judge metrics after the run (requires suite judge config).",
    ),
    judge_model: Optional[str] = typer.Option(
        None,
        help="Judge model for --judge (default: VERDICT_JUDGE_MODEL or VERDICT_LLM_MODEL).",
    ),
    judge_threshold: float = typer.Option(
        3.5,
        help="Pass threshold on the judge's 1-5 overall score.",
    ),
    dry_run: bool = typer.Option(
        False,
        help="Load tasks and print the first prompt without calling the agent.",
    ),
) -> None:
    """Run a declarative suite against an HTTP agent and write reports."""
    load_dotenv()

    try:
        suite_obj = DeclarativeSuite.from_file(suite_file)
    except (FileNotFoundError, json.JSONDecodeError, ValueError) as exc:
        raise typer.BadParameter(str(exc))

    selected_task_ids: list[str] | None = None
    if task:
        collected_ids: list[str] = []
        for value in task:
            collected_ids.extend(part.strip() for part in value.split(",") if part.strip())
        selected_task_ids = collected_ids or None

    failed_ids: set[str] | None = None
    if only_failed is not None:
        previous = load_results(only_failed)
        failed_ids = {result.task_id for result in previous if not result_passed(result)}
        if not failed_ids:
            typer.echo(f"No failed tasks in {only_failed}; nothing to re-run.")
            raise typer.Exit(code=0)
    try:
        suite_obj = suite_obj.select(
            task_ids=selected_task_ids,
            tier=tier,
            only_failed_ids=failed_ids,
        )
    except ValueError as exc:
        raise typer.BadParameter(str(exc))

    if dry_run:
        tasks = suite_obj.tasks(limit=limit)
        typer.echo(f"Loaded {len(tasks)} task(s) from suite '{suite_obj.name}'")
        if tasks:
            preview = tasks[0].input.get("prompt") or tasks[0].input.get("message") or ""
            typer.echo(str(preview)[:1500])
        return

    try:
        agent = HttpAgent(
            agent_url,
            api_key=api_key or os.getenv("VERDICT_AGENT_API_KEY"),
            auth_header=auth_header,
            auth_scheme=auth_scheme,
            stream=stream,
            timeout=agent_timeout,
        )
    except ValueError as exc:
        raise typer.BadParameter(str(exc))

    judge_client: RubricJudge | None = None
    if use_judge:
        judge_client = _rubric_judge(
            suite_obj,
            model=judge_model,
            threshold=judge_threshold,
        )

    async def _run_and_close() -> list[RunResult]:
        try:
            collected = await run_suite(
                suite_obj,
                agent,
                limit=limit,
                concurrency=concurrency,
                trials=trials,
            )
        finally:
            await agent.aclose()
        if judge_client is not None:
            await judge_results(collected, judge_client, concurrency=concurrency)
        return collected

    results = asyncio.run(_run_and_close())

    output.mkdir(parents=True, exist_ok=True)
    jsonl_path = write_jsonl(results, output / "results.jsonl")
    markdown_path = write_markdown(results, output / "report.md")
    html_path = write_html(results, output / "report.html")

    typer.echo(f"Wrote {jsonl_path}")
    typer.echo(f"Wrote {markdown_path}")
    typer.echo(f"Wrote {html_path}")
    typer.echo(markdown_path.read_text(encoding="utf-8"))


@app.command()
def report(
    input: Path = typer.Option(..., help="JSONL file written by `verdict run`."),
    output: Path = typer.Option(Path("runs"), help="Directory for the Markdown report."),
) -> None:
    """Regenerate Markdown and HTML reports from an existing JSONL run."""
    results = [
        RunResult.model_validate_json(line)
        for line in input.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]

    output.mkdir(parents=True, exist_ok=True)
    markdown_path = write_markdown(results, output / "report.md")
    html_path = write_html(results, output / "report.html")

    typer.echo(f"Wrote {markdown_path}")
    typer.echo(f"Wrote {html_path}")
    typer.echo(markdown_path.read_text(encoding="utf-8"))


@app.command()
def compare(
    baseline: Path = typer.Option(..., exists=True, dir_okay=False, help="Baseline JSONL."),
    candidate: Path = typer.Option(..., exists=True, dir_okay=False, help="Candidate JSONL."),
    output: Path = typer.Option(Path("runs/compare"), help="Directory for comparison reports."),
    baseline_label: Optional[str] = typer.Option(
        None,
        help="Display label for the baseline run (defaults to the file path).",
    ),
    candidate_label: Optional[str] = typer.Option(
        None,
        help="Display label for the candidate run (defaults to the file path).",
    ),
    fail_on_regression: bool = typer.Option(
        False,
        "--fail-on-regression",
        help="Exit with code 1 when any task regresses.",
    ),
) -> None:
    """Compare two runs and report metric and task-level changes."""
    baseline_results = load_results(baseline)
    candidate_results = load_results(candidate)

    report = compare_runs(
        baseline_results,
        candidate_results,
        baseline_label=baseline_label or str(baseline),
        candidate_label=candidate_label or str(candidate),
    )

    output.mkdir(parents=True, exist_ok=True)
    json_path = output / "compare.json"
    markdown_path = output / "compare.md"
    html_path = output / "compare.html"

    json_path.write_text(report.model_dump_json(indent=2), encoding="utf-8")
    write_compare_markdown(report, markdown_path)
    write_compare_html(
        report,
        html_path,
        baseline_results=baseline_results,
        candidate_results=candidate_results,
    )

    typer.echo(f"Wrote {json_path}")
    typer.echo(f"Wrote {markdown_path}")
    typer.echo(f"Wrote {html_path}")
    typer.echo(markdown_path.read_text(encoding="utf-8"))

    if fail_on_regression and report.regressions:
        raise typer.Exit(code=1)


@app.command()
def judge(
    input: Path = typer.Option(..., exists=True, dir_okay=False, help="JSONL file written by `verdict run`."),
    suite_file: Path = typer.Option(
        ...,
        "--suite-file",
        exists=True,
        dir_okay=False,
        help="Suite JSON file containing the judge rubric config.",
    ),
    output: Path = typer.Option(Path("runs/judged"), help="Directory for judged results and reports."),
    model: Optional[str] = typer.Option(
        None,
        help="Judge model (default: VERDICT_JUDGE_MODEL or VERDICT_LLM_MODEL).",
    ),
    threshold: float = typer.Option(
        3.5,
        help="Pass threshold on the judge's 1-5 overall score.",
    ),
    concurrency: int = typer.Option(2, help="Concurrent judge requests."),
) -> None:
    """Add rubric judge metrics to an existing run using the suite's rubric."""
    load_dotenv()
    try:
        suite_obj = DeclarativeSuite.from_file(suite_file)
    except (FileNotFoundError, json.JSONDecodeError, ValueError) as exc:
        raise typer.BadParameter(str(exc))
    judge_client = _rubric_judge(suite_obj, model=model, threshold=threshold)
    results = load_results(input)
    asyncio.run(judge_results(results, judge_client, concurrency=concurrency))

    output.mkdir(parents=True, exist_ok=True)
    jsonl_path = write_jsonl(results, output / "results.jsonl")
    markdown_path = write_markdown(results, output / "report.md")
    html_path = write_html(results, output / "report.html")

    typer.echo(f"Wrote {jsonl_path}")
    typer.echo(f"Wrote {markdown_path}")
    typer.echo(f"Wrote {html_path}")
    typer.echo(markdown_path.read_text(encoding="utf-8"))


@app.command()
def calibrate(
    labels: Path = typer.Option(
        ...,
        exists=True,
        dir_okay=False,
        help="Human labels JSON mapping task ids to 1-5 scores.",
    ),
    predictions: Path = typer.Option(
        ...,
        exists=True,
        dir_okay=False,
        help="JSONL file with judge metrics (from `verdict judge` or `run --judge`).",
    ),
    output: Optional[Path] = typer.Option(
        None,
        help="Directory for calibration.json and calibration.md.",
    ),
) -> None:
    """Compare LLM-judge scores against human labels."""
    results = load_results(predictions)
    loaded_labels = load_labels(labels)
    report = build_calibration(loaded_labels, results)
    markdown = format_calibration_markdown(report)

    if output is not None:
        output.mkdir(parents=True, exist_ok=True)
        json_path = output / "calibration.json"
        markdown_path = output / "calibration.md"
        json_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
        markdown_path.write_text(markdown, encoding="utf-8")
        typer.echo(f"Wrote {json_path}")
        typer.echo(f"Wrote {markdown_path}")

    typer.echo(markdown)


if __name__ == "__main__":
    app()
