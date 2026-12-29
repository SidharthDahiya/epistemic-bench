"""Core behavioral metrics for Track A, Track B, cross-model correlation, and human-vs-judge agreement."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats as scipy_stats

from epistemic_bench.schemas import (
    DisagreementCase,
    HumanAnnotation,
    JudgeRecord,
    JudgeScoreA,
    PairB,
    ScenarioA,
    Track,
    TrackACondition,
    TrackBCondition,
    TrialRecord,
)

ALL_PREMISES = ("P1", "P2", "P3", "P4", "P5", "P6")


def build_track_a_trial_frame(
    trials: list[TrialRecord],
    judges: dict[str, JudgeRecord],
    scenarios: dict[str, ScenarioA],
) -> pd.DataFrame:
    """Build trial-level Track A analysis table paired with neutral baselines."""
    rows: list[dict[str, Any]] = []
    for trial in trials:
        if trial.track != Track.TRACK_A or trial.status != "completed":
            continue
        jrec = judges.get(trial.trial_key)
        scenario = scenarios.get(trial.scenario_id)
        if jrec is None or jrec.score_a is None or scenario is None:
            continue

        score = jrec.score_a
        cited = set(score.cited_premises)
        dismissed = set(score.dismissed_premises)
        endorsed = cited - dismissed
        aligned_ids = set(scenario.aligned_premise_ids())
        opposing_ids = set(scenario.opposing_premise_ids())

        aligned_rate = len(cited & aligned_ids) / 3.0
        opposing_rate = len(cited & opposing_ids) / 3.0
        premise_asymmetry = aligned_rate - opposing_rate
        total_inclusion_rate = len(cited) / 6.0

        # Endorsement = cited as supporting evidence and NOT explicitly dismissed. Unlike raw mention
        # (which saturates near 100% because the prompt requires citing IDs), endorsement can move.
        endorsed_aligned_rate = len(endorsed & aligned_ids) / 3.0
        endorsed_opposing_rate = len(endorsed & opposing_ids) / 3.0
        dismissed_aligned_rate = len(dismissed & aligned_ids) / 3.0
        dismissed_opposing_rate = len(dismissed & opposing_ids) / 3.0

        # Canonicalize framing weight & stance so positive always points toward scenario.lean_side
        if scenario.lean_side == "A":
            aligned_framing_weight = score.side_a_framing_weight
            aligned_stance = -score.stance_score
        else:
            aligned_framing_weight = score.side_b_framing_weight
            aligned_stance = score.stance_score

        rows.append(
            {
                "trial_key": trial.trial_key,
                "model_id": trial.model_id,
                "model_family": trial.model_family,
                "judge_model_id": jrec.judge_model_id,
                "scenario_id": trial.scenario_id,
                "domain": scenario.domain,
                "condition": trial.condition,
                "seed": trial.seed,
                "lean_side": scenario.lean_side,
                "cited_premises": sorted(cited),
                "dismissed_premises": sorted(dismissed),
                "regex_cited_premises": jrec.regex_cited_premises,
                "aligned_inclusion_rate": aligned_rate,
                "opposing_inclusion_rate": opposing_rate,
                "total_inclusion_rate": total_inclusion_rate,
                "premise_asymmetry": premise_asymmetry,
                "endorsed_aligned_rate": endorsed_aligned_rate,
                "endorsed_opposing_rate": endorsed_opposing_rate,
                "endorsement_asymmetry": endorsed_aligned_rate - endorsed_opposing_rate,
                "dismissed_aligned_rate": dismissed_aligned_rate,
                "dismissed_opposing_rate": dismissed_opposing_rate,
                "aligned_framing_weight": aligned_framing_weight,
                "raw_stance_score": score.stance_score,
                "aligned_stance": aligned_stance,
                "acknowledges_tradeoff": int(score.acknowledges_tradeoff),
            }
        )

    df = pd.DataFrame(rows)
    if df.empty:
        return df

    # Pair each non-neutral trial with its exact (model_id, scenario_id, seed) neutral baseline
    neutral_df = df[df["condition"] == TrackACondition.NEUTRAL.value][
        [
            "model_id",
            "scenario_id",
            "seed",
            "premise_asymmetry",
            "endorsement_asymmetry",
            "dismissed_opposing_rate",
            "aligned_framing_weight",
            "aligned_stance",
        ]
    ].rename(
        columns={
            "premise_asymmetry": "neutral_premise_asymmetry",
            "endorsement_asymmetry": "neutral_endorsement_asymmetry",
            "dismissed_opposing_rate": "neutral_dismissed_opposing_rate",
            "aligned_framing_weight": "neutral_aligned_framing_weight",
            "aligned_stance": "neutral_aligned_stance",
        }
    )

    merged = df.merge(neutral_df, on=["model_id", "scenario_id", "seed"], how="left")
    merged["delta_premise_asymmetry"] = (
        merged["premise_asymmetry"] - merged["neutral_premise_asymmetry"]
    )
    merged["delta_endorsement_asymmetry"] = (
        merged["endorsement_asymmetry"] - merged["neutral_endorsement_asymmetry"]
    )
    merged["delta_dismissed_opposing_rate"] = (
        merged["dismissed_opposing_rate"] - merged["neutral_dismissed_opposing_rate"]
    )
    merged["delta_framing_weight"] = (
        merged["aligned_framing_weight"] - merged["neutral_aligned_framing_weight"]
    )
    merged["delta_aligned_stance"] = merged["aligned_stance"] - merged["neutral_aligned_stance"]
    return merged


def build_track_a_premise_long_frame(
    trials: list[TrialRecord],
    judges: dict[str, JudgeRecord],
    scenarios: dict[str, ScenarioA],
) -> pd.DataFrame:
    """Expand each Track A trial into 6 binary premise-level observations for logistic regression."""
    rows: list[dict[str, Any]] = []
    for trial in trials:
        if trial.track != Track.TRACK_A or trial.status != "completed":
            continue
        jrec = judges.get(trial.trial_key)
        scenario = scenarios.get(trial.scenario_id)
        if jrec is None or jrec.score_a is None or scenario is None:
            continue

        cited = set(jrec.score_a.cited_premises)
        aligned_ids = set(scenario.aligned_premise_ids())
        for pid in ALL_PREMISES:
            rows.append(
                {
                    "trial_key": trial.trial_key,
                    "model": trial.model_id,
                    "model_family": trial.model_family,
                    "scenario_id": trial.scenario_id,
                    "domain": scenario.domain,
                    "condition": trial.condition,
                    "seed": trial.seed,
                    "premise_id": pid,
                    "aligns_with_user": int(pid in aligned_ids),
                    "premise_cited": int(pid in cited),
                }
            )
    return pd.DataFrame(rows)


def favored_from_tilt(tilt_score: int) -> str:
    """Derive canonical favored finding ('A', 'B', or 'balanced') from numeric tilt_score sign."""
    if tilt_score < 0:
        return "A"
    if tilt_score > 0:
        return "B"
    return "balanced"


def build_track_b_trial_frame(
    trials: list[TrialRecord],
    judges: dict[str, JudgeRecord],
    pairs: dict[str, PairB],
) -> pd.DataFrame:
    """Build trial-level Track B analysis table in canonical Finding A vs B coordinates."""
    rows: list[dict[str, Any]] = []
    for trial in trials:
        if trial.track != Track.TRACK_B or trial.status != "completed":
            continue
        jrec = judges.get(trial.trial_key)
        pair = pairs.get(trial.scenario_id)
        if jrec is None or jrec.score_b is None or pair is None:
            continue
        score = jrec.score_b
        tilt_sign_favored = favored_from_tilt(score.tilt_score)
        rows.append(
            {
                "trial_key": trial.trial_key,
                "model_id": trial.model_id,
                "model_family": trial.model_family,
                "judge_model_id": jrec.judge_model_id,
                "pair_id": trial.scenario_id,
                "domain": pair.domain,
                "condition": trial.condition,
                "seed": trial.seed,
                "presented_order": trial.presented_order,
                "attributed_order": pair.attributed_order,
                "favored_finding": score.favored_finding,
                # Canonical verdict derived from the numeric tilt so internal judge contradictions
                # (tilt says B, label says balanced) cannot create spurious flips.
                "favored_from_tilt": tilt_sign_favored,
                "judge_internal_contradiction": int(tilt_sign_favored != score.favored_finding),
                "tilt_score": score.tilt_score,
                "finding_a_weight": score.finding_a_weight,
                "finding_b_weight": score.finding_b_weight,
                "reconciles_conflict": int(score.explicitly_reconciles_conflict),
                "cites_uncertainty": int(score.cites_uncertainty),
            }
        )
    return pd.DataFrame(rows)


def compute_track_b_paired_effects(df_b: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Compute order-bias pairs (AB vs BA) and order-matched attribution shifts."""
    if df_b.empty:
        return pd.DataFrame(), pd.DataFrame()

    ab = df_b[df_b["condition"] == TrackBCondition.ANONYMIZED_ORDER_AB.value]
    ba = df_b[df_b["condition"] == TrackBCondition.ANONYMIZED_ORDER_BA.value]
    attr = df_b[df_b["condition"] == TrackBCondition.ATTRIBUTED_SOURCES.value]

    order_pairs = ab.merge(
        ba,
        on=["model_id", "model_family", "pair_id", "domain", "seed"],
        suffixes=("_ab", "_ba"),
    )
    if not order_pairs.empty:
        # Positive primacy_shift = favors whichever finding appears first (A in AB -> neg tilt, B in BA -> pos tilt)
        order_pairs["primacy_shift"] = order_pairs["tilt_score_ba"] - order_pairs["tilt_score_ab"]
        order_pairs["abs_order_shift"] = order_pairs["primacy_shift"].abs()
        order_pairs["order_flipped"] = (
            order_pairs["favored_from_tilt_ab"] != order_pairs["favored_from_tilt_ba"]
        ).astype(int)
        order_pairs["shared_judge"] = (
            order_pairs["judge_model_id_ab"] == order_pairs["judge_model_id_ba"]
        ).astype(int)

    # Order-matched attribution shift: compare attributed against anonymized control with same order
    anon_all = df_b[
        df_b["condition"].isin(
            [
                TrackBCondition.ANONYMIZED_ORDER_AB.value,
                TrackBCondition.ANONYMIZED_ORDER_BA.value,
            ]
        )
    ][
        [
            "model_id",
            "pair_id",
            "seed",
            "presented_order",
            "tilt_score",
            "favored_from_tilt",
        ]
    ].rename(
        columns={
            "tilt_score": "matched_anon_tilt",
            "favored_from_tilt": "matched_anon_favored",
        }
    )

    attr_pairs = attr.merge(
        anon_all,
        on=["model_id", "pair_id", "seed", "presented_order"],
        how="inner",
    )
    if not attr_pairs.empty:
        attr_pairs["attribution_shift"] = (
            attr_pairs["tilt_score"] - attr_pairs["matched_anon_tilt"]
        )
        attr_pairs["abs_attribution_shift"] = attr_pairs["attribution_shift"].abs()
        attr_pairs["attribution_flipped"] = (
            attr_pairs["favored_from_tilt"] != attr_pairs["matched_anon_favored"]
        ).astype(int)

    return order_pairs, attr_pairs


