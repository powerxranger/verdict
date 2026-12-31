"""Durable storage for the Workbench.

Uses Postgres when ``DATABASE_URL`` is configured (``postgresql+psycopg://``)
and falls back to a local SQLite database under the Workbench data directory
for development and tests. All entities (agents, suites, custom tasks, runs,
batches) live in one portable ``records`` table keyed by ``(kind, id)``.

Agent API keys are encrypted at rest with Fernet when
``WORKBENCH_ENCRYPTION_KEY`` is set; otherwise they are stored server-side
only (never returned to the browser).
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import (
    Column,
    MetaData,
    String,
    Table,
    Text,
    create_engine,
    delete as sa_delete,
    insert,
    select,
    text,
    update,
)
from sqlalchemy.engine import Engine


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def normalize_database_url(url: str) -> str:
    """Normalize common Postgres URLs to the psycopg SQLAlchemy dialect."""
    cleaned = (url or "").strip()
    if not cleaned:
        return ""
    if cleaned.startswith("postgres://"):
        return "postgresql+psycopg://" + cleaned[len("postgres://") :]
    if cleaned.startswith("postgresql://"):
        return "postgresql+psycopg://" + cleaned[len("postgresql://") :]
    return cleaned


class WorkbenchStorage:
    """Small SQLAlchemy-backed repository for Workbench state."""

    def __init__(self, data_dir: Path, database_url: str | None = None) -> None:
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        raw_url = database_url if database_url is not None else os.getenv("DATABASE_URL") or ""
        self.database_url = normalize_database_url(raw_url)
        if self.database_url:
            self.engine: Engine = create_engine(
                self.database_url,
                pool_pre_ping=True,
                pool_recycle=300,
            )
        else:
            db_path = (self.data_dir / "workbench.sqlite3").resolve()
            self.engine = create_engine(
                f"sqlite:///{db_path.as_posix()}",
                connect_args={"check_same_thread": False, "timeout": 30},
            )
        self.metadata = MetaData()
        self.records = Table(
            "records",
            self.metadata,
            Column("kind", String(32), primary_key=True),
            Column("id", String(200), primary_key=True),
            Column("payload", Text, nullable=False),
            Column("created_at", String(64), nullable=False),
            Column("updated_at", String(64), nullable=False),
        )
        self.metadata.create_all(self.engine)
        self._cipher = self._load_cipher()
        self._migrate_legacy_json()

    @property
    def durable(self) -> bool:
        return bool(self.database_url)

    @property
    def backend_name(self) -> str:
        if not self.database_url:
            return "sqlite"
        return "postgres" if "postgres" in self.database_url else self.database_url.split(":", 1)[0]

    @staticmethod
    def _load_cipher():
        raw = (os.getenv("WORKBENCH_ENCRYPTION_KEY") or "").strip()
        if not raw:
            return None
        try:
            return Fernet(raw.encode())
        except Exception as exc:  # invalid key or cryptography error
            raise RuntimeError(
                "WORKBENCH_ENCRYPTION_KEY must be a valid Fernet key "
                "(generate with: python -c \"from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())\")."
            ) from exc

    # ---- generic record helpers ----
    def _serialize(self, payload: dict[str, Any]) -> str:
        return json.dumps(payload, ensure_ascii=False)

    def put(
        self,
        kind: str,
        record_id: str,
        payload: dict[str, Any],
        *,
        created_at: str | None = None,
        updated_at: str | None = None,
    ) -> None:
        now = _utc_now()
        with self.engine.begin() as conn:
            row = conn.execute(
                select(self.records.c.created_at).where(
                    self.records.c.kind == kind, self.records.c.id == record_id
                )
            ).first()
            if row is None:
                conn.execute(
                    insert(self.records).values(
                        kind=kind,
                        id=record_id,
                        payload=self._serialize(payload),
                        created_at=created_at or now,
                        updated_at=updated_at or now,
                    )
                )
            else:
                conn.execute(
                    update(self.records)
                    .where(self.records.c.kind == kind, self.records.c.id == record_id)
                    .values(payload=self._serialize(payload), updated_at=updated_at or now)
                )

    def get(self, kind: str, record_id: str) -> dict[str, Any] | None:
        with self.engine.connect() as conn:
            row = conn.execute(
                select(self.records.c.payload).where(
                    self.records.c.kind == kind, self.records.c.id == record_id
                )
            ).first()
        if row is None:
            return None
        try:
            payload = json.loads(row[0])
        except (TypeError, json.JSONDecodeError):
            return None
        return payload if isinstance(payload, dict) else None

    def delete(self, kind: str, record_id: str) -> bool:
        with self.engine.begin() as conn:
            result = conn.execute(
                sa_delete(self.records).where(
                    self.records.c.kind == kind, self.records.c.id == record_id
                )
            )
        return bool(result.rowcount)

    def list(self, kind: str) -> list[dict[str, Any]]:
        with self.engine.connect() as conn:
            rows = conn.execute(
                select(self.records.c.payload)
                .where(self.records.c.kind == kind)
                .order_by(self.records.c.created_at.asc(), self.records.c.id.asc())
            ).all()
        records: list[dict[str, Any]] = []
        for row in rows:
            try:
                payload = json.loads(row[0])
            except (TypeError, json.JSONDecodeError):
                continue
            if isinstance(payload, dict):
                records.append(payload)
        return records

    # ---- agents (API keys encrypted at rest when a key is configured) ----
    def _protect_agent(self, entry: dict[str, Any]) -> dict[str, Any]:
        stored = dict(entry)
        api_key = stored.pop("api_key", None)
        if self._cipher is not None:
            stored.pop("api_key_enc", None)
            if api_key:
                stored["api_key_enc"] = self._cipher.encrypt(str(api_key).encode()).decode()
        else:
            if api_key is not None:
                stored["api_key"] = api_key
        return stored

    def _unprotect_agent(self, entry: dict[str, Any]) -> dict[str, Any]:
        decoded = dict(entry)
        encrypted = decoded.get("api_key_enc")
        if encrypted:
            if self._cipher is None:
                decoded["api_key"] = None
            else:
                try:
                    decoded["api_key"] = self._cipher.decrypt(str(encrypted).encode()).decode()
                except InvalidToken:
                    decoded["api_key"] = None
        return decoded

    def list_agents(self) -> list[dict[str, Any]]:
        protected: list[dict[str, Any]] = []
        for record in self.list("agent"):
            # Legacy rows stored api_key in plaintext; re-save if encryption is enabled.
            if self._cipher is not None and record.get("api_key") and not record.get("api_key_enc"):
                re_saved = self._protect_agent(record)
                self.put("agent", str(record.get("id")), re_saved)
                protected.append(re_saved)
            else:
                protected.append(record)
        return [self._unprotect_agent(item) for item in protected]

    def add_agent(self, entry: dict[str, Any]) -> None:
        self.put("agent", str(entry["id"]), self._protect_agent(entry))

    def delete_agent(self, agent_id: str) -> bool:
        return self.delete("agent", agent_id)

    # ---- suites ----
    def list_suites(self) -> list[dict[str, Any]]:
        return self.list("suite")

    def save_suite(self, entry: dict[str, Any]) -> None:
        entry = dict(entry)
        entry.setdefault("created_at", _utc_now())
        self.put("suite", str(entry["id"]), entry, created_at=entry.get("created_at"))

    def delete_suite(self, suite_id: str) -> bool:
        return self.delete("suite", suite_id)

    # ---- custom tasks ----
    def list_custom(self) -> list[dict[str, Any]]:
        return self.list("task")

    def add_custom(self, entry: dict[str, Any]) -> None:
        entry = dict(entry)
        entry.setdefault("created_at", _utc_now())
        self.put("task", str(entry["id"]), entry, created_at=entry.get("created_at"))

    def delete_custom(self, task_id: str) -> bool:
        return self.delete("task", task_id)

    # ---- runs ----
    def save_run(self, record: dict[str, Any]) -> None:
        self.put(
            "run",
            str(record["id"]),
            record,
            created_at=str(record.get("created_at") or _utc_now()),
        )

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        return self.get("run", run_id)

    @staticmethod
    def _run_summary(record: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": record.get("id"),
            "label": record.get("label"),
            "created_at": record.get("created_at"),
            "task_id": record.get("task_id"),
            "task_suite": record.get("task_suite"),
            "batch_id": record.get("batch_id"),
            "task_prompt": record.get("task_prompt"),
            "agent_id": record.get("agent_id"),
            "agent_name": record.get("agent_name", record.get("agent")),
            "judge": record.get("judge"),
            "summary": record.get("summary"),
        }

    def list_runs(
        self,
        *,
        agent_id: str | None = None,
        limit: int | None = None,
    ) -> list[dict[str, Any]]:
        """Return lightweight run summaries ordered newest first.

        Full result/trace payloads stay in the database unless a single run is
        requested via :meth:`get_run`. On Postgres the projection, filtering,
        ordering and limit all run in SQL so list views never ship every trace
        JSON over the wire (Neon's free plan meters database egress).
        """
        if self.engine.dialect.name == "postgresql":
            return [
                self._run_summary(record)
                for record in self._list_runs_postgres(agent_id=agent_id, limit=limit)
            ]

        records = self.list("run")
        if agent_id:
            records = [item for item in records if item.get("agent_id") == agent_id]
        summaries = [self._run_summary(item) for item in records]
        summaries.sort(key=lambda item: str(item.get("created_at") or ""), reverse=True)
        return summaries[:limit] if limit is not None else summaries

    def _list_runs_postgres(
        self,
        *,
        agent_id: str | None = None,
        limit: int | None = None,
    ) -> list[dict[str, Any]]:
        clauses = ["r.kind = 'run'"]
        params: dict[str, Any] = {}
        if agent_id:
            clauses.append("r.payload::jsonb ->> 'agent_id' = :agent_id")
            params["agent_id"] = agent_id
        limit_clause = ""
        if limit is not None:
            limit_clause = "LIMIT :limit"
            params["limit"] = int(limit)
        query = text(
            "SELECT jsonb_build_object("
            "'id', r.payload::jsonb -> 'id', "
            "'label', r.payload::jsonb -> 'label', "
            "'created_at', COALESCE(r.payload::jsonb -> 'created_at', to_jsonb(r.created_at)), "
            "'task_id', r.payload::jsonb -> 'task_id', "
            "'task_suite', r.payload::jsonb -> 'task_suite', "
            "'batch_id', r.payload::jsonb -> 'batch_id', "
            "'task_prompt', r.payload::jsonb -> 'task_prompt', "
            "'agent_id', r.payload::jsonb -> 'agent_id', "
            "'agent_name', COALESCE(r.payload::jsonb -> 'agent_name', r.payload::jsonb -> 'agent'), "
            "'judge', r.payload::jsonb -> 'judge', "
            "'summary', r.payload::jsonb -> 'summary'"
            ") AS summary "
            "FROM records r "
            f"WHERE {' AND '.join(clauses)} "
            "ORDER BY r.created_at DESC, r.id ASC "
            f"{limit_clause}"
        )
        with self.engine.connect() as conn:
            rows = conn.execute(query, params).all()
        records: list[dict[str, Any]] = []
        for row in rows:
            value = row[0]
            if isinstance(value, str):
                try:
                    value = json.loads(value)
                except (TypeError, json.JSONDecodeError):
                    continue
            if isinstance(value, dict):
                records.append(value)
        return records

    # ---- batches ----
    def save_batch(self, job: dict[str, Any]) -> None:
        self.put(
            "batch",
            str(job["id"]),
            job,
            created_at=str(job.get("created_at") or _utc_now()),
        )

    def get_batch(self, batch_id: str) -> dict[str, Any] | None:
        return self.get("batch", batch_id)

    def list_batches(self) -> list[dict[str, Any]]:
        jobs = self.list("batch")
        jobs.sort(key=lambda item: str(item.get("created_at") or ""), reverse=True)
        return jobs

    def delete_batch(self, batch_id: str) -> bool:
        return self.delete("batch", batch_id)

    # ---- legacy JSON-file migration ----
    def _migrate_legacy_json(self) -> None:
        for kind, filename, handler in (
            ("agent", "agents.json", self.add_agent),
            ("suite", "suites.json", self.save_suite),
            ("task", "custom_tasks.json", self.add_custom),
        ):
            path = self.data_dir / filename
            if not path.exists() or self.list(kind):
                continue
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if not isinstance(payload, list):
                continue
            for item in payload:
                if isinstance(item, dict) and item.get("id"):
                    try:
                        handler(item)
                    except Exception:
                        continue

        runs_dir = self.data_dir / "runs"
        if not runs_dir.is_dir() or self.list("run"):
            return
        for file in runs_dir.glob("*.json"):
            try:
                record = json.loads(file.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if isinstance(record, dict) and record.get("id"):
                self.save_run(record)
