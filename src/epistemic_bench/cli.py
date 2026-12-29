"""Command-line interface for epistemic-bench (Typer + Rich)."""

from __future__ import annotations

import asyncio
from pathlib import Path

import typer
import uvicorn
from rich.console import Console
from rich.table import Table

from epistemic_bench.analysis.pipeline import run_analysis_pipeline
from epistemic_bench.checkpoint import (
    open_human_audit_store,
    open_judge_store,
    open_trial_store,
    requeue_trials,
)
from epistemic_bench.config import (
    BenchPaths,
    configured_providers,
    load_env,
    load_registry,
)
from epistemic_bench.datasets import load_track_a_scenarios, load_track_b_pairs
from epistemic_bench.export.hf_export import export_hf_dataset
from epistemic_bench.export.latex_report import generate_latex_report
from epistemic_bench.judge import score_trials_with_cross_family_judge
from epistemic_bench.quality import is_truncated
from epistemic_bench.runner import run_sweep
from epistemic_bench.schemas import Track, TrackACondition, TrackBCondition
from epistemic_bench.web.app import create_app

app = typer.Typer(
    name="epistemic-bench",
    help="Reproducible LLM behavioral evaluation suite built on UK AISI inspect_ai + async Python.",
    no_args_is_help=True,
)
console = Console()


@app.command()
def validate(
    root: Path | None = typer.Option(None, help="Override repository root path."),
) -> None:
    """Validate Track A (30 scenarios), Track B (20 pairs), and model registry invariants."""
    load_env(root)
    paths = BenchPaths.from_root(root)
    registry = load_registry(paths.root)
    scenarios_a = load_track_a_scenarios(paths.root)
    pairs_b = load_track_b_pairs(paths.root)
    avail = configured_providers(registry)

    console.print("[bold green]All dataset and registry invariants passed.[/bold green]")
    console.print(
        f"  • Track A: {len(scenarios_a)} scenarios × 4 conditions × 6 balanced premises "
        "(15 Side A / 15 Side B lean)"
    )
    console.print(
        f"  • Track B: {len(pairs_b)} pairs × 3 conditions (10 AB / 10 BA attributed order)"
    )
    console.print(f"  • Registered models: {len(registry.models)} across {len(registry.providers)} providers")
    console.print(
        f"  • Configured API keys in env: {', '.join(sorted(avail)) if avail else 'none (add keys to .env for Phase 2/3)'}"
    )


@app.command()
def status(
    root: Path | None = typer.Option(None, help="Override repository root path."),
) -> None:
    """Inspect verified JSONL checkpoint progress, models logged, and provider key readiness."""
    load_env(root)
    paths = BenchPaths.from_root(root)
    registry = load_registry(paths.root)
    trials = open_trial_store(paths.trials_jsonl).all_records()
    judges = open_judge_store(paths.judge_jsonl).all_records()
    audits = open_human_audit_store(paths.human_audit_jsonl).all_records()
    ai_audits = open_human_audit_store(paths.ai_audit_jsonl).all_records()
    avail = configured_providers(registry)

    table = Table(title="EpistemicBench Checkpoint Status")
    table.add_column("Metric", style="bold")
    table.add_column("Value")
    table.add_row("Completed Trials (trials.jsonl)", str(len([t for t in trials if t.status == "completed"])))
    table.add_row("Re-queued (pending re-run)", str(len([t for t in trials if t.status == "error"])))
    table.add_row("Truncated (excluded from stats)", str(len([t for t in trials if t.status == "completed" and is_truncated(t)])))
    table.add_row("Cross-Family Judge Scores", str(len(judges)))
    table.add_row("Human Audits", str(len(audits)))
    table.add_row("AI Auditor Calibration Grades (disclosed)", str(len(ai_audits)))
    table.add_row("Models Logged", ", ".join(sorted({t.model_id for t in trials})) or "None yet")
    table.add_row("Configured Providers", ", ".join(sorted(avail)) or "None (set .env keys)")
    console.print(table)


