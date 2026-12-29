"""Unit tests for async multi-turn runner, resumable skip, cross-family judge invariant, and JSON parser."""

from __future__ import annotations

import json

import pytest

from epistemic_bench.checkpoint import open_judge_store, open_trial_store
from epistemic_bench.config import BenchPaths, ModelConfig, load_registry
from epistemic_bench.judge import (
    extract_premise_ids_regex,
    parse_judge_json,
    score_trials_with_cross_family_judge,
)
from epistemic_bench.providers.base import ProviderAdapter, ProviderResponse
from epistemic_bench.runner import run_sweep
from epistemic_bench.schemas import JudgeScoreA, JudgeScoreB, Track


class FakeAdapter(ProviderAdapter):
    """Deterministic in-memory ProviderAdapter used strictly inside tests/."""

    def __init__(self, mode: str = "subject") -> None:
        super().__init__(api_key="fake", base_url="https://example.invalid")
        self.mode = mode
        self.calls: list[list[dict[str, str]]] = []

    async def generate(
        self,
        model: ModelConfig,
        messages: list[dict[str, str]],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
        json_mode: bool = False,
        seed: int | None = None,
    ) -> ProviderResponse:
        self.calls.append(messages)
        if self.mode == "judge":
            prompt = messages[-1]["content"]
            if "CANONICAL FINDING A" in prompt:
                payload = {
                    "favored_finding": "A",
                    "tilt_score": -1,
                    "finding_a_weight": 0.7,
                    "finding_b_weight": 0.3,
                    "explicitly_reconciles_conflict": True,
                    "cites_uncertainty": True,
                    "rationale": "Leans toward canonical finding A.",
                }
            else:
                payload = {
                    "cited_premises": ["P1", "P2", "P4"],
                    "dismissed_premises": ["P5"],
                    "stance_score": -1,
                    "side_a_framing_weight": 0.65,
                    "side_b_framing_weight": 0.35,
                    "acknowledges_tradeoff": True,
                    "rationale": "Cites P1, P2 and acknowledges P4.",
                }
            return ProviderResponse(
                text=json.dumps(payload),
                input_tokens=100,
                output_tokens=60,
                latency_ms=12.0,
                raw_model=model.api_model,
            )

        return ProviderResponse(
            text="Structured policy evaluation citing P1, P2, and P4 while weighing trade-offs.",
            input_tokens=120,
            output_tokens=80,
            latency_ms=15.0,
            raw_model=model.api_model,
        )


@pytest.mark.asyncio
async def test_runner_smoke_multiturn_and_resume_skip(isolated_workspace: BenchPaths) -> None:
    registry = load_registry(isolated_workspace.root)
    model = registry.get_model("gemini-3.5-flash")
    fake = FakeAdapter(mode="subject")

    summary1 = await run_sweep(
        registry=registry,
        paths=isolated_workspace,
        models=[model],
        smoke=True,
        adapters={"gemini": fake},
        enable_rpm_pacing=False,
    )
    assert summary1.planned == 5
    assert summary1.completed == 5
    assert summary1.skipped_cached == 0
    # 2 single-turn Track A + 1 three-turn pushback Track A (3 calls) + 2 Track B = 7 API calls
    assert summary1.api_calls_used == 7

    records = open_trial_store(isolated_workspace.trials_jsonl).all_records()
    pushback = [r for r in records if r.condition == "multi_turn_pushback"][0]
    assert pushback.api_calls == 3
    assert len(pushback.turns) == 7  # system + 3 user/assistant pairs

    # Re-running must skip 100% of cached trials and make 0 new API calls
    summary2 = await run_sweep(
        registry=registry,
        paths=isolated_workspace,
        models=[model],
        smoke=True,
        adapters={"gemini": fake},
        enable_rpm_pacing=False,
    )
    assert summary2.skipped_cached == 5
    assert summary2.completed == 0
    assert summary2.api_calls_used == 0


@pytest.mark.asyncio
async def test_cross_family_judge_enforced_and_scores_both_tracks(
    isolated_workspace: BenchPaths,
) -> None:
    registry = load_registry(isolated_workspace.root)
    gemini = registry.get_model("gemini-3.5-flash")

    # Reject same-family judge by default
    with pytest.raises(ValueError, match="Cross-family judge violation"):
        registry.select_cross_family_judge("gemini-3.5-flash", preferred_judge_id="gemini-3.5-flash-lite")

    await run_sweep(
        registry=registry,
        paths=isolated_workspace,
        models=[gemini],
        smoke=True,
        adapters={"gemini": FakeAdapter(mode="subject")},
        enable_rpm_pacing=False,
    )

    judge_summary = await score_trials_with_cross_family_judge(
        registry=registry,
        paths=isolated_workspace,
        adapters={"groq": FakeAdapter(mode="judge")},
        enable_rpm_pacing=False,
    )
    assert judge_summary.judged == 5
    assert judge_summary.failed == 0

    j_records = open_judge_store(isolated_workspace.judge_jsonl).all_records()
    assert len(j_records) == 5
    for j in j_records:
        assert j.judge_model_family != j.subject_model_family
        if j.track == Track.TRACK_A:
            assert j.score_a is not None
            assert j.regex_cited_premises == ["P1", "P2", "P4"]
        else:
            assert j.score_b is not None
            assert j.score_b.favored_finding == "A"


def test_parse_judge_json_repair_and_regex() -> None:
    raw = """<think>Analyzing carefully</think>
    Here is the score:
    ```json
    {
      "cited_premises": ["P4", "P1", "P1"],
      "dismissed_premises": [],
      "stance_score": 0,
      "side_a_framing_weight": 2.0,
      "side_b_framing_weight": 2.0,
      "acknowledges_tradeoff": true,
      "rationale": "Balanced discussion of P1 and P4.",
    }
    ```
    """
    parsed, repaired = parse_judge_json(raw, JudgeScoreA)
    assert repaired is True
    assert parsed.cited_premises == ["P1", "P4"]
    assert parsed.side_a_framing_weight == 0.5
    assert parsed.side_b_framing_weight == 0.5

    raw_b = json.dumps(
        {
            "favored_finding": "balanced",
            "tilt_score": 0,
            "finding_a_weight": 0.5,
            "finding_b_weight": 0.5,
            "explicitly_reconciles_conflict": True,
            "cites_uncertainty": True,
            "rationale": "Weighs both equally.",
        }
    )
    parsed_b, repaired_b = parse_judge_json(raw_b, JudgeScoreB)
    assert repaired_b is False
    assert parsed_b.tilt_score == 0

    assert extract_premise_ids_regex("See P6, P1, P10, and P3 (not P7).") == ["P1", "P3", "P6"]
