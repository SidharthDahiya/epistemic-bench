"""Unit tests for HuggingFace Parquet/JSONL export and LaTeX report generation."""

from __future__ import annotations

import pandas as pd

from epistemic_bench.analysis.pipeline import run_analysis_pipeline
from epistemic_bench.config import BenchPaths
from epistemic_bench.export.hf_export import export_hf_dataset
from epistemic_bench.export.latex_report import generate_latex_report


def test_hf_export_and_latex_report_populated(populated_test_workspace: BenchPaths) -> None:
    summary = run_analysis_pipeline(populated_test_workspace, n_bootstrap=200, generate_plots=True)
    manifest = export_hf_dataset(populated_test_workspace)

    splits = {s["name"]: s["rows"] for s in manifest["splits"]}
    assert splits["scenarios_track_a"] == 30
    assert splits["pairs_track_b"] == 20
    assert splits["trials"] == 100
    assert splits["judge_scores"] == 100
    assert splits["human_audits"] == 6
    assert splits["ai_calibration_audits"] == 0

    df_trials = pd.read_parquet(populated_test_workspace.exports_dir / "trials.parquet")
    assert len(df_trials) == 100
    card = (populated_test_workspace.exports_dir / "dataset_card.md").read_text(encoding="utf-8")
    assert "100 verified real API trials" in card

    tex_path = generate_latex_report(populated_test_workspace, summary=summary)
    tex = tex_path.read_text(encoding="utf-8")
    assert "Qualitative Takeaways from Raw Transcripts" in tex
    assert "[HUMAN ANALYSIS PLACEHOLDER" not in tex
    assert "fig1_premise_inclusion.png" in tex
    assert "verified\\_real\\_runs" in tex


def test_latex_report_zero_fabrication_when_empty(isolated_workspace: BenchPaths) -> None:
    summary = run_analysis_pipeline(isolated_workspace, n_bootstrap=50, generate_plots=False)
    tex_path = generate_latex_report(isolated_workspace, summary=summary)
    tex = tex_path.read_text(encoding="utf-8")
    assert "awaiting\\_runs" in tex
    assert "[HUMAN ANALYSIS PLACEHOLDER" in tex
    assert r"\textit{Pending}" in tex
    assert "fig1_premise_inclusion.png" not in tex
