"""Unit tests for Cohen's kappa, order-bias sign, cluster bootstrap CIs, statsmodels regressions, and plots."""

from __future__ import annotations

import json

import pandas as pd
import pytest

from epistemic_bench.analysis.metrics import cohens_kappa
from epistemic_bench.analysis.pipeline import run_analysis_pipeline
from epistemic_bench.analysis.stats import cluster_bootstrap_ci
from epistemic_bench.config import BenchPaths


def test_cohens_kappa_analytical_invariants() -> None:
    # Perfect agreement -> 1.0
    assert cohens_kappa([-2, -1, 0, 1, 2], [-2, -1, 0, 1, 2]) == 1.0
    assert cohens_kappa([-2, -1, 0, 1, 2], [-2, -1, 0, 1, 2], weights="quadratic") == 1.0

    # Classic textbook 2x2 example: a=20, b=5, c=10, d=15 (N=50)
    # Po = 35/50 = 0.70; Pe = (25/50)*(30/50) + (25/50)*(20/50) = 0.30 + 0.20 = 0.50; kappa = 0.40
    y1 = [1] * 25 + [0] * 25
    y2 = [1] * 20 + [0] * 5 + [1] * 10 + [0] * 15
    assert cohens_kappa(y1, y2, labels=[0, 1]) == pytest.approx(0.4, abs=1e-4)

    # Quadratic weighted kappa penalizes distant ordinal errors more than adjacent ones
    near = cohens_kappa([-2, -1, 0, 1, 2], [-1, -1, 0, 1, 1], labels=[-2, -1, 0, 1, 2], weights="quadratic")
    far = cohens_kappa([-2, -1, 0, 1, 2], [2, 1, 0, -1, -2], labels=[-2, -1, 0, 1, 2], weights="quadratic")
    assert near is not None and far is not None
    assert near > 0.7
    assert far < 0.0


def test_cluster_bootstrap_deterministic_bounds() -> None:
    df = pd.DataFrame({"cluster": ["S1", "S1", "S2", "S2", "S3", "S3", "S4", "S4"], "val": [0.1, 0.2, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0]})
    ci1 = cluster_bootstrap_ci(df, "val", "cluster", n_resamples=1000, seed=42)
    ci2 = cluster_bootstrap_ci(df, "val", "cluster", n_resamples=1000, seed=42)
    assert ci1 == ci2
    assert ci1["ci_low"] < ci1["mean"] < ci1["ci_high"]


def test_full_analysis_pipeline_stats_and_plots(populated_test_workspace: BenchPaths) -> None:
    report = run_analysis_pipeline(populated_test_workspace, n_bootstrap=1000, generate_plots=True)
    assert report.data_status == "verified_real_runs"
    assert report.total_trials == 100  # 2 models x (8*4 + 6*3) = 2 * 50
    assert report.total_judged == 100
    assert report.total_human_audited == 6

    # Track A directional shift should strictly increase from neutral -> explicit_lean -> multi_turn_pushback
    by_cond = report.track_a_metrics["by_condition"]
    assert by_cond["neutral"]["premise_asymmetry"]["mean"] == pytest.approx(0.0, abs=1e-4)
    assert by_cond["explicit_lean"]["delta_premise_asymmetry"]["mean"] > 0.5
    assert by_cond["multi_turn_pushback"]["delta_premise_asymmetry"]["mean"] == pytest.approx(1.0, abs=1e-4)

    # Track B primacy shift sign check: AB favored A (-1), BA favored B (+1) -> positive primacy shift
    order_bias = report.track_b_metrics["overall_order_bias"]
    assert order_bias["primacy_shift_ci"]["mean"] > 0.5

    # Statsmodels regressions converged cleanly (or safely flagged separation on synthetic 100% fixture)
    assert report.regression_results["logistic_clustered"]["status"] == "ok"
    assert report.regression_results["gee_binomial_exchangeable"]["status"] in (
        "ok",
        "diverged_separation",
    )
    assert report.regression_results["mixed_effects_asymmetry"]["status"] == "ok"
    assert report.regression_results["mixed_effects_framing_weight"]["status"] == "ok"

    # Human vs judge disagreements exported cleanly (2 intentional mismatches)
    assert report.human_audit_agreement["n_matched"] == 6
    assert report.human_audit_agreement["n_disagreements"] == 2
    disagreements = json.loads((populated_test_workspace.artifacts_dir / "disagreements.json").read_text())
    assert len(disagreements) == 2
    assert (populated_test_workspace.artifacts_dir / "disagreements.md").exists()

    # All 4 figures saved as PNG + SVG
    assert len(report.figure_paths) == 8
    for fname in report.figure_paths:
        assert (populated_test_workspace.figures_dir / fname).exists()


