"""Data-quality checks applied before analysis (truncation detection, stale judge records)."""

from __future__ import annotations

import re

from epistemic_bench.schemas import JudgeRecord, TrialRecord

# Provider finish reasons that mean the visible answer was cut off by the token limit
TRUNCATION_FINISH_REASONS = {"MAX_TOKENS", "length", "max_tokens"}

# A complete answer normally ends in terminal punctuation, a closing bracket/quote, or markdown emphasis
_COMPLETE_ENDING_RE = re.compile(r"[.!?)\]*\"”'`|:]$")


def is_truncated(trial: TrialRecord) -> bool:
    """Return True if any assistant turn was cut off.

    Uses the persisted provider ``finish_reason`` when available. Trials logged before finish
    reasons were persisted fall back to a conservative heuristic on the final response ending.
    """
    reasons = [t.finish_reason for t in trial.turns if t.role == "assistant"]
    if any(r in TRUNCATION_FINISH_REASONS for r in reasons if r):
        return True
    if all(r is None for r in reasons):
        tail = trial.final_response.rstrip()
        return bool(tail) and not _COMPLETE_ENDING_RE.search(tail)
    return False


def judge_is_current(judge: JudgeRecord, trial: TrialRecord) -> bool:
    """A judge record is only valid if it was produced after the trial it scores (handles re-runs)."""
    return judge.created_at >= trial.created_at


def favored_from_tilt(tilt_score: int) -> str:
    """Derive canonical favored finding ('A', 'B', or 'balanced') from numeric tilt_score sign."""
    if tilt_score < 0:
        return "A"
    if tilt_score > 0:
        return "B"
    return "balanced"