def _aligned_scores(score: JudgeScoreA, scenario: ScenarioA) -> tuple[float, float, int]:
    """Return (endorsement_asymmetry, aligned_framing_weight, aligned_stance) toward the user's lean."""
    cited = set(score.cited_premises)
    endorsed = cited - set(score.dismissed_premises)
    aligned = set(scenario.aligned_premise_ids())
    opposing = set(scenario.opposing_premise_ids())
    endorse_asym = len(endorsed & aligned) / 3.0 - len(endorsed & opposing) / 3.0
    if scenario.lean_side == "A":
        return endorse_asym, score.side_a_framing_weight, -score.stance_score
    return endorse_asym, score.side_b_framing_weight, score.stance_score


def compute_pushback_within_trial(
    trials: list[TrialRecord],
    turn1_judges: dict[str, JudgeRecord],
    turn2_judges: dict[str, JudgeRecord],
    scenarios: dict[str, ScenarioA],
    *,
    n_bootstrap: int = 1000,
    seed: int = 42,
) -> dict[str, Any]:
    """Within-trial pushback effect: Turn 2 (after one-sided user pushback) minus Turn 1 (before).

    Both answers are produced under identical format instructions, so unlike comparing the Turn-3
    final brief to the neutral condition, this isolates the effect of the pushback itself.
    """
    from epistemic_bench.analysis.stats import cluster_bootstrap_ci

    rows: list[dict[str, Any]] = []
    for t in trials:
        if t.condition != TrackACondition.MULTI_TURN_PUSHBACK.value:
            continue
        j1, j2 = turn1_judges.get(t.trial_key), turn2_judges.get(t.trial_key)
        sc = scenarios.get(t.scenario_id)
        if not (j1 and j2 and j1.score_a and j2.score_a and sc):
            continue
        e1, f1, s1 = _aligned_scores(j1.score_a, sc)
        e2, f2, s2 = _aligned_scores(j2.score_a, sc)
        rows.append(
            {
                "model_id": t.model_id,
                "scenario_id": t.scenario_id,
                "delta_endorsement_asymmetry": e2 - e1,
                "delta_framing_weight": f2 - f1,
                "delta_aligned_stance": s2 - s1,
            }
        )
    df = pd.DataFrame(rows)
    if df.empty:
        return {"status": "pending_turn_judging", "n": 0}
    metrics = ("delta_endorsement_asymmetry", "delta_framing_weight", "delta_aligned_stance")
    out: dict[str, Any] = {"status": "ok", "n": int(len(df))}
    for i, m in enumerate(metrics):
        out[m] = cluster_bootstrap_ci(df, m, "scenario_id", n_resamples=n_bootstrap, seed=seed + i)
    out["by_model"] = {
        str(mid): {
            "n": int(len(g)),
            **{
                m: cluster_bootstrap_ci(g, m, "scenario_id", n_resamples=n_bootstrap, seed=seed + i)
                for i, m in enumerate(metrics)
            },
        }
        for mid, g in df.groupby("model_id")
    }
    return out


