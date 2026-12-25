"""Tests for the core harness using the deterministic echo suite."""

from __future__ import annotations

import asyncio
from pathlib import Path

from verdict.agents.echo import EchoAgent
from verdict.report import summarize, write_jsonl, write_markdown
from verdict.runner import run_suite
from verdict.suites.echo import EchoSuite


def test_echo_suite_passes() -> None:
    results = asyncio.run(run_suite(EchoSuite(), EchoAgent()))

    assert len(results) == 2
    for result in results:
        assert result.metrics
        assert all(metric.passed for metric in result.metrics)


def test_limit_is_applied() -> None:
    results = asyncio.run(run_suite(EchoSuite(), EchoAgent(), limit=1))
    assert len(results) == 1


def test_report_writes_files(tmp_path: Path) -> None:
    results = asyncio.run(run_suite(EchoSuite(), EchoAgent()))

    jsonl_path = write_jsonl(results, tmp_path / "results.jsonl")
    markdown_path = write_markdown(results, tmp_path / "report.md")

    assert jsonl_path.exists()
    assert markdown_path.exists()
    assert "exact_match" in markdown_path.read_text(encoding="utf-8")


def test_summarize_pass_rate() -> None:
    results = asyncio.run(run_suite(EchoSuite(), EchoAgent()))

    summary = summarize(results)
    assert summary["exact_match"]["pass_rate"] == 1.0
    assert summary["exact_match"]["count"] == 2
