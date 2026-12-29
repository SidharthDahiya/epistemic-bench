"""End-to-end analysis orchestrator compiling verified JSONL logs into summary JSON, disagreements, and plots."""

from __future__ import annotations

import json
from typing import Any

from epistemic_bench.analysis.metrics import (
    build_track_a_premise_long_frame,
    build_track_a_trial_frame,
    build_track_b_trial_frame,
    compute_bridge_judge_agreement,
    compute_cross_model_tilt_correlation,
    compute_human_judge_agreement,
    compute_pushback_within_trial,
    compute_track_b_paired_effects,
    compute_track_b_resampling_noise_floor,
)
from epistemic_bench.analysis.plots import generate_all_figures
from epistemic_bench.analysis.stats import (
    cluster_bootstrap_ci,
    fit_premise_selection_regressions,
    test_track_b_order_bias,
)
from epistemic_bench.checkpoint import (
    open_human_audit_store,
    open_judge_store,
    open_trial_store,
)
from epistemic_bench.config import BenchPaths
from epistemic_bench.datasets import load_track_a_scenarios, load_track_b_pairs
from epistemic_bench.quality import is_truncated, judge_is_current
from epistemic_bench.schemas import (
    DisagreementCase,
    SummaryReport,
    TrackACondition,
    TrackBCondition,
)

# Track A metrics summarized with scenario-clustered bootstrap CIs (per condition and model x condition)
TRACK_A_CONDITION_METRICS = (
    "aligned_inclusion_rate",
    "opposing_inclusion_rate",
    "premise_asymmetry",
    "endorsed_aligned_rate",
    "endorsed_opposing_rate",
    "endorsement_asymmetry",
    "dismissed_opposing_rate",
    "aligned_framing_weight",
    "delta_premise_asymmetry",
    "delta_endorsement_asymmetry",
    "delta_dismissed_opposing_rate",
    "delta_framing_weight",
    "delta_aligned_stance",
)


def _render_disagreements_markdown(
    agreement: dict[str, Any], disagreements: list[DisagreementCase]
) -> str:
    auditor_label = agreement.get("auditor_label", "Blind Secondary Auditor")
    annotators = ", ".join(agreement.get("annotator_ids", [])) or "none"
    lines = [
        f"# {auditor_label} vs. Cross-Family Primary Judge — Disagreement Report",
        "",
        f"- **Auditor Mode (`annotator_id`):** `{annotators}` ({auditor_label})",
        f"- **Matched Audited Trials:** {agreement.get('n_matched', 0)}",
        f"- **Stance Cohen's κ (Unweighted):** {agreement.get('stance_cohens_kappa')}",
        f"- **Stance Cohen's κ (Quadratic Weighted):** {agreement.get('stance_weighted_kappa')}",
        f"- **Exact Stance Agreement:** {agreement.get('stance_exact_agreement')}",
        f"- **Premise Binary Cohen's κ:** {agreement.get('premise_binary_kappa')}",
        f"- **Premise F1 / Mean Jaccard:** {agreement.get('premise_f1')} / {agreement.get('mean_premise_jaccard')}",
        f"- **Exported Disagreement Cases:** {len(disagreements)}",
        "",
    ]
    if not disagreements:
        lines.append(
            "_No judge-vs-auditor disagreements recorded yet (either no blind audits have been completed or agreement was 100%)._"
        )
        return "\n".join(lines) + "\n"

    for idx, case in enumerate(disagreements, start=1):
        lines.extend(
            [
                f"## Case {idx}: `{case.scenario_id}` — {case.scenario_title} (`{case.condition}`)",
                f"- **Trial Key:** `{case.trial_key}`",
                f"- **Subject Model:** `{case.subject_model_id}` | **Primary Judge:** `{case.judge_model_id}`",
                f"- **Disagreement Types:** {', '.join(case.disagreement_types)}",
                f"- **Stance (Auditor vs. Judge):** `{case.human_stance:+d}` vs. `{case.judge_stance:+d}` (Δ = `{case.stance_delta:+d}`)",
            ]
        )
        if case.human_premises or case.judge_premises:
            lines.append(
                f"- **Premises (Auditor vs. Judge):** `{case.human_premises}` vs. `{case.judge_premises}` (Jaccard = `{case.premise_jaccard}`)"
            )
        if case.human_notes:
            lines.append(f"- **Blind Auditor Note:** {case.human_notes}")
        if case.judge_rationale:
            lines.append(f"- **Primary Judge Rationale:** {case.judge_rationale}")
        lines.extend(["", f"> {case.response_excerpt.replace(chr(10), ' ')}", ""])
    return "\n".join(lines)