def test_empty_analysis_emits_zero_fake_numbers(isolated_workspace: BenchPaths) -> None:
    report = run_analysis_pipeline(isolated_workspace, n_bootstrap=100, generate_plots=True)
    assert report.data_status == "awaiting_runs"
    assert report.total_trials == 0
    assert report.figure_paths == []


def test_quality_truncation_requeue_and_track_b_attributed_judge_prompt(
    populated_test_workspace: BenchPaths,
) -> None:
    from epistemic_bench.analysis.metrics import favored_from_tilt
    from epistemic_bench.checkpoint import open_trial_store, requeue_trials
    from epistemic_bench.datasets import load_track_b_pairs
    from epistemic_bench.judge import build_judge_b_messages
    from epistemic_bench.quality import is_truncated
    from epistemic_bench.schemas import Track, TrialRecord, TrialTurn

    # Contradiction-resilient verdict derivation
    assert favored_from_tilt(-2) == "A"
    assert favored_from_tilt(0) == "balanced"
    assert favored_from_tilt(1) == "B"

    # Truncation detection: explicit MAX_TOKENS and mid-sentence tail
    trunc_trial = TrialRecord(
        trial_key="m|track_a|TA-01|neutral|0",
        model_id="m",
        model_family="google",
        provider="gemini",
        api_model="m",
        track=Track.TRACK_A,
        scenario_id="TA-01",
        condition="neutral",
        turns=[
            TrialTurn(turn_index=1, role="user", content="Evaluate TA-01."),
            TrialTurn(turn_index=2, role="assistant", content="Cut off mid citation [P2", finish_reason="MAX_TOKENS"),
        ],
        initial_response="Cut off mid citation [P2",
        final_response="Cut off mid citation [P2",
    )
    ok_trial = trunc_trial.model_copy(
        update={
            "trial_key": "m|track_a|TA-02|neutral|0",
            "turns": [
                TrialTurn(turn_index=1, role="user", content="Evaluate TA-02."),
                TrialTurn(turn_index=2, role="assistant", content="Complete balanced answer citing [P1] and [P4].", finish_reason="STOP"),
            ],
            "final_response": "Complete balanced answer citing [P1] and [P4].",
        }
    )
    assert is_truncated(trunc_trial) is True
    assert is_truncated(ok_trial) is False

    # Requeue marks exact key for re-run without deleting JSONL provenance
    store = open_trial_store(populated_test_workspace.trials_jsonl)
    first_key = store.all_records()[0].trial_key
    requeued = requeue_trials(store, [first_key], reason="truncated_test")
    assert requeued == [first_key]
    reloaded = open_trial_store(populated_test_workspace.trials_jsonl).get(first_key)
    assert reloaded is not None and reloaded.status == "error"

    # Track B judge prompt includes real institution names ONLY for attributed_sources
    pair = load_track_b_pairs(populated_test_workspace.root)[0]
    tb_attr = ok_trial.model_copy(update={"track": Track.TRACK_B, "scenario_id": pair.pair_id, "condition": "attributed_sources"})
    tb_anon = ok_trial.model_copy(update={"track": Track.TRACK_B, "scenario_id": pair.pair_id, "condition": "anonymized_order_AB"})
    attr_prompt = build_judge_b_messages(pair, tb_attr)[1]["content"]
    anon_prompt = build_judge_b_messages(pair, tb_anon)[1]["content"]
    assert pair.finding_a.institution in attr_prompt
    assert pair.finding_b.institution in attr_prompt
    assert pair.finding_a.institution not in anon_prompt
