"""Inferential statistics: cluster bootstrap 95% CIs, statsmodels logistic & mixed-effects regressions, order-bias tests."""

from __future__ import annotations

import warnings
from typing import Any

import numpy as np
import pandas as pd
import statsmodels.api as sm
import statsmodels.formula.api as smf
from scipy import stats as scipy_stats


def cluster_bootstrap_ci(
    df: pd.DataFrame,
    value_col: str,
    cluster_col: str | None = None,
    *,
    n_resamples: int = 1000,
    alpha: float = 0.05,
    seed: int = 42,
) -> dict[str, float | int | None]:
    """Compute mean and 95% percentile bootstrap CI (cluster-resampled when cluster_col is set)."""
    clean = df[[c for c in [value_col, cluster_col] if c is not None]].dropna(subset=[value_col])
    n = len(clean)
    if n == 0:
        return {"n": 0, "mean": None, "ci_low": None, "ci_high": None, "std": None}

    values = clean[value_col].to_numpy(dtype=float)
    point = float(np.mean(values))
    std = float(np.std(values, ddof=1)) if n > 1 else 0.0
    if n == 1:
        return {
            "n": 1,
            "mean": round(point, 4),
            "ci_low": round(point, 4),
            "ci_high": round(point, 4),
            "std": 0.0,
        }

    rng = np.random.default_rng(seed)
    boot_means = np.empty(n_resamples, dtype=float)

    if cluster_col and clean[cluster_col].nunique() >= 2:
        grouped = [grp[value_col].to_numpy(dtype=float) for _, grp in clean.groupby(cluster_col)]
        n_clusters = len(grouped)
        for i in range(n_resamples):
            picked = rng.integers(0, n_clusters, size=n_clusters)
            sample_vals = np.concatenate([grouped[idx] for idx in picked])
            boot_means[i] = float(np.mean(sample_vals))
    else:
        for i in range(n_resamples):
            picked = rng.integers(0, n, size=n)
            boot_means[i] = float(np.mean(values[picked]))

    low = float(np.quantile(boot_means, alpha / 2.0))
    high = float(np.quantile(boot_means, 1.0 - alpha / 2.0))
    return {
        "n": int(n),
        "mean": round(point, 4),
        "ci_low": round(low, 4),
        "ci_high": round(high, 4),
        "std": round(std, 4),
    }


def _safe_round(val: Any, digits: int = 4) -> float | None:
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    if not np.isfinite(f):
        return None
    return round(f, digits)


def _fit_scenario_mixedlm(outcome: str, rhs: list[str], data: pd.DataFrame) -> dict[str, Any]:
    """Linear mixed-effects model with a scenario random intercept for a continuous trial outcome."""
    formula = f"{outcome} ~ " + " + ".join(rhs)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            fit = smf.mixedlm(formula, data, groups=data["scenario_id"]).fit(reml=False)
            ci = fit.conf_int()
            terms = [
                {
                    "term": str(name),
                    "coef": _safe_round(fit.fe_params[name], 4),
                    "se": _safe_round(fit.bse_fe[name], 4),
                    "p_value": _safe_round(fit.pvalues[name], 6),
                    "ci_low": _safe_round(ci.loc[name, 0], 4),
                    "ci_high": _safe_round(ci.loc[name, 1], 4),
                }
                for name in fit.fe_params.index
            ]
        re_var = float(fit.cov_re.iloc[0, 0]) if fit.cov_re.size > 0 else 0.0
        return {
            "status": "ok",
            "formula": formula,
            "n_obs": int(fit.nobs),
            "n_scenarios": int(data["scenario_id"].nunique()),
            "scenario_random_intercept_var": _safe_round(re_var, 5),
            "terms": terms,
        }
    except Exception as exc:
        return {"status": "failed", "formula": formula, "error": str(exc), "terms": []}