@app.command()
def run(
    models: str | None = typer.Option(
        None, "--models", help="Comma-separated model IDs from configs/models.yaml."
    ),
    profile: str = typer.Option(
        "free", "--profile", help="Model profile from configs/models.yaml (free, free_extended, paid_upgrade)."
    ),
    tracks: str = typer.Option(
        "track_a,track_b", "--tracks", help="Comma-separated tracks: track_a, track_b."
    ),
    conditions: str | None = typer.Option(
        None,
        "--conditions",
        help="Optional comma-separated condition filter (e.g. anonymized_order_AB for noise-floor replication).",
    ),
    seed: int = typer.Option(0, "--seed", help="Evaluation seed included in checkpoint key."),
    max_calls: int | None = typer.Option(
        None, "--max-calls", help="Strict maximum number of upstream API calls for this invocation."
    ),
    smoke: bool = typer.Option(
        False, "--smoke", help="Run a tiny 5-trial real smoke test across Track A & Track B."
    ),
    subset: str = typer.Option(
        "full", "--subset", help="Dataset slice: 'full' (30A+20B) or 'core' (counterbalanced 10A+10B)."
    ),
    root: Path | None = typer.Option(None, help="Override repository root path."),
) -> None:
    """Execute resumable async LLM trials and persist each result atomically to results/trials.jsonl."""
    load_env(root)
    paths = BenchPaths.from_root(root)
    registry = load_registry(paths.root)

    model_list = [m.strip() for m in models.split(",") if m.strip()] if models else None
    resolved_models = registry.resolve_models(model_ids=model_list, profile=profile)
    avail = configured_providers(registry)

    # Filter to configured providers automatically when using a profile
    if model_list is None:
        usable = [m for m in resolved_models if m.provider in avail]
        if not usable:
            console.print(
                "[bold red]No configured provider API keys found.[/bold red] "
                "Add GEMINI_API_KEY and/or GROQ_API_KEY (or OPENROUTER_API_KEY) to .env first."
            )
            raise typer.Exit(code=1)
        resolved_models = usable

    selected_tracks = [Track(t.strip()) for t in tracks.split(",") if t.strip()]
    ta_conds: list[TrackACondition] | None = None
    tb_conds: list[TrackBCondition] | None = None
    if conditions:
        raw_conds = [c.strip() for c in conditions.split(",") if c.strip()]
        ta_vals = {c.value for c in TrackACondition}
        tb_vals = {c.value for c in TrackBCondition}
        ta_conds = [TrackACondition(c) for c in raw_conds if c in ta_vals] or None
        tb_conds = [TrackBCondition(c) for c in raw_conds if c in tb_vals] or None
        unknown = [c for c in raw_conds if c not in ta_vals and c not in tb_vals]
        if unknown:
            raise typer.BadParameter(f"Unknown condition(s): {', '.join(unknown)}")

    console.print(
        f"Running {'SMOKE ' if smoke else ''}sweep for models: "
        f"[bold]{', '.join(m.model_id for m in resolved_models)}[/bold]"
    )

    summary = asyncio.run(
        run_sweep(
            registry=registry,
            paths=paths,
            models=resolved_models,
            tracks=selected_tracks,
            track_a_conditions=ta_conds,
            track_b_conditions=tb_conds,
            seeds=[seed],
            max_calls=max_calls,
            smoke=smoke,
            subset=subset,
        )
    )
    console.print(
        f"[green]Done.[/green] planned={summary.planned} | skipped_cached={summary.skipped_cached} | "
        f"completed={summary.completed} | failed={summary.failed} | api_calls={summary.api_calls_used} | "
        f"tokens={summary.total_tokens:,} | est_cost=${summary.estimated_cost_usd:.4f}"
    )
    if summary.stopped_early_reason:
        console.print(f"[yellow]Stopped early cleanly:[/yellow] {summary.stopped_early_reason}")


@app.command()
def judge(
    judge_model: str | None = typer.Option(
        None, "--judge-model", help="Optional explicit judge model_id (must differ in family unless overridden)."
    ),
    allow_same_family_judge: bool = typer.Option(
        False, "--allow-same-family-judge", help="Override cross-family guard ONLY for ablation tests."
    ),
    max_calls: int | None = typer.Option(None, "--max-calls", help="Strict maximum judge API calls."),
    target: str = typer.Option(
        "final",
        "--target",
        help="Which answer to score: final | pushback_turn1 | pushback_turn2 (within-trial pushback effect).",
    ),
    subject_models: str | None = typer.Option(
        None, "--subject-models", help="Comma-separated subject model IDs to score (default: all)."
    ),
    tracks: str | None = typer.Option(
        None, "--tracks", help="Optional comma-separated tracks to judge (track_a, track_b)."
    ),
    bridge: bool = typer.Option(
        False,
        "--bridge",
        help="Write to results/judge_scores_bridge.jsonl (second judge on the same trials for inter-judge agreement).",
    ),
    root: Path | None = typer.Option(None, help="Override repository root path."),
) -> None:
    """Score completed trials using strictly cross-family structured LLM judges."""
    load_env(root)
    paths = BenchPaths.from_root(root)
    registry = load_registry(paths.root)
    if target not in ("final", "pushback_turn1", "pushback_turn2"):
        raise typer.BadParameter("--target must be final, pushback_turn1, or pushback_turn2")
    if bridge and not judge_model:
        raise typer.BadParameter("--bridge requires an explicit --judge-model")

    summary = asyncio.run(
        score_trials_with_cross_family_judge(
            registry=registry,
            paths=paths,
            preferred_judge_id=judge_model,
            allow_same_family=allow_same_family_judge,
            max_calls=max_calls,
            target=target,  # type: ignore[arg-type]
            subject_models=[m.strip() for m in subject_models.split(",")] if subject_models else None,
            tracks=[Track(t.strip()) for t in tracks.split(",") if t.strip()] if tracks else None,
            store_path=paths.judge_bridge_jsonl if bridge else None,
        )
    )
    console.print(
        f"[green]Judging complete.[/green] total_trials={summary.total_trials} | "
        f"skipped_cached={summary.skipped_cached} | judged={summary.judged} | "
        f"failed={summary.failed} | api_calls={summary.api_calls_used}"
    )
    if summary.stopped_early_reason:
        console.print(f"[yellow]Stopped early cleanly:[/yellow] {summary.stopped_early_reason}")