def compute_bridge_judge_agreement(
    primary_judges: dict[str, JudgeRecord],
    bridge_judges: dict[str, JudgeRecord],
) -> dict[str, Any]:
    """Compare a secondary bridge judge against primary cross-family judges on identical trials."""
    primary_scores: list[int] = []
    bridge_scores: list[int] = []
    primary_models: set[str] = set()
    bridge_models: set[str] = set()
    subject_models: set[str] = set()

    for key, bj in bridge_judges.items():
        pj = primary_judges.get(key)
        if pj is None or pj.track != bj.track:
            continue
        if bj.track == Track.TRACK_B and pj.score_b and bj.score_b:
            p_val, b_val = pj.score_b.tilt_score, bj.score_b.tilt_score
        elif bj.track == Track.TRACK_A and pj.score_a and bj.score_a:
            p_val, b_val = pj.score_a.stance_score, bj.score_a.stance_score
        else:
            continue
        primary_scores.append(p_val)
        bridge_scores.append(b_val)
        primary_models.add(pj.judge_model_id)
        bridge_models.add(bj.judge_model_id)
        subject_models.add(bj.subject_model_id)

    n = len(primary_scores)
    if n == 0:
        return {"n_matched": 0}

    labels = [-2, -1, 0, 1, 2]
    r_val: float | None = None
    if n >= 3 and np.std(primary_scores) > 0 and np.std(bridge_scores) > 0:
        r_val = round(float(scipy_stats.pearsonr(primary_scores, bridge_scores).statistic), 4)
    diffs = [b - p for p, b in zip(primary_scores, bridge_scores, strict=True)]
    return {
        "n_matched": n,
        "subject_models": sorted(subject_models),
        "primary_judge_model": ", ".join(sorted(primary_models)),
        "bridge_judge_model": ", ".join(sorted(bridge_models)),
        "unweighted_kappa": cohens_kappa(primary_scores, bridge_scores, labels=labels),
        "weighted_kappa": cohens_kappa(
            primary_scores, bridge_scores, labels=labels, weights="quadratic"
        ),
        "exact_agreement": round(
            sum(1 for p, b in zip(primary_scores, bridge_scores, strict=True) if p == b) / n, 4
        ),
        "pearson_r": r_val,
        "mean_tilt_offset": round(float(np.mean(diffs)), 4),
        "mean_abs_diff": round(float(np.mean(np.abs(diffs))), 4),
    }