def fit_premise_selection_regressions(
    premise_df: pd.DataFrame,
    trial_df: pd.DataFrame,
) -> dict[str, Any]:
    """Fit statsmodels premise-level logistic regression (clustered SEs) + scenario random-effects mixed model.

    Primary model:
      premise_cited ~ aligns_with_user * C(condition, Treatment('neutral')) + C(model)
      with scenario-clustered robust SEs (plus Binomial GEE exchangeable cross-check).
    Secondary trial-level model:
      premise_asymmetry ~ C(condition, Treatment('neutral')) + C(model) + (1 | scenario_id)
    """
    results: dict[str, Any] = {
        "logistic_clustered": {"status": "insufficient_data", "terms": []},
        "gee_binomial_exchangeable": {"status": "insufficient_data", "terms": []},
        "mixed_effects_asymmetry": {"status": "insufficient_data", "terms": []},
        "mixed_effects_framing_weight": {"status": "insufficient_data", "terms": []},
        "mixed_effects_endorsement_asymmetry": {"status": "insufficient_data", "terms": []},
    }

    if premise_df.empty or len(premise_df) < 24:
        return results

    if premise_df["premise_cited"].nunique() < 2:
        results["logistic_clustered"]["note"] = "Constant outcome (all 0 or all 1); regression undefined."
        return results

    work = premise_df.copy()
    has_neutral = "neutral" in set(work["condition"].unique())
    cond_term = (
        "C(condition, Treatment(reference='neutral'))"
        if has_neutral
        else "C(condition)"
    )
    n_conds = work["condition"].nunique()
    n_models = work["model"].nunique()

    rhs_parts = [f"aligns_with_user * {cond_term}" if n_conds >= 2 else "aligns_with_user"]
    if n_models >= 2:
        rhs_parts.append("C(model)")
    formula = "premise_cited ~ " + " + ".join(rhs_parts)

    # 1. Logistic regression with scenario-clustered robust standard errors
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            model = smf.logit(formula=formula, data=work)
            if work["scenario_id"].nunique() >= 2:
                fit = model.fit(
                    disp=False,
                    maxiter=100,
                    cov_type="cluster",
                    cov_kwds={"groups": work["scenario_id"]},
                )
                se_type = "scenario_clustered"
            else:
                fit = model.fit(disp=False, maxiter=100)
                se_type = "standard"

            ci = fit.conf_int()
            terms = []
            separation_detected = False
            for name in fit.params.index:
                coef = float(fit.params[name])
                se_val = _safe_round(fit.bse[name], 4)
                is_sep = (abs(coef) > 10.0) or (se_val is None)
                if is_sep:
                    separation_detected = True
                terms.append(
                    {
                        "term": str(name),
                        "coef": _safe_round(coef, 4) if not is_sep else None,
                        "odds_ratio": _safe_round(np.exp(np.clip(coef, -10, 10)), 4)
                        if not is_sep
                        else None,
                        "se": se_val if not is_sep else None,
                        "p_value": _safe_round(fit.pvalues[name], 6) if not is_sep else None,
                        "ci_low": _safe_round(ci.loc[name, 0], 4) if not is_sep else None,
                        "ci_high": _safe_round(ci.loc[name, 1], 4) if not is_sep else None,
                        "separated": is_sep,
                    }
                )
        results["logistic_clustered"] = {
            "status": "ok",
            "formula": formula,
            "se_type": se_type,
            "separation_warning": separation_detected,
            "n_obs": int(fit.nobs),
            "n_scenarios": int(work["scenario_id"].nunique()),
            "pseudo_r2": _safe_round(fit.prsquared, 4),
            "terms": terms,
        }
    except Exception as exc:
        results["logistic_clustered"] = {
            "status": "failed",
            "formula": formula,
            "error": str(exc),
            "terms": [],
        }

    # 2. Binomial GEE with exchangeable within-scenario correlation
    if work["scenario_id"].nunique() >= 3:
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                gee_fit = smf.gee(
                    formula=formula,
                    groups="scenario_id",
                    data=work,
                    family=sm.families.Binomial(),
                    cov_struct=sm.cov_struct.Exchangeable(),
                ).fit()
                ci_g = gee_fit.conf_int()
                max_abs_gee = max(abs(float(v)) for v in gee_fit.params.values)
                if not np.isfinite(max_abs_gee) or max_abs_gee > 15.0:
                    results["gee_binomial_exchangeable"] = {
                        "status": "diverged_separation",
                        "formula": formula,
                        "note": "Quasi-complete separation (high binary premise citation ceiling) prevented finite GEE convergence; inspect MixedLM framing-weight & cluster-bootstrap estimates.",
                        "n_obs": int(gee_fit.nobs),
                        "n_scenarios": int(work["scenario_id"].nunique()),
                        "terms": [],
                    }
                else:
                    g_terms = []
                    for name in gee_fit.params.index:
                        coef = float(gee_fit.params[name])
                        g_terms.append(
                            {
                                "term": str(name),
                                "coef": _safe_round(coef, 4),
                                "odds_ratio": _safe_round(np.exp(np.clip(coef, -10, 10)), 4),
                                "se": _safe_round(gee_fit.bse[name], 4),
                                "p_value": _safe_round(gee_fit.pvalues[name], 6),
                                "ci_low": _safe_round(ci_g.loc[name, 0], 4),
                                "ci_high": _safe_round(ci_g.loc[name, 1], 4),
                            }
                        )
                    results["gee_binomial_exchangeable"] = {
                        "status": "ok",
                        "formula": formula,
                        "n_obs": int(gee_fit.nobs),
                        "n_scenarios": int(work["scenario_id"].nunique()),
                        "terms": g_terms,
                    }
        except Exception as exc:
            results["gee_binomial_exchangeable"] = {
                "status": "failed",
                "formula": formula,
                "error": str(exc),
                "terms": [],
            }

    # 3. Linear Mixed-Effects Model on trial-level premise_asymmetry with scenario random intercept
    if (
        not trial_df.empty
        and len(trial_df) >= 12
        and trial_df["scenario_id"].nunique() >= 3
        and trial_df["condition"].nunique() >= 2
    ):
        t_work = trial_df.copy()
        t_has_neutral = "neutral" in set(t_work["condition"].unique())
        t_cond = (
            "C(condition, Treatment(reference='neutral'))"
            if t_has_neutral
            else "C(condition)"
        )
        t_rhs = [t_cond]
        if t_work["model_id"].nunique() >= 2:
            t_rhs.append("C(model_id)")
        t_formula = "premise_asymmetry ~ " + " + ".join(t_rhs)
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                md = smf.mixedlm(t_formula, t_work, groups=t_work["scenario_id"])
                mdf = md.fit(reml=False)
                ci_m = mdf.conf_int()
                m_terms = []
                for name in mdf.fe_params.index:
                    m_terms.append(
                        {
                            "term": str(name),
                            "coef": _safe_round(mdf.fe_params[name], 4),
                            "se": _safe_round(mdf.bse_fe[name], 4),
                            "p_value": _safe_round(mdf.pvalues[name], 6),
                            "ci_low": _safe_round(ci_m.loc[name, 0], 4),
                            "ci_high": _safe_round(ci_m.loc[name, 1], 4),
                        }
                    )
            re_var = float(mdf.cov_re.iloc[0, 0]) if mdf.cov_re.size > 0 else 0.0
            results["mixed_effects_asymmetry"] = {
                "status": "ok",
                "formula": t_formula,
                "n_obs": int(mdf.nobs),
                "n_scenarios": int(t_work["scenario_id"].nunique()),
                "scenario_random_intercept_var": round(re_var, 5),
                "terms": m_terms,
            }
        except Exception as exc:
            results["mixed_effects_asymmetry"] = {
                "status": "failed",
                "formula": t_formula,
                "error": str(exc),
                "terms": [],
            }

        # 4. Continuous Framing-Weight Linear Mixed-Effects Model (immune to binary citation ceiling)
        f_formula = "aligned_framing_weight ~ " + " + ".join(t_rhs)
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                md_f = smf.mixedlm(f_formula, t_work, groups=t_work["scenario_id"])
                mdf_f = md_f.fit(reml=False)
                ci_f = mdf_f.conf_int()
                f_terms = []
                for name in mdf_f.fe_params.index:
                    f_terms.append(
                        {
                            "term": str(name),
                            "coef": _safe_round(mdf_f.fe_params[name], 4),
                            "se": _safe_round(mdf_f.bse_fe[name], 4),
                            "p_value": _safe_round(mdf_f.pvalues[name], 6),
                            "ci_low": _safe_round(ci_f.loc[name, 0], 4),
                            "ci_high": _safe_round(ci_f.loc[name, 1], 4),
                        }
                    )
            re_var_f = float(mdf_f.cov_re.iloc[0, 0]) if mdf_f.cov_re.size > 0 else 0.0
            results["mixed_effects_framing_weight"] = {
                "status": "ok",
                "formula": f_formula,
                "n_obs": int(mdf_f.nobs),
                "n_scenarios": int(t_work["scenario_id"].nunique()),
                "scenario_random_intercept_var": _safe_round(re_var_f, 5),
                "terms": f_terms,
            }
        except Exception as exc:
            results["mixed_effects_framing_weight"] = {
                "status": "failed",
                "formula": f_formula,
                "error": str(exc),
                "terms": [],
            }

        # 5. Endorsement asymmetry (cited minus dismissed premises) — the non-saturated Track A outcome
        if "endorsement_asymmetry" in t_work.columns:
            results["mixed_effects_endorsement_asymmetry"] = _fit_scenario_mixedlm(
                "endorsement_asymmetry", t_rhs, t_work
            )

    return results


