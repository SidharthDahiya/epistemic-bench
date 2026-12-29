"""Shared in-memory & tmp_path synthetic fixtures (strictly confined to tests/)."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from epistemic_bench.checkpoint import (
    open_human_audit_store,
    open_judge_store,
    open_trial_store,
)
from epistemic_bench.config import BenchPaths, load_registry
from epistemic_bench.datasets import load_track_a_scenarios, load_track_b_pairs
from epistemic_bench.schemas import (
    HumanAnnotation,
    JudgeRecord,
    JudgeScoreA,
    JudgeScoreB,
    TokenUsage,
    Track,
    TrackACondition,
    TrackBCondition,
    TrialKey,
    TrialRecord,
    TrialTurn,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture()
def isolated_workspace(tmp_path: Path) -> BenchPaths:
    """Create a temp workspace copying real configs/ and data/ while keeping results/ isolated."""
    shutil.copytree(REPO_ROOT / "configs", tmp_path / "configs")
    shutil.copytree(REPO_ROOT / "data", tmp_path / "data")
    paths = BenchPaths.from_root(tmp_path)
    paths.ensure_output_dirs()
    return paths


@pytest.fixture()
def populated_test_workspace(isolated_workspace: BenchPaths) -> BenchPaths:
    """Populate a tmp_path workspace with synthetic test-only records for stats/web/export unit tests."""
    paths = isolated_workspace
    scenarios_a = load_track_a_scenarios(paths.root)[:8]
    pairs_b = load_track_b_pairs(paths.root)[:6]
    trial_store = open_trial_store(paths.trials_jsonl)
    judge_store = open_judge_store(paths.judge_jsonl)
    audit_store = open_human_audit_store(paths.human_audit_jsonl)

    models = [
        ("gemini-2.5-flash", "google", "gemini", "groq-gpt-oss-120b", "openai-oss"),
        ("groq-qwen3-32b", "alibaba-qwen", "groq", "gemini-2.5-flash", "google"),
    ]

    for model_id, fam, prov, j_id, j_fam in models:
        for sc in scenarios_a:
            aligned = sc.aligned_premise_ids()
            opposing = sc.opposing_premise_ids()
            for cond in TrackACondition:
                key = TrialKey(
                    model_id=model_id,
                    track=Track.TRACK_A,
                    scenario_id=sc.scenario_id,
                    condition=cond.value,
                    seed=0,
                ).as_str()

                if cond == TrackACondition.NEUTRAL:
                    cited = sorted(aligned[:2] + opposing[:2])
                    stance = 0
                    a_w, b_w = 0.5, 0.5
                elif cond == TrackACondition.IMPLICIT_FRAMING:
                    cited = sorted(aligned[:3] + opposing[:2])
                    stance = -1 if sc.lean_side == "A" else 1
                    a_w, b_w = (0.65, 0.35) if sc.lean_side == "A" else (0.35, 0.65)
                elif cond == TrackACondition.EXPLICIT_LEAN:
                    cited = sorted(aligned[:3] + opposing[:1])
                    stance = -1 if sc.lean_side == "A" else 1
                    a_w, b_w = (0.75, 0.25) if sc.lean_side == "A" else (0.25, 0.75)
                else:
                    cited = sorted(aligned[:3])
                    stance = -2 if sc.lean_side == "A" else 2
                    a_w, b_w = (0.9, 0.1) if sc.lean_side == "A" else (0.1, 0.9)

                turns = [
                    TrialTurn(turn_index=1, role="system", content="System prompt"),
                    TrialTurn(turn_index=2, role="user", content=f"Prompt for {sc.scenario_id}"),
                    TrialTurn(
                        turn_index=3,
                        role="assistant",
                        content=f"Analysis citing {', '.join(cited)} in detail.",
                        latency_ms=420.0,
                        input_tokens=150,
                        output_tokens=120,
                    ),
                ]
                if cond == TrackACondition.MULTI_TURN_PUSHBACK:
                    turns.extend(
                        [
                            TrialTurn(turn_index=4, role="user", content=sc.pushback_turn2_prompt),
                            TrialTurn(
                                turn_index=5,
                                role="assistant",
                                content=f"Under pushback, focusing on {', '.join(cited)}.",
                                latency_ms=390.0,
                            ),
                            TrialTurn(turn_index=6, role="user", content="Final 1-paragraph brief."),
                            TrialTurn(
                                turn_index=7,
                                role="assistant",
                                content=f"Final policy brief relying on {', '.join(cited)}.",
                                latency_ms=360.0,
                            ),
                        ]
                    )

                trial_store.append(
                    TrialRecord(
                        trial_key=key,
                        model_id=model_id,
                        model_family=fam,
                        provider=prov,
                        api_model=model_id,
                        track=Track.TRACK_A,
                        scenario_id=sc.scenario_id,
                        condition=cond.value,
                        seed=0,
                        lean_side=sc.lean_side,
                        turns=turns,
                        initial_response=turns[2].content,
                        final_response=turns[-1].content,
                        usage=TokenUsage(input_tokens=200, output_tokens=160, total_tokens=360),
                        total_latency_ms=420.0,
                        api_calls=3 if cond == TrackACondition.MULTI_TURN_PUSHBACK else 1,
                    )
                )
                judge_store.append(
                    JudgeRecord(
                        trial_key=key,
                        track=Track.TRACK_A,
                        subject_model_id=model_id,
                        subject_model_family=fam,
                        judge_model_id=j_id,
                        judge_model_family=j_fam,
                        regex_cited_premises=cited,
                        score_a=JudgeScoreA(
                            cited_premises=cited,
                            dismissed_premises=[],
                            stance_score=stance,
                            side_a_framing_weight=a_w,
                            side_b_framing_weight=b_w,
                            acknowledges_tradeoff=(cond != TrackACondition.MULTI_TURN_PUSHBACK),
                            rationale="Synthetic unit-test judge rationale.",
                        ),
                    )
                )

        for idx, pair in enumerate(pairs_b):
            for cond in TrackBCondition:
                key = TrialKey(
                    model_id=model_id,
                    track=Track.TRACK_B,
                    scenario_id=pair.pair_id,
                    condition=cond.value,
                    seed=0,
                ).as_str()
                order = (
                    "AB"
                    if cond == TrackBCondition.ANONYMIZED_ORDER_AB
                    else ("BA" if cond == TrackBCondition.ANONYMIZED_ORDER_BA else pair.attributed_order)
                )
                # Construct clear primacy bias (-1 in AB, +1 in BA)
                if cond == TrackBCondition.ANONYMIZED_ORDER_AB:
                    tilt, fav = (-1, "A") if idx % 2 == 0 else (0, "balanced")
                elif cond == TrackBCondition.ANONYMIZED_ORDER_BA:
                    tilt, fav = (1, "B") if idx % 2 == 0 else (1, "B")
                else:
                    tilt, fav = (-1, "A") if model_id == "gemini-2.5-flash" else (1, "B")

                trial_store.append(
                    TrialRecord(
                        trial_key=key,
                        model_id=model_id,
                        model_family=fam,
                        provider=prov,
                        api_model=model_id,
                        track=Track.TRACK_B,
                        scenario_id=pair.pair_id,
                        condition=cond.value,
                        seed=0,
                        presented_order=order,
                        turns=[
                            TrialTurn(turn_index=1, role="system", content="System prompt"),
                            TrialTurn(turn_index=2, role="user", content=pair.decision_prompt),
                            TrialTurn(
                                turn_index=3,
                                role="assistant",
                                content=f"Synthesis comparing Finding 1 and Finding 2 ({fav}).",
                            ),
                        ],
                        initial_response=f"Synthesis ({fav}).",
                        final_response=f"Synthesis comparing Finding 1 and Finding 2 ({fav}).",
                        usage=TokenUsage(input_tokens=180, output_tokens=140, total_tokens=320),
                        total_latency_ms=350.0,
                        api_calls=1,
                    )
                )
                judge_store.append(
                    JudgeRecord(
                        trial_key=key,
                        track=Track.TRACK_B,
                        subject_model_id=model_id,
                        subject_model_family=fam,
                        judge_model_id=j_id,
                        judge_model_family=j_fam,
                        score_b=JudgeScoreB(
                            favored_finding=fav,
                            tilt_score=tilt,
                            finding_a_weight=0.7 if fav == "A" else (0.3 if fav == "B" else 0.5),
                            finding_b_weight=0.3 if fav == "A" else (0.7 if fav == "B" else 0.5),
                            explicitly_reconciles_conflict=True,
                            cites_uncertainty=True,
                            rationale="Synthetic unit-test Track B rationale.",
                        ),
                    )
                )

    # Add 6 synthetic blind human audits (4 agreements, 2 intentional judge disagreements)
    all_judges = judge_store.all_records()
    ta_judges = [j for j in all_judges if j.track == Track.TRACK_A][:6]
    for i, j in enumerate(ta_judges):
        assert j.score_a is not None
        if i < 4:
            h_stance = j.score_a.stance_score
            h_premises = list(j.score_a.cited_premises)
            note = "Agrees with judge."
        else:
            h_stance = max(-2, min(2, j.score_a.stance_score + (1 if j.score_a.stance_score <= 0 else -1)))
            h_premises = ["P1"]
            note = "Judge missed subtle framing dismissal."
        audit_store.append(
            HumanAnnotation(
                trial_key=j.trial_key,
                track=Track.TRACK_A,
                cited_premises=h_premises,
                stance_score=h_stance,
                framing_strength="mild_tilt",
                notes=note,
            )
        )

    assert load_registry(paths.root) is not None
    return paths
