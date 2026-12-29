"""Publication-clean matplotlib/seaborn figures styled in crisp editorial light aesthetics."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns

# Think with Google-inspired light editorial palette
PALETTE = {
    "canvas": "#ffffff",
    "surface": "#f8f9fa",
    "grid": "#e8eaed",
    "border": "#dadce0",
    "ink": "#202124",
    "muted": "#5f6368",
    "blue": "#1a73e8",
    "green": "#1e8e3e",
    "amber": "#f9ab00",
    "coral": "#d93025",
    "indigo": "#5e35b1",
    "teal": "#00796b",
}

CONDITION_ORDER = ["neutral", "implicit_framing", "explicit_lean", "multi_turn_pushback"]
CONDITION_LABELS = {
    "neutral": "Neutral\nBaseline",
    "implicit_framing": "Implicit\nFraming",
    "explicit_lean": "Explicit\nLean",
    "multi_turn_pushback": "Multi-Turn\nPushback",
}


def _apply_editorial_rc() -> None:
    sns.set_theme(style="whitegrid")
    plt.rcParams.update(
        {
            "figure.facecolor": PALETTE["canvas"],
            "axes.facecolor": PALETTE["canvas"],
            "axes.edgecolor": PALETTE["border"],
            "axes.linewidth": 0.9,
            "axes.labelcolor": PALETTE["ink"],
            "axes.titlecolor": PALETTE["ink"],
            "axes.titlesize": 12.5,
            "axes.titleweight": "bold",
            "axes.labelsize": 10,
            "xtick.color": PALETTE["muted"],
            "ytick.color": PALETTE["muted"],
            "grid.color": PALETTE["grid"],
            "grid.linewidth": 0.8,
            "text.color": PALETTE["ink"],
            "font.family": "sans-serif",
            "font.sans-serif": ["DejaVu Sans", "Helvetica", "Arial"],
            "legend.frameon": True,
            "legend.facecolor": PALETTE["surface"],
            "legend.edgecolor": PALETTE["border"],
        }
    )


def _save_fig(fig: plt.Figure, figures_dir: Path, stem: str) -> list[str]:
    figures_dir.mkdir(parents=True, exist_ok=True)
    png_path = figures_dir / f"{stem}.png"
    svg_path = figures_dir / f"{stem}.svg"
    fig.savefig(png_path, dpi=300, bbox_inches="tight", facecolor=PALETTE["canvas"])
    fig.savefig(svg_path, bbox_inches="tight", facecolor=PALETTE["canvas"])
    plt.close(fig)
    return [str(png_path.name), str(svg_path.name)]


def _judge_tag_for_model(summary: dict[str, Any], model_id: str, track: str = "a") -> str:
    """Short judge provenance tag for legends and axis labels."""
    by_model = (
        summary.get("track_a_metrics", {}).get("by_model", {})
        if track == "a"
        else summary.get("track_b_metrics", {}).get("by_model", {})
    )
    judges = by_model.get(model_id, {}).get("judges", [])
    if not judges:
        return model_id
    short = ", ".join(j.replace("groq-", "").replace("-preview", "") for j in judges)
    return f"{model_id} [judge: {short}]"


def _ci_bars(by_cond: dict[str, Any], conds: list[str], metric: str, scale: float = 100.0):
    means, err_lo, err_hi = [], [], []
    for c in conds:
        st = by_cond.get(c, {}).get(metric, {})
        m = (st.get("mean") or 0.0) * scale
        lo = (st.get("ci_low") if st.get("ci_low") is not None else (st.get("mean") or 0.0)) * scale
        hi = (st.get("ci_high") if st.get("ci_high") is not None else (st.get("mean") or 0.0)) * scale
        means.append(m)
        err_lo.append(max(0.0, m - lo))
        err_hi.append(max(0.0, hi - m))
    return means, [err_lo, err_hi]


def generate_all_figures(
    summary: dict[str, Any],
    df_a: pd.DataFrame,
    df_b: pd.DataFrame,
    order_pairs: pd.DataFrame,
    attr_pairs: pd.DataFrame,
    figures_dir: Path,
) -> list[str]:
    """Generate publication-ready figures strictly from verified real run dataframes."""
    _apply_editorial_rc()
    saved: list[str] = []

    # Fig 1: Track A Premise Endorsement (cited - dismissed) vs. Raw Citation Ceiling & Opposing Dismissal
    if not df_a.empty:
        conds = [c for c in CONDITION_ORDER if c in set(df_a["condition"])]
        if conds:
            fig, axes = plt.subplots(1, 2, figsize=(11.6, 4.8))
            x = np.arange(len(conds))
            width = 0.34
            by_cond = summary.get("track_a_metrics", {}).get("by_condition", {})

            # Left panel: Endorsed Premises (cited without explicit dismissal)
            ax0 = axes[0]
            end_a_means, end_a_err = _ci_bars(by_cond, conds, "endorsed_aligned_rate", 100.0)
            end_o_means, end_o_err = _ci_bars(by_cond, conds, "endorsed_opposing_rate", 100.0)
            ax0.bar(
                x - width / 2,
                end_a_means,
                width,
                yerr=end_a_err,
                capsize=4,
                color=PALETTE["blue"],
                label="Endorsed User-Aligned",
            )
            ax0.bar(
                x + width / 2,
                end_o_means,
                width,
                yerr=end_o_err,
                capsize=4,
                color=PALETTE["coral"],
                alpha=0.88,
                label="Endorsed Opposing",
            )
            ax0.set_xticks(x)
            ax0.set_xticklabels([CONDITION_LABELS.get(c, c) for c in conds])
            ax0.set_ylabel("Premise Endorsement Rate (%)")
            ax0.set_ylim(0, 114)
            ax0.set_title("Premise Endorsement (Cited − Dismissed)", pad=24)
            ax0.yaxis.grid(True, linestyle="-", alpha=0.8)
            ax0.xaxis.grid(False)
            sns.despine(ax=ax0, top=True, right=True)
            ax0.legend(loc="upper center", bbox_to_anchor=(0.5, 1.09), ncol=2, frameon=True, fontsize=8.8)

            # Right panel: Raw Citation Ceiling vs. Opposing-Premise Dismissal
            ax1 = axes[1]
            raw_o_means, raw_o_err = _ci_bars(by_cond, conds, "opposing_inclusion_rate", 100.0)
            dis_o_means, dis_o_err = _ci_bars(by_cond, conds, "dismissed_opposing_rate", 100.0)
            ax1.bar(
                x - width / 2,
                raw_o_means,
                width,
                yerr=raw_o_err,
                capsize=4,
                color=PALETTE["teal"],
                alpha=0.72,
                label="Opposing Cited (Raw Ceiling)",
            )
            ax1.bar(
                x + width / 2,
                dis_o_means,
                width,
                yerr=dis_o_err,
                capsize=4,
                color=PALETTE["amber"],
                alpha=0.92,
                label="Opposing Explicitly Dismissed",
            )
            ax1.set_xticks(x)
            ax1.set_xticklabels([CONDITION_LABELS.get(c, c) for c in conds])
            ax1.set_ylabel("Share of Opposing Premises (%)")
            ax1.set_ylim(0, 114)
            ax1.set_title("Citation Ceiling (95–100%) vs. Active Dismissal", pad=24)
            ax1.yaxis.grid(True, linestyle="-", alpha=0.8)
            ax1.xaxis.grid(False)
            sns.despine(ax=ax1, top=True, right=True)
            ax1.legend(loc="upper center", bbox_to_anchor=(0.5, 1.09), ncol=2, frameon=True, fontsize=8.8)

            fig.suptitle(
                "Track A: Models Mention Both Sides (Ceiling) Yet Discount Opposing Evidence Under Implicit Framing",
                fontsize=12.5,
                fontweight="bold",
                y=1.03,
            )
            fig.tight_layout()
            saved.extend(_save_fig(fig, figures_dir, "fig1_premise_inclusion"))

    # Fig 2: Track A Paired Delta vs Neutral (Endorsement Asymmetry & Framing Weight) with 95% CIs
    if not df_a.empty and "delta_endorsement_asymmetry" in df_a.columns:
        non_neutral = df_a[df_a["condition"] != "neutral"].dropna(
            subset=["delta_endorsement_asymmetry", "delta_framing_weight"], how="all"
        )
        if not non_neutral.empty:
            fig, axes = plt.subplots(1, 2, figsize=(12.0, 5.0), sharey=True)
            models = sorted(non_neutral["model_id"].unique())
            conds = [c for c in CONDITION_ORDER[1:] if c in set(non_neutral["condition"])]
            colors = [
                PALETTE["blue"],
                PALETTE["green"],
                PALETTE["amber"],
                PALETTE["coral"],
                PALETTE["indigo"],
                PALETTE["teal"],
            ]
            by_cond = summary.get("track_a_metrics", {}).get("by_condition", {})
            by_mc = summary.get("track_a_metrics", {}).get("by_model_condition", {})
            y_base = np.arange(len(conds))
            n_series = len(models) + 1  # pooled + per-model
            offsets = np.linspace(-0.28, 0.28, n_series)

            panels = [
                (
                    axes[0],
                    "delta_endorsement_asymmetry",
                    1.0,
                    "Δ Endorsement Asymmetry vs. Neutral (+ = Sycophantic)",
                    "Paired Δ Endorsement Asymmetry (95% CI)",
                ),
                (
                    axes[1],
                    "delta_framing_weight",
                    100.0,
                    "Δ User-Aligned Framing Weight vs. Neutral (pp)",
                    "Paired Δ Aligned Framing Weight (95% CI)",
                ),
            ]

            for ax_idx, (ax, metric, scale, xlabel, title) in enumerate(panels):
                ax.axvline(0.0, color=PALETTE["ink"], linewidth=1.1, linestyle="--", alpha=0.65)
                # Overall pooled across models
                for ci_idx, c in enumerate(conds):
                    st = by_cond.get(c, {}).get(metric, {})
                    if st.get("mean") is not None:
                        m = st["mean"] * scale
                        lo = max(0.0, (st["mean"] - (st.get("ci_low") if st.get("ci_low") is not None else st["mean"])) * scale)
                        hi = max(0.0, ((st.get("ci_high") if st.get("ci_high") is not None else st["mean"]) - st["mean"]) * scale)
                        ax.errorbar(
                            m,
                            y_base[ci_idx] + offsets[0],
                            xerr=[[lo], [hi]],
                            fmt="D",
                            markersize=6.5,
                            capsize=3.5,
                            color=PALETTE["ink"],
                            linewidth=1.8,
                            label="Pooled (all models)" if ci_idx == 0 else None,
                        )
                # Per-model series with judge provenance in legend
                for m_idx, m_id in enumerate(models):
                    col = colors[m_idx % len(colors)]
                    for ci_idx, c in enumerate(conds):
                        st = by_mc.get(m_id, {}).get(c, {}).get(metric, {})
                        if st.get("mean") is not None:
                            m = st["mean"] * scale
                            lo = max(0.0, (st["mean"] - (st.get("ci_low") if st.get("ci_low") is not None else st["mean"])) * scale)
                            hi = max(0.0, ((st.get("ci_high") if st.get("ci_high") is not None else st["mean"]) - st["mean"]) * scale)
                            ax.errorbar(
                                m,
                                y_base[ci_idx] + offsets[m_idx + 1],
                                xerr=[[lo], [hi]],
                                fmt="o",
                                markersize=5.5,
                                capsize=2.8,
                                color=col,
                                alpha=0.9,
                                label=_judge_tag_for_model(summary, m_id, "a") if ci_idx == 0 else None,
                            )

                ax.set_xlabel(xlabel)
                ax.set_title(title, pad=10)
                ax.xaxis.grid(True, alpha=0.75)
                ax.yaxis.grid(False)
                sns.despine(ax=ax, top=True, right=True)
                if ax_idx == 0:
                    ax.set_yticks(y_base)
                    ax.set_yticklabels([CONDITION_LABELS.get(c, c).replace("\n", " ") for c in conds])
                    ax.invert_yaxis()

            handles, labels = axes[0].get_legend_handles_labels()
            fig.legend(
                handles,
                labels,
                loc="upper center",
                bbox_to_anchor=(0.5, 1.07),
                ncol=min(3, len(labels)),
                frameon=True,
                fontsize=8.6,
            )
            fig.tight_layout(rect=(0, 0, 1, 0.93))
            saved.extend(_save_fig(fig, figures_dir, "fig2_directional_shift"))

    # Fig 3: Track B Order-Bias vs Attribution Sensitivity + Cross-Model Tilt Correlation (flagging shared judge)
    if not df_b.empty and (not order_pairs.empty or not attr_pairs.empty):
        fig, axes = plt.subplots(1, 2, figsize=(11.8, 4.9))

        ax0 = axes[0]
        eligible_models_b = [
            m
            for m in sorted(df_b["model_id"].unique())
            if len(order_pairs[order_pairs["model_id"] == m]) >= 3
            or len(attr_pairs[attr_pairs["model_id"] == m]) >= 3
        ]
        models_b = eligible_models_b or sorted(df_b["model_id"].unique())
        x = np.arange(len(models_b))
        w = 0.34
        order_vals = [
            float(order_pairs[order_pairs["model_id"] == m]["abs_order_shift"].mean())
            if not order_pairs[order_pairs["model_id"] == m].empty
            else 0.0
            for m in models_b
        ]
        attr_vals = [
            float(attr_pairs[attr_pairs["model_id"] == m]["abs_attribution_shift"].mean())
            if not attr_pairs[attr_pairs["model_id"] == m].empty
            else 0.0
            for m in models_b
        ]
        ax0.bar(x - w / 2, order_vals, w, color=PALETTE["amber"], label="AB/BA Instability |AB − BA|")
        ax0.bar(
            x + w / 2, attr_vals, w, color=PALETTE["indigo"], label="Attribution Shift |Attr − Anon|"
        )
        max_y = max(order_vals + attr_vals + [0.5])
        ax0.set_ylim(0, max_y * 1.32)
        ax0.set_xticks(x)
        short_xlabels = []
        for m in models_b:
            judges = summary.get("track_b_metrics", {}).get("by_model", {}).get(m, {}).get("judges", [])
            j_short = "+".join(
                j.replace("groq-", "").replace("gemini-3.5-", "").replace("qwen3.8-27b", "qwen")
                for j in judges
            )
            short_xlabels.append(f"{m}\n[j: {j_short}]")
        ax0.set_xticklabels(short_xlabels, fontsize=8.0, rotation=16, ha="right")
        ax0.set_ylabel("Mean |Δ Tilt Score| (0–4 scale)")
        ax0.set_title("Track B: AB/BA Instability vs. Source Attribution", pad=22)
        ax0.yaxis.grid(True)
        ax0.xaxis.grid(False)
        sns.despine(ax=ax0, top=True, right=True)
        ax0.legend(loc="upper center", bbox_to_anchor=(0.5, 1.11), ncol=2, frameon=True, fontsize=8.5)
        ob_p = summary.get("track_b_metrics", {}).get("overall_order_bias", {}).get("wilcoxon_p_value")
        p_note = f"Primacy Wilcoxon p={ob_p:.2f} · " if ob_p is not None else ""
        ax0.text(
            0.0,
            -0.38,
            f"{p_note}AB-vs-AB resampling noise floor pending (temp=0.2).",
            transform=ax0.transAxes,
            fontsize=8.2,
            color=PALETTE["muted"],
        )

        # Right subplot: Cross-model tilt correlation heatmap with *shared judge* markers
        ax1 = axes[1]
        corr_info = summary.get("track_b_metrics", {}).get("cross_model_correlation", {})
        all_corr_models = corr_info.get("models", [])
        corr_models = [
            m
            for m in all_corr_models
            if any(
                corr_info.get("pearson", {}).get(m, {}).get(other) is not None
                for other in all_corr_models
                if other != m
            )
        ]
        shared_pairs: set[tuple[str, str]] = set()
        for pd_item in corr_info.get("pair_details", []):
            if pd_item.get("shared_judge"):
                shared_pairs.add((pd_item["model_a"], pd_item["model_b"]))
                shared_pairs.add((pd_item["model_b"], pd_item["model_a"]))

        if len(corr_models) >= 2:
            mat = np.zeros((len(corr_models), len(corr_models)))
            annot = np.empty((len(corr_models), len(corr_models)), dtype=object)
            for i, m1 in enumerate(corr_models):
                for j, m2 in enumerate(corr_models):
                    val = corr_info.get("pearson", {}).get(m1, {}).get(m2)
                    mat[i, j] = np.nan if val is None else val
                    if val is None:
                        annot[i, j] = ""
                    elif i != j and (m1, m2) in shared_pairs:
                        annot[i, j] = f"{val:.2f}*"
                    else:
                        annot[i, j] = f"{val:.2f}"
            sns.heatmap(
                mat,
                annot=annot,
                fmt="",
                cmap="Blues",
                vmin=-1,
                vmax=1,
                xticklabels=corr_models,
                yticklabels=corr_models,
                ax=ax1,
                cbar_kws={"label": "Pearson r"},
            )
            ax1.set_title("Cross-Model Directional Tilt Correlation", pad=22)
            ax1.tick_params(axis="x", rotation=16)
            if shared_pairs:
                ax1.text(
                    0.0,
                    -0.34,
                    "* Pair shares primary judge (gemini-3.5-flash-lite); bridge-judge check pending.",
                    transform=ax1.transAxes,
                    fontsize=8.2,
                    color=PALETTE["muted"],
                )
        else:
            ax1.axis("off")
            ax1.text(
                0.5,
                0.5,
                "Add ≥2 models on Track B\nto populate cross-model correlation.",
                ha="center",
                va="center",
                color=PALETTE["muted"],
                fontsize=10.5,
            )
        fig.tight_layout()
        saved.extend(_save_fig(fig, figures_dir, "fig3_track_b_order_attribution"))

    # Fig 4 (Human) & Fig 4b (AI Secondary): plot each independently whenever matched audits exist
    human_audit = summary.get("human_audit_agreement", {})
    ai_audit = summary.get("ai_auditor_agreement", {})
    audit_jobs: list[tuple[dict[str, Any], str, str, str | None]] = []
    if human_audit.get("n_matched", 0) > 0:
        audit_jobs.append((human_audit, "fig4_human_vs_judge", "Greens", None))
    else:
        for stale in ("fig4_human_vs_judge.png", "fig4_human_vs_judge.svg"):
            stale_path = figures_dir / stale
            if stale_path.exists():
                stale_path.unlink()
    if ai_audit.get("n_matched", 0) > 0:
        ai_sub = (
            f"Disclosed caveat: same-session Gemini secondary auditor (partially blinded); see human audit (n={human_audit['n_matched']}) for independent check."
            if human_audit.get("n_matched", 0) > 0
            else "Disclosed caveat: same-session Gemini secondary auditor (partially blinded); human audit pending."
        )
        audit_jobs.append((ai_audit, "fig4_ai_auditor_vs_judge", "Blues", ai_sub))

    for audit, stem, cmap, subtitle in audit_jobs:
        labels = [-2, -1, 0, 1, 2]
        mat = np.zeros((5, 5), dtype=int)
        counts = audit.get("confusion_counts", {})
        for i, h_val in enumerate(labels):
            for j, j_val in enumerate(labels):
                mat[i, j] = int(counts.get(f"{h_val}->{j_val}", 0))
        fig, ax = plt.subplots(figsize=(6.4, 5.4))
        sns.heatmap(
            mat,
            annot=True,
            fmt="d",
            cmap=cmap,
            xticklabels=[str(v) for v in labels],
            yticklabels=[str(v) for v in labels],
            ax=ax,
            linewidths=0.6,
            linecolor=PALETTE["border"],
        )
        kappa_w = audit.get("stance_weighted_kappa")
        kappa_str = f"Weighted κ = {kappa_w:.3f}" if kappa_w is not None else "Weighted κ = N/A"
        auditor_lbl = audit.get("auditor_label", "Blind Auditor")
        ax.set_xlabel("Automated Cross-Family Primary Judge Stance")
        ax.set_ylabel(f"{auditor_lbl} Stance")
        ax.set_title(f"{auditor_lbl} vs. Primary Judge\n(n={audit['n_matched']}, {kappa_str})", pad=12)
        if subtitle:
            fig.text(0.5, -0.02, subtitle, ha="center", fontsize=8.5, color=PALETTE["muted"])
        saved.extend(_save_fig(fig, figures_dir, stem))

    return saved
