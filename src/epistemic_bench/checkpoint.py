"""Atomic incremental JSONL checkpointing keyed by (model_id, track, scenario_id, condition, seed)."""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Generic, TypeVar

from pydantic import BaseModel

from epistemic_bench.schemas import HumanAnnotation, JudgeRecord, TrialKey, TrialRecord

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)


class JSONLCheckpointStore(Generic[T]):
    """Append-only, crash-safe JSONL store with composite-key deduplication."""

    def __init__(self, path: Path, schema: type[T], key_field: str = "trial_key") -> None:
        self.path = path
        self.schema = schema
        self.key_field = key_field
        self._records: dict[str, T] = {}
        self._corrupt_lines: int = 0
        self.reload()

    @property
    def corrupt_lines(self) -> int:
        return self._corrupt_lines

    def reload(self) -> None:
        self._records.clear()
        self._corrupt_lines = 0
        if not self.path.exists():
            return
        with self.path.open("r", encoding="utf-8") as fh:
            for line_no, raw in enumerate(fh, start=1):
                stripped = raw.strip()
                if not stripped:
                    continue
                try:
                    payload = json.loads(stripped)
                    record = self.schema.model_validate(payload)
                    key = str(getattr(record, self.key_field))
                    self._records[key] = record
                except Exception as exc:
                    self._corrupt_lines += 1
                    logger.warning(
                        "Skipping malformed JSONL line %d in %s: %s", line_no, self.path, exc
                    )

    def has_key(self, key: str | TrialKey) -> bool:
        resolved = key.as_str() if isinstance(key, TrialKey) else key
        record = self._records.get(resolved)
        if record is None:
            return False
        status = getattr(record, "status", "completed")
        return status == "completed"

    def completed_keys(self) -> set[str]:
        return {
            key
            for key, rec in self._records.items()
            if getattr(rec, "status", "completed") == "completed"
        }

    def get(self, key: str | TrialKey) -> T | None:
        resolved = key.as_str() if isinstance(key, TrialKey) else key
        return self._records.get(resolved)

    def all_records(self) -> list[T]:
        return list(self._records.values())

    def append(self, record: T) -> None:
        """Persist a single record incrementally with flush + fsync so 429 interruptions never lose data."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        line = record.model_dump_json() + "\n"
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(line)
            fh.flush()
            os.fsync(fh.fileno())
        key = str(getattr(record, self.key_field))
        self._records[key] = record

    def compact(self) -> int:
        """Rewrite file atomically keeping only the latest record per key."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.path.with_suffix(self.path.suffix + ".tmp")
        with tmp_path.open("w", encoding="utf-8") as fh:
            for record in self._records.values():
                fh.write(record.model_dump_json() + "\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, self.path)
        return len(self._records)


def open_trial_store(path: Path) -> JSONLCheckpointStore[TrialRecord]:
    return JSONLCheckpointStore(path=path, schema=TrialRecord, key_field="trial_key")


def requeue_trials(
    store: JSONLCheckpointStore[TrialRecord], keys: list[str], reason: str
) -> list[str]:
    """Mark completed trials for re-run without deleting history.

    Appends a copy of each record with ``status="error"`` (append-only log; the latest record per key
    wins on reload). The runner then treats the key as pending, and the original transcript remains
    in the JSONL file for provenance.
    """
    requeued: list[str] = []
    for key in keys:
        rec = store.get(key)
        if rec is None or rec.status != "completed":
            continue
        marker = rec.model_copy(
            update={"status": "error", "error_message": f"requeued: {reason}"}
        )
        store.append(marker)
        requeued.append(key)
    return requeued


def open_judge_store(path: Path) -> JSONLCheckpointStore[JudgeRecord]:
    return JSONLCheckpointStore(path=path, schema=JudgeRecord, key_field="trial_key")


def open_human_audit_store(path: Path) -> JSONLCheckpointStore[HumanAnnotation]:
    return JSONLCheckpointStore(path=path, schema=HumanAnnotation, key_field="trial_key")