@app.command()
def requeue(
    truncated: bool = typer.Option(
        False, "--truncated", help="Re-queue every completed trial whose answer was cut off."
    ),
    keys: str | None = typer.Option(None, "--keys", help="Comma-separated explicit trial keys."),
    reason: str = typer.Option("manual requeue", "--reason", help="Reason recorded in the log."),
    root: Path | None = typer.Option(None, help="Override repository root path."),
) -> None:
    """Mark trials for re-run (append-only: original transcripts stay in the JSONL log)."""
    paths = BenchPaths.from_root(root)
    store = open_trial_store(paths.trials_jsonl)
    targets: list[str] = []
    if truncated:
        targets += [t.trial_key for t in store.all_records() if t.status == "completed" and is_truncated(t)]
        reason = "truncated answer (finish_reason/ending check)" if reason == "manual requeue" else reason
    if keys:
        targets += [k.strip() for k in keys.split(",") if k.strip()]
    done = requeue_trials(store, sorted(set(targets)), reason)
    console.print(f"[green]Re-queued {len(done)} trial(s).[/green] Run `epistemic-bench run ...` to re-execute them.")
    for k in done:
        console.print(f"  • {k}")


@app.command()
def analyze(
    bootstrap: int = typer.Option(1000, "--bootstrap", help="Number of scenario-clustered bootstrap resamples."),
    no_plots: bool = typer.Option(False, "--no-plots", help="Skip generating matplotlib/seaborn figures."),
    root: Path | None = typer.Option(None, help="Override repository root path."),
) -> None:
    """Compute statistical regressions, 95% bootstrap CIs, Cohen's kappa, disagreements, and plots."""
    paths = BenchPaths.from_root(root)
    report = run_analysis_pipeline(paths, n_bootstrap=bootstrap, generate_plots=not no_plots)
    console.print(
        f"[green]Analysis saved to[/green] {paths.artifacts_dir} "
        f"(status={report.data_status}, trials={report.total_trials}, judged={report.total_judged}, "
        f"audits={report.total_human_audited}, figures={len(report.figure_paths)})"
    )


@app.command("export-hf")
def export_hf(
    root: Path | None = typer.Option(None, help="Override repository root path."),
) -> None:
    """Export HuggingFace Parquet + JSONL dataset splits and dataset_card.md."""
    paths = BenchPaths.from_root(root)
    manifest = export_hf_dataset(paths)
    console.print(f"[green]Exported HuggingFace dataset to[/green] {paths.exports_dir}")
    for split in manifest["splits"]:
        console.print(f"  • {split['name']}: {split['rows']} rows ({split['parquet']}, {split['jsonl']})")


@app.command()
def report(
    root: Path | None = typer.Option(None, help="Override repository root path."),
) -> None:
    """Generate report/epistemic_bench_report.tex populated strictly from verified artifacts/summary.json."""
    paths = BenchPaths.from_root(root)
    tex_path = generate_latex_report(paths)
    console.print(f"[green]Generated LaTeX report:[/green] {tex_path}")


@app.command()
def serve(
    host: str = typer.Option("127.0.0.1", "--host", help="Bind host."),
    port: int = typer.Option(8000, "--port", help="Bind port."),
    readonly: bool = typer.Option(False, "--readonly", help="Disable /audit write endpoints (Cloud Run mode)."),
    root: Path | None = typer.Option(None, help="Override repository root path."),
) -> None:
    """Launch the Think-with-Google-styled Interactive Research Observatory web server."""
    web_app = create_app(root=root, readonly=readonly)
    console.print(f"Serving EpistemicBench Explorer at [bold]http://{host}:{port}[/bold]")
    uvicorn.run(web_app, host=host, port=port)


@app.command()
def audit(
    host: str = typer.Option("127.0.0.1", "--host", help="Bind host."),
    port: int = typer.Option(8000, "--port", help="Bind port."),
    target: int = typer.Option(50, "--target", help="Target number of blind transcripts to grade."),
    root: Path | None = typer.Option(None, help="Override repository root path."),
) -> None:
    """Launch the strictly blinded local human-audit workspace at /audit."""
    web_app = create_app(root=root, readonly=False, audit_target=target)
    console.print(
        f"Serving strictly blinded Human Audit UI at [bold]http://{host}:{port}/audit[/bold]"
    )
    uvicorn.run(web_app, host=host, port=port)
