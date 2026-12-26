"""Command-line interface for Verdict."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Callable, Optional

import typer
from dotenv import load_dotenv

from verdict.agents.echo import EchoAgent
from verdict.agents.llm import OpenAICompatibleAgent
from verdict.agents.roamly import RoamlyAgent
from verdict.calibration import (
    build_calibration,
    format_calibration_markdown,
    load_labels,
)
from verdict.compare import compare_runs, load_results, write_compare_markdown
from verdict.html_report import write_compare_html, write_html
from verdict.judge import PlanJudge, judge_results
from verdict.metrics import result_passed
from verdict.report import write_jsonl, write_markdown
from verdict.runner import run_suite
from verdict.schemas import RunResult, Suite
from verdict.suites.echo import EchoSuite
from verdict.suites.natural_plan import NaturalPlanSuite
from verdict.suites.roamly import RoamlySuite

app = typer.Typer(
    help="Verdict: a lightweight, local-first evaluation harness for LLM agents.",
    add_completion=False,
)


@app.callback()
def _main() -> None:
    """Verdict command-line interface."""


@app.command()
def run(
    suite: str = typer.Option("echo", help="Suite to run: echo, natural_plan, or roamly."),
    limit: Optional[int] = typer.Option(None, help="Maximum number of tasks to run."),
    output: Path = typer.Option(Path("runs"), help="Directory for JSONL and Markdown reports."),
    data_dir: Optional[Path] = typer.Option(
        None,
        help="Dataset directory for benchmark suites.",
    ),
    subset: str = typer.Option(
        "meeting",
        help="Natural Plan subset: meeting or calendar.",
    ),
    prompt_field: str = typer.Option(
        "prompt_5shot",
        help="Natural Plan prompt field: prompt_0shot or prompt_5shot.",
    ),
    stratify: bool = typer.Option(
        False,
        help="Sample evenly across num_people/num_days groups.",
    ),
    model: Optional[str] = typer.Option(None, help="Override the LLM model."),
    max_tokens: int = typer.Option(1024, help="Maximum output tokens per task."),
    temperature: float = typer.Option(0.0, help="Sampling temperature."),
    concurrency: int = typer.Option(1, help="Maximum number of tasks to run concurrently."),
    trials: int = typer.Option(1, help="Repeat each task N times for pass^k."),
    roamly_url: Optional[str] = typer.Option(
        None,
        help="Roamly backend base URL (default: ROAMLY_API_BASE_URL or the live demo).",
    ),
    roamly_timeout: float = typer.Option(
        240.0,
        help="Per-request timeout in seconds for the roamly agent.",
    ),
    roamly_tasks: Optional[Path] = typer.Option(
        None,
        help="Task file for the roamly suite (default: data/roamly/tasks.json).",
    ),
    task: Optional[list[str]] = typer.Option(
        None,
        "--task",
        help="Run only these roamly task ids (repeatable or comma-separated).",
    ),
    only_failed: Optional[Path] = typer.Option(
        None,
        "--only-failed",
        exists=True,
        dir_okay=False,
        help="Re-run only roamly tasks that failed in this previous results.jsonl.",
    ),
    smoke: bool = typer.Option(
        False,
        "--smoke",
        help="Run only the smoke tier of the roamly suite (4 representative tasks).",
    ),
    use_judge: bool = typer.Option(
        False,
        "--judge",
        help="Add LLM-as-judge plan quality metrics after the run (roamly suite).",
    ),
    judge_model: Optional[str] = typer.Option(
        None,
        help="Judge model for --judge (default: VERDICT_JUDGE_MODEL or VERDICT_LLM_MODEL).",
    ),
    judge_threshold: float = typer.Option(
        3.5,
        help="Pass threshold on the judge's 1-5 overall plan quality score.",
    ),
    dry_run: bool = typer.Option(
        False,
        help="Load tasks and print the first prompt without calling the LLM.",
    ),
) -> None:
    """Run an evaluation suite and write reports."""
    load_dotenv()

    selected_task_ids: list[str] | None = None
    if task:
        collected_ids: list[str] = []
        for value in task:
            collected_ids.extend(
                part.strip() for part in value.split(",") if part.strip()
            )
        selected_task_ids = collected_ids or None

    if suite != "roamly" and (
        selected_task_ids or only_failed is not None or smoke
    ):
        raise typer.BadParameter(
            "--task, --only-failed, and --smoke are only supported by the roamly suite."
        )

    agent_factory: Callable[[], object]

    if suite == "echo":
        suite_obj = EchoSuite()
        agent_factory = EchoAgent
    elif suite == "natural_plan":
        suite_obj = NaturalPlanSuite(
            data_dir=data_dir,
            subset=subset,
            prompt_field=prompt_field,
            stratify=stratify,
        )
        agent_factory = lambda: OpenAICompatibleAgent(
            model=model,
            max_tokens=max_tokens,
            temperature=temperature,
        )
    elif suite == "roamly":
        failed_ids: set[str] | None = None
        if only_failed is not None:
            previous = load_results(only_failed)
            failed_ids = {
                result.task_id for result in previous if not result_passed(result)
            }
            if not failed_ids:
                typer.echo(f"No failed tasks in {only_failed}; nothing to re-run.")
                raise typer.Exit(code=0)
        try:
            suite_obj = RoamlySuite(
                data_path=roamly_tasks,
                task_ids=selected_task_ids,
                only_failed_ids=failed_ids,
                tier="smoke" if smoke else None,
            )
        except ValueError as exc:
            raise typer.BadParameter(str(exc))
        agent_factory = lambda: RoamlyAgent(
            base_url=roamly_url,
            timeout=roamly_timeout,
        )
    else:
        raise typer.BadParameter(f"Unknown suite: {suite}")

    if dry_run:
        tasks = suite_obj.tasks(limit=limit)
        typer.echo(f"Loaded {len(tasks)} task(s) from suite '{suite_obj.name}'")
        if tasks:
            preview = tasks[0].input.get("prompt") or tasks[0].input.get("message") or ""
            typer.echo(str(preview)[:1500])
        return

    judge_client: PlanJudge | None = None
    if use_judge:
        try:
            judge_client = PlanJudge(model=judge_model, threshold=judge_threshold)
        except RuntimeError as exc:
            raise typer.BadParameter(str(exc))

    agent = agent_factory()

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
            close = getattr(agent, "aclose", None)
            if close is not None:
                await close()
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
    output: Path = typer.Option(Path("runs/judged"), help="Directory for judged results and reports."),
    model: Optional[str] = typer.Option(
        None,
        help="Judge model (default: VERDICT_JUDGE_MODEL or VERDICT_LLM_MODEL).",
    ),
    threshold: float = typer.Option(
        3.5,
        help="Pass threshold on the judge's 1-5 overall plan quality score.",
    ),
    concurrency: int = typer.Option(2, help="Concurrent judge requests."),
) -> None:
    """Add LLM-as-judge plan quality metrics to an existing run."""
    load_dotenv()

    results = load_results(input)
    try:
        judge_client = PlanJudge(model=model, threshold=threshold)
    except RuntimeError as exc:
        raise typer.BadParameter(str(exc))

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