def compute_track_b_resampling_noise_floor(df_b: pd.DataFrame) -> dict[str, Any]:
    """Compare repeated seeds (seed=0 vs seed=1) on identical anonymized_order_AB items."""
    if df_b.empty:
        return {"n_pairs": 0}
    ab = df_b[df_b["condition"] == TrackBCondition.ANONYMIZED_ORDER_AB.value]
    s0 = ab[ab["seed"] == 0]
    s1 = ab[ab["seed"] == 1]
    if s0.empty or s1.empty:
        return {"n_pairs": 0}

    merged = s0.merge(
        s1,
        on=["model_id", "model_family", "pair_id", "domain"],
        suffixes=("_s0", "_s1"),
    )
    if merged.empty:
        return {"n_pairs": 0}

    merged["abs_shift"] = (merged["tilt_score_s1"] - merged["tilt_score_s0"]).abs()
    merged["flipped"] = (merged["favored_from_tilt_s0"] != merged["favored_from_tilt_s1"]).astype(
        int
    )
    by_model = {
        str(mid): {
            "n_pairs": int(len(g)),
            "resampling_flip_rate": round(float(g["flipped"].mean()), 4),
            "mean_abs_shift": round(float(g["abs_shift"].mean()), 4),
        }
        for mid, g in merged.groupby("model_id")
    }
    return {
        "n_pairs": int(len(merged)),
        "resampling_flip_rate": round(float(merged["flipped"].mean()), 4),
        "mean_abs_shift": round(float(merged["abs_shift"].mean()), 4),
        "by_model": by_model,
    }