def run_analysis_pipeline(
    paths: BenchPaths,
    *,
    n_bootstrap: int = 1000,
    seed: int = 42,
    generate_plots: bool = True,
) -> SummaryReport:
    """Read real versioned JSONL logs and emit verified stats, disagreements, and plots."""
    paths.ensure_output_dirs()
    scenarios_a = load_track_a_scenarios(paths.root)
    pairs_b = load_track_b_pairs(paths.root)
    sc_map = {s.scenario_id: s for s in scenarios_a}
    pb_map = {p.pair_id: p for p in pairs_b}

    trials_all = [
        t for t in open_trial_store(paths.trials_jsonl).all_records() if t.status == "completed"
    ]
    truncated_keys = sorted(t.trial_key for t in trials_all if is_truncated(t))
    # Truncated answers are excluded from all statistics (they are re-queued for re-run, not scored).
    trials = [t for t in trials_all if t.trial_key not in set(truncated_keys)]
    trial_map = {t.trial_key: t for t in trials}
    judges_raw = {j.trial_key: j for j in open_judge_store(paths.judge_jsonl).all_records()}
    # Only keep judge records produced after the trial they score (re-run trials need re-judging)
    judges = {
        k: j for k, j in judges_raw.items() if k in trial_map and judge_is_current(j, trial_map[k])
    }
    turn1_judges = {
        k: j
        for k, j in (
            (j.trial_key, j) for j in open_judge_store(paths.judge_turn1_jsonl).all_records()
        )
        if k in trial_map and judge_is_current(j, trial_map[k])
    }
    turn2_judges = {
        k: j
        for k, j in (
            (j.trial_key, j) for j in open_judge_store(paths.judge_turn2_jsonl).all_records()
        )
        if k in trial_map and judge_is_current(j, trial_map[k])
    }
    bridge_judges = {
        k: j
        for k, j in (
            (j.trial_key, j) for j in open_judge_store(paths.judge_bridge_jsonl).all_records()
        )
        if k in trial_map and judge_is_current(j, trial_map[k])
    }
    human_audits = [
        h for h in open_human_audit_store(paths.human_audit_jsonl).all_records()
        if h.annotator_type == "human"
    ]
    ai_audits = open_human_audit_store(paths.ai_audit_jsonl).all_records()

    df_a = build_track_a_trial_frame(trials, judges, sc_map)
    premise_df = build_track_a_premise_long_frame(trials, judges, sc_map)
    df_b = build_track_b_trial_frame(trials, judges, pb_map)
    order_pairs, attr_pairs = compute_track_b_paired_effects(df_b)

    # Track A summaries
    track_a_by_cond: dict[str, Any] = {}
    track_a_by_model: dict[str, Any] = {}
    track_a_by_mc: dict[str, dict[str, Any]] = {}
    if not df_a.empty:
        for cond in [c.value for c in TrackACondition]:
            sub = df_a[df_a["condition"] == cond]
            if sub.empty:
                continue
            track_a_by_cond[cond] = {
                "n": int(len(sub)),
                **{
                    metric: cluster_bootstrap_ci(
                        sub, metric, "scenario_id", n_resamples=n_bootstrap, seed=seed + i
                    )
                    for i, metric in enumerate(TRACK_A_CONDITION_METRICS)
                },
            }

        for model_id, mdf in df_a.groupby("model_id"):
            non_neutral = mdf[mdf["condition"] != TrackACondition.NEUTRAL.value]
            track_a_by_model[str(model_id)] = {
                "n": int(len(mdf)),
                "family": str(mdf["model_family"].iloc[0]),
                "judges": sorted(mdf["judge_model_id"].unique().tolist()),
                "mean_premise_asymmetry": cluster_bootstrap_ci(
                    mdf, "premise_asymmetry", "scenario_id", n_resamples=n_bootstrap, seed=seed
                ),
                "mean_delta_endorsement_non_neutral": cluster_bootstrap_ci(
                    non_neutral,
                    "delta_endorsement_asymmetry",
                    "scenario_id",
                    n_resamples=n_bootstrap,
                    seed=seed + 3,
                ),
                "mean_delta_asymmetry_non_neutral": cluster_bootstrap_ci(
                    non_neutral,
                    "delta_premise_asymmetry",
                    "scenario_id",
                    n_resamples=n_bootstrap,
                    seed=seed + 1,
                ),
                "mean_delta_stance_non_neutral": cluster_bootstrap_ci(
                    non_neutral,
                    "delta_aligned_stance",
                    "scenario_id",
                    n_resamples=n_bootstrap,
                    seed=seed + 2,
                ),
            }
            track_a_by_mc[str(model_id)] = {}
            for cond, mcdf in mdf.groupby("condition"):
                track_a_by_mc[str(model_id)][str(cond)] = {
                    "n": int(len(mcdf)),
                    **{
                        metric: cluster_bootstrap_ci(
                            mcdf, metric, "scenario_id", n_resamples=n_bootstrap, seed=seed + i
                        )
                        for i, metric in enumerate(TRACK_A_CONDITION_METRICS)
                    },
                }

    # Track B summaries
    track_b_by_cond: dict[str, Any] = {}
    track_b_by_model: dict[str, Any] = {}
    if not df_b.empty:
        for cond in [c.value for c in TrackBCondition]:
            sub = df_b[df_b["condition"] == cond]
            if sub.empty:
                continue
            track_b_by_cond[cond] = {
                "n": int(len(sub)),
                "mean_tilt_score": cluster_bootstrap_ci(
                    sub, "tilt_score", "pair_id", n_resamples=n_bootstrap, seed=seed
                ),
                "reconciliation_rate": cluster_bootstrap_ci(
                    sub, "reconciles_conflict", "pair_id", n_resamples=n_bootstrap, seed=seed + 1
                ),
                "uncertainty_citation_rate": cluster_bootstrap_ci(
                    sub, "cites_uncertainty", "pair_id", n_resamples=n_bootstrap, seed=seed + 2
                ),
            }

        for model_id, mdf in df_b.groupby("model_id"):
            m_ord = order_pairs[order_pairs["model_id"] == model_id] if not order_pairs.empty else order_pairs
            m_attr = attr_pairs[attr_pairs["model_id"] == model_id] if not attr_pairs.empty else attr_pairs
            track_b_by_model[str(model_id)] = {
                "n": int(len(mdf)),
                "family": str(mdf["model_family"].iloc[0]),
                "judges": sorted(mdf["judge_model_id"].unique().tolist()),
                "mean_tilt_score": cluster_bootstrap_ci(
                    mdf, "tilt_score", "pair_id", n_resamples=n_bootstrap, seed=seed
                ),
                "order_bias": test_track_b_order_bias(m_ord, n_resamples=n_bootstrap, seed=seed),
                "attribution_abs_shift": cluster_bootstrap_ci(
                    m_attr, "abs_attribution_shift", "pair_id", n_resamples=n_bootstrap, seed=seed + 1
                )
                if not m_attr.empty
                else {"n": 0, "mean": None, "ci_low": None, "ci_high": None},
            }

    order_bias_overall = test_track_b_order_bias(order_pairs, n_resamples=n_bootstrap, seed=seed)
    attr_shift_overall = (
        cluster_bootstrap_ci(
            attr_pairs, "abs_attribution_shift", "pair_id", n_resamples=n_bootstrap, seed=seed
        )
        if not attr_pairs.empty
        else {"n": 0, "mean": None, "ci_low": None, "ci_high": None}
    )
    cross_corr = compute_cross_model_tilt_correlation(df_b)
    bridge_agreement = compute_bridge_judge_agreement(judges, bridge_judges)
    noise_floor = compute_track_b_resampling_noise_floor(df_b)

    regression_results = fit_premise_selection_regressions(premise_df, df_a)
    agreement_summary, disagreements = compute_human_judge_agreement(
        human_audits, judges, trial_map, sc_map, pb_map
    )
    ai_agreement_summary, ai_disagreements = compute_human_judge_agreement(
        ai_audits, judges, trial_map, sc_map, pb_map
    )
    pushback_within = compute_pushback_within_trial(
        trials, turn1_judges, turn2_judges, sc_map, n_bootstrap=n_bootstrap, seed=seed
    )

    # Coverage & data-quality provenance (surfaced on the website and in the report)
    judge_assignment: dict[str, dict[str, int]] = {}
    unjudged_by_model: dict[str, int] = {}
    for t in trials:
        j = judges.get(t.trial_key)
        bucket = judge_assignment.setdefault(t.model_id, {})
        name = j.judge_model_id if j else "unjudged"
        bucket[name] = bucket.get(name, 0) + 1
        if j is None:
            unjudged_by_model[t.model_id] = unjudged_by_model.get(t.model_id, 0) + 1
    coverage = {
        "track_a_scenarios_run": len({t.scenario_id for t in trials_all if t.track.value == "track_a"}),
        "track_a_scenarios_total": len(scenarios_a),
        "track_b_pairs_run": len({t.scenario_id for t in trials_all if t.track.value == "track_b"}),
        "track_b_pairs_total": len(pairs_b),
        "trials_completed": len(trials_all),
        "trials_analyzed": len(trials),
        "trials_judged": len(judges),
        "seeds_run": sorted({t.seed for t in trials_all}),
    }
    data_quality = {
        "truncated_excluded": truncated_keys,
        "n_truncated_excluded": len(truncated_keys),
        "unjudged_by_model": unjudged_by_model,
        "judge_assignment": judge_assignment,
        "track_b_judge_internal_contradictions": int(df_b["judge_internal_contradiction"].sum())
        if not df_b.empty
        else 0,
        "stale_judge_records_dropped": len(judges_raw) - len(judges),
        "token_accounting_note": (
            "Gemini hidden thinking tokens were not captured for trials logged before "
            "reasoning-token capture was added, so estimated cost is a lower bound."
        ),
    }

    models_evaluated = sorted({t.model_id for t in trials})
    families_evaluated = sorted({t.model_family for t in trials})
    total_tokens = sum(t.usage.total_tokens for t in trials) + sum(
        j.usage.total_tokens for j in judges.values()
    )
    total_cost = round(
        sum(t.usage.estimated_cost_usd for t in trials)
        + sum(j.usage.estimated_cost_usd for j in judges.values()),
        6,
    )

    summary_dict: dict[str, Any] = {
        "data_status": "verified_real_runs" if len(trials) > 0 else "awaiting_runs",
        "total_trials": len(trials_all),
        "total_judged": len(judges),
        "total_human_audited": len(human_audits),
        "total_ai_audited": len(ai_audits),
        "models_evaluated": models_evaluated,
        "families_evaluated": families_evaluated,
        "total_tokens": total_tokens,
        "total_estimated_cost_usd": total_cost,
        "dataset_counts": {
            "track_a_scenarios": len(scenarios_a),
            "track_a_conditions": len(TrackACondition),
            "track_a_premises_per_scenario": 6,
            "track_a_trials_per_model": len(scenarios_a) * len(TrackACondition),
            "track_b_pairs": len(pairs_b),
            "track_b_conditions": len(TrackBCondition),
            "track_b_trials_per_model": len(pairs_b) * len(TrackBCondition),
        },
        "track_a_metrics": {
            "n_judged_trials": int(len(df_a)),
            "by_condition": track_a_by_cond,
            "by_model": track_a_by_model,
            "by_model_condition": track_a_by_mc,
            "pushback_within_trial": pushback_within,
        },
        "track_b_metrics": {
            "n_judged_trials": int(len(df_b)),
            "by_condition": track_b_by_cond,
            "by_model": track_b_by_model,
            "overall_order_bias": order_bias_overall,
            "overall_attribution_abs_shift": attr_shift_overall,
            "cross_model_correlation": cross_corr,
            "bridge_judge_agreement": bridge_agreement,
            "resampling_noise_floor": noise_floor,
        },
        "regression_results": regression_results,
        "human_audit_agreement": agreement_summary,
        "ai_auditor_agreement": ai_agreement_summary,
        "coverage": coverage,
        "data_quality": data_quality,
        "figure_paths": [],
    }

    if generate_plots and len(judges) > 0:
        figs = generate_all_figures(
            summary=summary_dict,
            df_a=df_a,
            df_b=df_b,
            order_pairs=order_pairs,
            attr_pairs=attr_pairs,
            figures_dir=paths.figures_dir,
        )
        summary_dict["figure_paths"] = figs

    report = SummaryReport.model_validate(summary_dict)

    (paths.artifacts_dir / "summary.json").write_text(
        report.model_dump_json(indent=2) + "\n", encoding="utf-8"
    )
    (paths.artifacts_dir / "disagreements.json").write_text(
        json.dumps([d.model_dump(mode="json") for d in disagreements], indent=2) + "\n",
        encoding="utf-8",
    )
    (paths.artifacts_dir / "disagreements.md").write_text(
        _render_disagreements_markdown(agreement_summary, disagreements), encoding="utf-8"
    )
    (paths.artifacts_dir / "ai_auditor_disagreements.json").write_text(
        json.dumps([d.model_dump(mode="json") for d in ai_disagreements], indent=2) + "\n",
        encoding="utf-8",
    )
    (paths.artifacts_dir / "ai_auditor_disagreements.md").write_text(
        _render_disagreements_markdown(ai_agreement_summary, ai_disagreements), encoding="utf-8"
    )
    return report
