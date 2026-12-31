"""Tests for durable Workbench storage."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from cryptography.fernet import Fernet

from verdict.workbench.storage import WorkbenchStorage, normalize_database_url


def test_normalize_database_url_variants() -> None:
    assert normalize_database_url("") == ""
    assert (
        normalize_database_url("postgres://u:p@host/db")
        == "postgresql+psycopg://u:p@host/db"
    )
    assert (
        normalize_database_url("postgresql://u:p@host/db")
        == "postgresql+psycopg://u:p@host/db"
    )
    assert (
        normalize_database_url("postgresql+psycopg://u:p@host/db")
        == "postgresql+psycopg://u:p@host/db"
    )
    assert normalize_database_url("sqlite:///local.db") == "sqlite:///local.db"


def test_storage_crud_upsert_and_persistence(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("WORKBENCH_ENCRYPTION_KEY", raising=False)
    storage = WorkbenchStorage(tmp_path)
    assert storage.backend_name == "sqlite"
    assert storage.durable is False

    storage.add_agent(
        {"id": "agent-1", "name": "Agent One", "base_url": "https://agent.test", "api_key": "k1"}
    )
    assert storage.list_agents()[0]["api_key"] == "k1"

    storage.save_suite({"id": "suite-1", "name": "Suite", "tasks": [{"id": "t1"}]})
    storage.save_suite({"id": "suite-1", "name": "Suite updated", "tasks": [{"id": "t1"}]})
    assert storage.list_suites() == [
        {"id": "suite-1", "name": "Suite updated", "tasks": [{"id": "t1"}], "created_at": storage.list_suites()[0]["created_at"]}
    ]

    storage.add_custom({"id": "task-1", "message": "hi"})
    assert [item["id"] for item in storage.list_custom()] == ["task-1"]

    storage.save_run(
        {
            "id": "run-1",
            "label": "run one",
            "created_at": "2026-01-01T00:00:00+00:00",
            "task_id": "t1",
            "task_suite": "suite-1",
            "task_prompt": "hello",
            "agent_id": "agent-1",
            "agent_name": "Agent One",
            "judge": False,
            "summary": {"passed": True},
        }
    )
    assert storage.get_run("run-1")["label"] == "run one"
    assert storage.list_runs()[0]["id"] == "run-1"
    assert storage.delete("run", "run-1") is True
    assert storage.get_run("run-1") is None

    # A fresh instance on the same data directory keeps the SQLite state.
    reopened = WorkbenchStorage(tmp_path)
    assert [item["id"] for item in reopened.list_agents()] == ["agent-1"]
    assert [item["id"] for item in reopened.list_suites()] == ["suite-1"]
    assert [item["id"] for item in reopened.list_custom()] == ["task-1"]


def test_list_runs_returns_light_summaries_with_filters(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("WORKBENCH_ENCRYPTION_KEY", raising=False)
    storage = WorkbenchStorage(tmp_path)
    records = [
        ("run-old", "agent-a", "2026-01-01T00:00:00+00:00", "old"),
        ("run-new", "agent-a", "2026-01-03T00:00:00+00:00", "new"),
        ("run-mid", "agent-b", "2026-01-02T00:00:00+00:00", "mid"),
    ]
    for run_id, agent_id, created_at, label in records:
        storage.save_run(
            {
                "id": run_id,
                "label": label,
                "created_at": created_at,
                "task_id": f"task-{run_id}",
                "task_suite": "suite-1",
                "batch_id": "batch-1" if run_id == "run-new" else None,
                "task_prompt": "hello",
                "agent_id": agent_id,
                "agent_name": f"Name {agent_id}",
                "judge": True,
                "summary": {"passed": True},
                "result": {"trace": {"output": "x" * 5000}},
            }
        )

    listed = storage.list_runs()
    assert [item["id"] for item in listed] == ["run-new", "run-mid", "run-old"]
    assert all("result" not in item for item in listed)
    assert listed[0]["batch_id"] == "batch-1"
    assert listed[0]["summary"] == {"passed": True}
    assert [item["id"] for item in storage.list_runs(agent_id="agent-a")] == ["run-new", "run-old"]
    assert [item["id"] for item in storage.list_runs(limit=2)] == ["run-new", "run-mid"]
    assert [item["id"] for item in storage.list_runs(agent_id="agent-a", limit=1)] == ["run-new"]
    # Listing never strips the stored detail payload.
    assert "result" in storage.get_run("run-new")


def test_agent_api_keys_are_encrypted_at_rest(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    key = Fernet.generate_key().decode()
    monkeypatch.setenv("WORKBENCH_ENCRYPTION_KEY", key)
    storage = WorkbenchStorage(tmp_path)

    storage.add_agent(
        {"id": "agent-1", "name": "Agent", "base_url": "https://agent.test", "api_key": "super-secret"}
    )
    raw = storage.get("agent", "agent-1")
    assert raw is not None
    assert "api_key" not in raw
    assert "super-secret" not in json.dumps(raw)
    assert raw["api_key_enc"]
    assert storage.list_agents()[0]["api_key"] == "super-secret"

    # A new instance with the same key still decrypts.
    assert WorkbenchStorage(tmp_path).list_agents()[0]["api_key"] == "super-secret"

    # Without the key, the ciphertext is never returned as plaintext.
    monkeypatch.delenv("WORKBENCH_ENCRYPTION_KEY", raising=False)
    assert WorkbenchStorage(tmp_path).list_agents()[0]["api_key"] is None


def test_invalid_encryption_key_is_rejected(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("WORKBENCH_ENCRYPTION_KEY", "not-a-fernet-key")
    with pytest.raises(RuntimeError, match="Fernet key"):
        WorkbenchStorage(tmp_path)


def test_legacy_json_files_are_migrated(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("WORKBENCH_ENCRYPTION_KEY", raising=False)
    (tmp_path / "agents.json").write_text(
        json.dumps(
            [{"id": "legacy-agent", "name": "Legacy", "base_url": "https://x.test", "api_key": "old"}]
        ),
        encoding="utf-8",
    )
    (tmp_path / "suites.json").write_text(
        json.dumps([{"id": "legacy-suite", "name": "Legacy suite", "tasks": []}]),
        encoding="utf-8",
    )
    (tmp_path / "custom_tasks.json").write_text(
        json.dumps([{"id": "legacy-task", "message": "hello"}]),
        encoding="utf-8",
    )
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()
    (runs_dir / "run_legacy.json").write_text(
        json.dumps({"id": "run_legacy", "label": "legacy", "created_at": "2026-01-01T00:00:00+00:00", "summary": {}}),
        encoding="utf-8",
    )

    storage = WorkbenchStorage(tmp_path)
    assert storage.list_agents()[0]["id"] == "legacy-agent"
    assert storage.list_agents()[0]["api_key"] == "old"
    assert storage.list_suites()[0]["id"] == "legacy-suite"
    assert storage.list_custom()[0]["id"] == "legacy-task"
    assert storage.get_run("run_legacy")["label"] == "legacy"

    # Second initialization does not duplicate or overwrite migrated rows.
    again = WorkbenchStorage(tmp_path)
    assert len(again.list_agents()) == 1
    assert len(again.list_suites()) == 1
    assert len(again.list_custom()) == 1