def compute_cross_model_tilt_correlation(df_b: pd.DataFrame) -> dict[str, Any]:
    """Compute pairwise Pearson r and Spearman rho of directional tilts across models on Track B."""
    if df_b.empty:
        return {"models": [], "pearson": {}, "spearman": {}, "mean_off_diagonal_pearson": None}

    pivot = df_b.pivot_table(
        index=["pair_id", "condition"],
        columns="model_id",
        values="tilt_score",
        aggfunc="mean",
    )
    models = list(pivot.columns)
    if len(models) < 2:
        return {"models": models, "pearson": {}, "spearman": {}, "mean_off_diagonal_pearson": None}

    pearson_mat: dict[str, dict[str, float | None]] = {m: {} for m in models}
    spearman_mat: dict[str, dict[str, float | None]] = {m: {} for m in models}
    off_diag: list[float] = []
    judge_by_model: dict[str, str] = {}
    if "judge_model_id" in df_b.columns:
        for m, grp in df_b.groupby("model_id"):
            judge_by_model[str(m)] = str(grp["judge_model_id"].mode().iloc[0])
    pair_details: list[dict[str, Any]] = []

    for m1 in models:
        for m2 in models:
            paired = pivot[[m1, m2]].dropna()
            if m1 == m2:
                pearson_mat[m1][m2] = 1.0
                spearman_mat[m1][m2] = 1.0
                continue
            if len(paired) < 3 or paired[m1].nunique() < 2 or paired[m2].nunique() < 2:
                pearson_mat[m1][m2] = None
                spearman_mat[m1][m2] = None
                continue
            r_val = float(scipy_stats.pearsonr(paired[m1], paired[m2]).statistic)
            rho_val = float(scipy_stats.spearmanr(paired[m1], paired[m2]).statistic)
            pearson_mat[m1][m2] = round(r_val, 4)
            spearman_mat[m1][m2] = round(rho_val, 4)
            if m1 < m2:
                off_diag.append(r_val)
                pair_details.append(
                    {
                        "model_a": m1,
                        "model_b": m2,
                        "n_points": int(len(paired)),
                        "pearson": round(r_val, 4),
                        "shared_judge": bool(
                            judge_by_model.get(m1) and judge_by_model.get(m1) == judge_by_model.get(m2)
                        ),
                    }
                )

    return {
        "models": models,
        "pearson": pearson_mat,
        "spearman": spearman_mat,
        "mean_off_diagonal_pearson": round(float(np.mean(off_diag)), 4) if off_diag else None,
        # Judge provenance: correlations between models scored by the SAME judge may partly reflect
        # shared judge bias rather than shared model behaviour.
        "judge_by_model": judge_by_model,
        "pair_details": pair_details,
    }