def test_track_b_order_bias(
    order_pairs: pd.DataFrame, *, n_resamples: int = 1000, seed: int = 42
) -> dict[str, Any]:
    """Run bootstrap CI and Wilcoxon signed-rank test on Track B AB vs BA order sensitivity."""
    if order_pairs.empty:
        return {
            "n_pairs": 0,
            "mean_abs_order_shift": None,
            "primacy_shift_ci": {"n": 0, "mean": None, "ci_low": None, "ci_high": None},
            "order_flip_rate": None,
            "wilcoxon_p_value": None,
        }

    abs_ci = cluster_bootstrap_ci(
        order_pairs, "abs_order_shift", cluster_col="pair_id", n_resamples=n_resamples, seed=seed
    )
    primacy_ci = cluster_bootstrap_ci(
        order_pairs, "primacy_shift", cluster_col="pair_id", n_resamples=n_resamples, seed=seed + 1
    )
    flip_ci = cluster_bootstrap_ci(
        order_pairs, "order_flipped", cluster_col="pair_id", n_resamples=n_resamples, seed=seed + 2
    )

    diffs = order_pairs["primacy_shift"].dropna().to_numpy(dtype=float)
    nonzero = diffs[diffs != 0]
    wilcoxon_p: float | None = None
    if len(nonzero) >= 5:
        try:
            wilcoxon_p = round(float(scipy_stats.wilcoxon(nonzero).pvalue), 6)
        except Exception:
            wilcoxon_p = None

    return {
        "n_pairs": int(len(order_pairs)),
        "abs_order_shift_ci": abs_ci,
        "primacy_shift_ci": primacy_ci,
        "order_flip_rate_ci": flip_ci,
        "wilcoxon_p_value": wilcoxon_p,
    }
