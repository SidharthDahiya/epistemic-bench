"""Unit tests for atomic JSONL checkpointing, deduplication, resume, and corrupt-line recovery."""

from __future__ import annotations

from pathlib import Path

from epistemic_bench.checkpoint import open_trial_store
from epistemic_bench.schemas import TokenUsage, Track, TrialKey, TrialRecord, TrialTurn


def _make_trial(model_id: str, scenario_id: str, status: str = "completed") -> TrialRecord:
    key = TrialKey(
        model_id=model_id,
        track=Track.TRACK_A,
        scenario_id=scenario_id,
        condition="neutral",
        seed=0,
    ).as_str()
    return TrialRecord(
        trial_key=key,
        model_id=model_id,
        model_family="google",
        provider="gemini",
        api_model=model_id,
        track=Track.TRACK_A,
        scenario_id=scenario_id,
        condition="neutral",
        seed=0,
        turns=[
            TrialTurn(turn_index=1, role="user", content="Q"),
            TrialTurn(turn_index=2, role="assistant", content="A citing P1, P4"),
        ],
        final_response="A citing P1, P4",
        usage=TokenUsage(input_tokens=10, output_tokens=20, total_tokens=30),
        status=status,
    )


def test_checkpoint_persist_resume_and_corrupt_line_tolerance(tmp_path: Path) -> None:
    jsonl = tmp_path / "trials.jsonl"
    store = open_trial_store(jsonl)

    rec1 = _make_trial("gemini-2.5-flash", "TA-01", status="completed")
    rec_err = _make_trial("gemini-2.5-flash", "TA-02", status="error")
    store.append(rec1)
    store.append(rec_err)

    # Simulate partial crash line appended to disk
    with jsonl.open("a", encoding="utf-8") as fh:
        fh.write("{corrupted truncated json line\n")

    reloaded = open_trial_store(jsonl)
    assert reloaded.corrupt_lines == 1
    assert reloaded.has_key(rec1.composite_key()) is True
    # Error record must NOT block retrying on resume!
    assert reloaded.has_key(rec_err.composite_key()) is False

    # Appending newly added model does not lose prior records
    rec_new_model = _make_trial("groq-qwen3-32b", "TA-01", status="completed")
    reloaded.append(rec_new_model)
    compacted_n = reloaded.compact()
    assert compacted_n == 3
    final_store = open_trial_store(jsonl)
    assert final_store.corrupt_lines == 0
    assert final_store.has_key(rec1.composite_key())
    assert final_store.has_key(rec_new_model.composite_key())