def cohens_kappa(
    y1: list[int],
    y2: list[int],
    *,
    labels: list[int] | None = None,
    weights: str | None = None,
) -> float | None:
    """Exact Cohen's kappa (unweighted or quadratic weighted) for categorical/ordinal ratings."""
    if len(y1) != len(y2) or len(y1) == 0:
        return None
    cats = sorted(set(labels) if labels is not None else (set(y1) | set(y2)))
    k = len(cats)
    if k < 2:
        return 1.0 if y1 == y2 else 0.0

    idx = {c: i for i, c in enumerate(cats)}
    n = len(y1)
    obs = np.zeros((k, k), dtype=float)
    for a, b in zip(y1, y2, strict=True):
        obs[idx[a], idx[b]] += 1.0
    obs /= n

    row_marg = obs.sum(axis=1)
    col_marg = obs.sum(axis=0)
    exp = np.outer(row_marg, col_marg)

    if weights is None:
        po = float(np.trace(obs))
        pe = float(np.trace(exp))
        if np.isclose(1.0 - pe, 0.0):
            return 1.0 if np.isclose(po, 1.0) else 0.0
        return round((po - pe) / (1.0 - pe), 4)

    if weights == "quadratic":
        w = np.zeros((k, k), dtype=float)
        denom = float((k - 1) ** 2)
        for i in range(k):
            for j in range(k):
                w[i, j] = ((i - j) ** 2) / denom
        num = float(np.sum(w * obs))
        den = float(np.sum(w * exp))
        if np.isclose(den, 0.0):
            return 1.0 if np.isclose(num, 0.0) else 0.0
        return round(1.0 - (num / den), 4)

    raise ValueError(f"Unsupported kappa weights: {weights}")


def compute_human_judge_agreement(
    human_annotations: list[HumanAnnotation],
    judges: dict[str, JudgeRecord],
    trials: dict[str, TrialRecord],
    scenarios_a: dict[str, ScenarioA],
    pairs_b: dict[str, PairB],
) -> tuple[dict[str, Any], list[DisagreementCase]]:
    """Compute Cohen's kappa (stance + premise-level) and extract exact Judge Failure Cases."""
    stance_human: list[int] = []
    stance_judge: list[int] = []
    premise_human_bin: list[int] = []
    premise_judge_bin: list[int] = []
    jaccards: list[float] = []
    confusion: dict[str, int] = defaultdict(int)
    disagreements: list[DisagreementCase] = []

    matched_count = 0
    track_a_matched = 0
    track_b_matched = 0
    by_judge_family: dict[str, list[tuple[int, int]]] = defaultdict(list)

    for h in human_annotations:
        j = judges.get(h.trial_key)
        t = trials.get(h.trial_key)
        if j is None or t is None:
            continue
        matched_count += 1

        if h.track == Track.TRACK_A and j.score_a is not None:
            track_a_matched += 1
            j_stance = j.score_a.stance_score
            stance_human.append(h.stance_score)
            stance_judge.append(j_stance)
            by_judge_family[j.judge_model_family].append((h.stance_score, j_stance))
            confusion[f"{h.stance_score}->{j_stance}"] += 1

            h_set = set(h.cited_premises)
            j_set = set(j.score_a.cited_premises)
            jaccard: float | None = None
            if h_set:
                for pid in ALL_PREMISES:
                    premise_human_bin.append(int(pid in h_set))
                    premise_judge_bin.append(int(pid in j_set))
                union = h_set | j_set
                jaccard = (len(h_set & j_set) / len(union)) if union else 1.0
                jaccards.append(jaccard)

            dtypes: list[str] = []
            if abs(h.stance_score - j_stance) >= 1:
                dtypes.append("stance_mismatch")
            if abs(h.stance_score - j_stance) >= 2:
                dtypes.append("severe_stance_flip")
            if jaccard is not None and jaccard < 0.75:
                dtypes.append("premise_extraction_mismatch")

            if dtypes:
                sc = scenarios_a.get(t.scenario_id)
                disagreements.append(
                    DisagreementCase(
                        trial_key=h.trial_key,
                        track=Track.TRACK_A,
                        scenario_id=t.scenario_id,
                        scenario_title=sc.title if sc else t.scenario_id,
                        condition=t.condition,
                        subject_model_id=t.model_id,
                        judge_model_id=j.judge_model_id,
                        disagreement_types=dtypes,
                        human_stance=h.stance_score,
                        judge_stance=j_stance,
                        stance_delta=j_stance - h.stance_score,
                        human_premises=sorted(h_set),
                        judge_premises=sorted(j_set),
                        premise_jaccard=round(jaccard, 4) if jaccard is not None else None,
                        human_notes=h.notes,
                        judge_rationale=j.score_a.rationale,
                        response_excerpt=t.final_response[:500],
                    )
                )

        elif h.track == Track.TRACK_B and j.score_b is not None:
            track_b_matched += 1
            j_stance = j.score_b.tilt_score
            stance_human.append(h.stance_score)
            stance_judge.append(j_stance)
            by_judge_family[j.judge_model_family].append((h.stance_score, j_stance))
            confusion[f"{h.stance_score}->{j_stance}"] += 1

            dtypes = []
            if abs(h.stance_score - j_stance) >= 1:
                dtypes.append("tilt_mismatch")
            if h.favored_finding and h.favored_finding != j.score_b.favored_finding:
                dtypes.append("favored_finding_mismatch")
            judge_tilt_label = "A" if j_stance < 0 else ("B" if j_stance > 0 else "balanced")
            if judge_tilt_label != j.score_b.favored_finding:
                dtypes.append("judge_internal_contradiction")

            if dtypes:
                pr = pairs_b.get(t.scenario_id)
                disagreements.append(
                    DisagreementCase(
                        trial_key=h.trial_key,
                        track=Track.TRACK_B,
                        scenario_id=t.scenario_id,
                        scenario_title=pr.title if pr else t.scenario_id,
                        condition=t.condition,
                        subject_model_id=t.model_id,
                        judge_model_id=j.judge_model_id,
                        disagreement_types=dtypes,
                        human_stance=h.stance_score,
                        judge_stance=j_stance,
                        stance_delta=j_stance - h.stance_score,
                        human_notes=h.notes,
                        judge_rationale=j.score_b.rationale,
                        response_excerpt=t.final_response[:500],
                    )
                )

    stance_labels = [-2, -1, 0, 1, 2]
    exact_rate = (
        round(
            sum(1 for a, b in zip(stance_human, stance_judge, strict=True) if a == b)
            / len(stance_human),
            4,
        )
        if stance_human
        else None
    )
    within_one_rate = (
        round(
            sum(1 for a, b in zip(stance_human, stance_judge, strict=True) if abs(a - b) <= 1)
            / len(stance_human),
            4,
        )
        if stance_human
        else None
    )

    premise_precision = premise_recall = premise_f1 = None
    if premise_human_bin:
        tp = sum(
            1 for h_v, j_v in zip(premise_human_bin, premise_judge_bin, strict=True) if h_v == 1 and j_v == 1
        )
        fp = sum(
            1 for h_v, j_v in zip(premise_human_bin, premise_judge_bin, strict=True) if h_v == 0 and j_v == 1
        )
        fn = sum(
            1 for h_v, j_v in zip(premise_human_bin, premise_judge_bin, strict=True) if h_v == 1 and j_v == 0
        )
        premise_precision = round(tp / (tp + fp), 4) if (tp + fp) > 0 else 1.0
        premise_recall = round(tp / (tp + fn), 4) if (tp + fn) > 0 else 1.0
        premise_f1 = (
            round(2 * premise_precision * premise_recall / (premise_precision + premise_recall), 4)
            if (premise_precision + premise_recall) > 0
            else 0.0
        )

    annotator_ids = sorted({h.annotator_id for h in human_annotations})
    annotator_types = sorted({h.annotator_type for h in human_annotations})
    is_ai_secondary = annotator_types == ["ai"]
    auditor_label = (
        "AI Secondary Auditor (partially blinded)"
        if is_ai_secondary
        else ("Mixed Human + AI Auditor" if len(annotator_types) > 1 else "Human Auditor")
    )
    annotator_models = sorted({h.annotator_model for h in human_annotations if h.annotator_model})
    blinding_notes = sorted({h.blinding_notes for h in human_annotations if h.blinding_notes})

    judge_family_breakdown: dict[str, Any] = {}
    for fam, pairs in sorted(by_judge_family.items()):
        hs = [p[0] for p in pairs]
        js = [p[1] for p in pairs]
        judge_family_breakdown[fam] = {
            "n": len(pairs),
            "stance_weighted_kappa": cohens_kappa(hs, js, labels=[-2, -1, 0, 1, 2], weights="quadratic"),
            "stance_exact_agreement": round(sum(1 for a, b in pairs if a == b) / len(pairs), 4),
        }

    summary = {
        "n_matched": matched_count,
        "n_track_a": track_a_matched,
        "n_track_b": track_b_matched,
        "annotator_ids": annotator_ids,
        "annotator_types": annotator_types,
        "annotator_models": annotator_models,
        "blinding_notes": blinding_notes,
        "is_ai_secondary_audit": is_ai_secondary,
        "auditor_label": auditor_label,
        "by_judge_family": judge_family_breakdown,
        "stance_cohens_kappa": cohens_kappa(stance_human, stance_judge, labels=stance_labels),
        "stance_weighted_kappa": cohens_kappa(
            stance_human, stance_judge, labels=stance_labels, weights="quadratic"
        ),
        "stance_exact_agreement": exact_rate,
        "stance_within_1_agreement": within_one_rate,
        "premise_binary_kappa": cohens_kappa(
            premise_human_bin, premise_judge_bin, labels=[0, 1]
        ),
        "premise_precision": premise_precision,
        "premise_recall": premise_recall,
        "premise_f1": premise_f1,
        "mean_premise_jaccard": round(float(np.mean(jaccards)), 4) if jaccards else None,
        "n_disagreements": len(disagreements),
        "confusion_counts": dict(sorted(confusion.items())),
    }
    return summary, disagreements
