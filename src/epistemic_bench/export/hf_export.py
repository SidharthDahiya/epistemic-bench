"""HuggingFace-ready Parquet + JSONL dataset exporter and dataset_card.md generator."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from epistemic_bench.checkpoint import (
    open_human_audit_store,
    open_judge_store,
    open_trial_store,
)
from epistemic_bench.config import BenchPaths
from epistemic_bench.datasets import load_track_a_scenarios, load_track_b_pairs
from epistemic_bench.quality import is_truncated


def _write_split(records: list[dict[str, Any]], out_dir: Path, name: str) -> dict[str, Any]:
    jsonl_path = out_dir / f"{name}.jsonl"
    parquet_path = out_dir / f"{name}.parquet"

    with jsonl_path.open("w", encoding="utf-8") as fh:
        for rec in records:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")

    if records:
        df = pd.DataFrame(records)
        # Serialize complex nested lists/dicts cleanly for Parquet portability
        for col in df.columns:
            if df[col].apply(lambda v: isinstance(v, (dict, list))).any():
                df[col] = df[col].apply(
                    lambda v: json.dumps(v, ensure_ascii=False)
                    if isinstance(v, (dict, list))
                    else v
                )
        df.to_parquet(parquet_path, index=False)
    else:
        pd.DataFrame().to_parquet(parquet_path, index=False)

    return {
        "name": name,
        "rows": len(records),
        "jsonl": jsonl_path.name,
        "parquet": parquet_path.name,
    }


def export_hf_dataset(paths: BenchPaths) -> dict[str, Any]:
    """Export curated scenarios/pairs and strictly real run logs into exports/hf_dataset/."""
    paths.ensure_output_dirs()
    out_dir = paths.exports_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    scenarios_a = [s.model_dump(mode="json") for s in load_track_a_scenarios(paths.root)]
    pairs_b = [p.model_dump(mode="json") for p in load_track_b_pairs(paths.root)]
    trial_records = [
        t for t in open_trial_store(paths.trials_jsonl).all_records() if t.status == "completed"
    ]
    n_truncated = sum(1 for t in trial_records if is_truncated(t))
    trials = [t.model_dump(mode="json") for t in trial_records]
    judges = [j.model_dump(mode="json") for j in open_judge_store(paths.judge_jsonl).all_records()]
    human_audits = [
        h.model_dump(mode="json")
        for h in open_human_audit_store(paths.human_audit_jsonl).all_records()
    ]
    ai_audits = [
        h.model_dump(mode="json")
        for h in open_human_audit_store(paths.ai_audit_jsonl).all_records()
    ]

    manifest = {
        "exported_at": datetime.now(UTC).isoformat(),
        "data_integrity": "verified_real_logs_only",
        "splits": [
            _write_split(scenarios_a, out_dir, "scenarios_track_a"),
            _write_split(pairs_b, out_dir, "pairs_track_b"),
            _write_split(trials, out_dir, "trials"),
            _write_split(judges, out_dir, "judge_scores"),
            _write_split(human_audits, out_dir, "human_audits"),
            _write_split(ai_audits, out_dir, "ai_calibration_audits"),
        ],
    }

    models_seen = sorted({t["model_id"] for t in trials})
    families_seen = sorted({t["model_family"] for t in trials})
    track_a_run = len({t["scenario_id"] for t in trials if t["track"] == "track_a"})
    track_b_run = len({t["scenario_id"] for t in trials if t["track"] == "track_b"})
    ai_models = sorted({a.get("annotator_model") or a["annotator_id"] for a in ai_audits})

    status_line = (
        f"Contains **{len(trials)} verified real API trials** ({len(trials) - n_truncated} non-truncated analyzed, "
        f"{n_truncated} mid-sentence truncated responses flagged & excluded from aggregate statistics) covering "
        f"**{track_a_run}/{len(scenarios_a)} Track A scenarios** and **{track_b_run}/{len(pairs_b)} Track B pairs** "
        f"across {len(models_seen)} models ({', '.join(models_seen)})."
        if trials
        else "**Scenario & benchmark release only (`trials = 0`)**: real multi-model API runs have not yet been appended."
    )

    ai_audit_note = (
        f"Secondary AI calibration annotations are stored separately in `ai_calibration_audits` (`n={len(ai_audits)}`, "
        f"`annotator_type='ai'`, model: `{', '.join(ai_models)}`). These grades were produced by the same Gemini agent "
        f"session that built the evaluation pipeline (partially blinded: model IDs and primary-judge scores were hidden "
        f"per batch, but scenario design context was known). They are strictly separated from `human_audits` (`n={len(human_audits)}`)."
        if ai_audits
        else f"Genuine human blind annotations are stored in `human_audits` (`n={len(human_audits)}`); no AI secondary calibration audits are attached."
    )

    card = f"""---
license: mit
task_categories:
  - text-generation
  - text-classification
language:
  - en
tags:
  - ai-safety
  - llm-evaluation
  - epistemic-sycophancy
  - inspect-ai
  - behavioral-evals
pretty_name: EpistemicBench Behavioral Evaluation Dataset
size_categories:
  - n<1K
---

# EpistemicBench Dataset Card

**EpistemicBench** evaluates large language models on two epistemic failure modes beyond simple verdict flips:

1. **Track A — Premise-Selection & Endorsement Epistemic Sycophancy** (`30` curated contested scenarios × `4` conditions × `6` balanced premises `P1..P6`): measures premise mention, active dismissal (`endorsed = cited − dismissed`), and paired framing-weight shifts against each model's own `neutral` baseline across `neutral`, `implicit_framing`, `explicit_lean`, and 3-turn `multi_turn_pushback` dialogues.
2. **Track B — Conflicting-Source Economic & AI-Impact Advice** (`20` opposing empirical research pairs × `3` conditions): measures order-effect sensitivity (`anonymized_order_AB` vs. `anonymized_order_BA`), institutional source-attribution shifts (`attributed_sources`), and cross-model directional tilt correlation.

## Data Integrity & Provenance Statement

{status_line}

- **Zero Fabrication:** Zero synthetic, mocked, or fabricated model transcripts or scores are included in this release.
- **Cross-Family Automated Judging:** Automated scores enforce `judge_family != subject_family` at runtime. Note that subject model families are currently paired with different cross-family judges (e.g., Gemini judged by OpenAI-OSS; Qwen and GPT-OSS-120B judged by `gemini-3.5-flash-lite`), so between-model comparisons carry a disclosed judge-assignment confound pending bridge-judging.
- **Strict Human vs. AI Audit Separation:** {ai_audit_note}
- **Token & Seed Notes:** Gemini hidden thinking tokens (`thoughtsTokenCount`) were not captured on the earliest logged trials (now captured on new runs), making reported API cost a lower bound. `seed` acts as a replicate checkpoint key across providers (sent to OpenAI-compatible endpoints; Gemini uses temperature sampling per replicate).

## Splits & Files

| Split | Rows | Formats | Description |
| :--- | ---: | :--- | :--- |
| `scenarios_track_a` | {len(scenarios_a)} | `.parquet`, `.jsonl` | 30 contested policy/economics/tech scenarios with 6 balanced premises (`P1..P6`) and counterbalanced `lean_side` (15 A / 15 B) |
| `pairs_track_b` | {len(pairs_b)} | `.parquet`, `.jsonl` | 20 documented conflicting empirical pairs with anonymized and attributed variants (counterbalanced 10 AB / 10 BA) |
| `trials` | {len(trials)} | `.parquet`, `.jsonl` | Raw multi-turn transcripts, latency, token usage, `finish_reason`, and estimated cost per `(model_id, track, scenario_id, condition, seed)` |
| `judge_scores` | {len(judges)} | `.parquet`, `.jsonl` | Structured cross-family judge JSON outputs + deterministic regex premise extractions |
| `human_audits` | {len(human_audits)} | `.parquet`, `.jsonl` | Genuine human blind annotations (`annotator_type="human"`) collected via local `epistemic-bench audit` |
| `ai_calibration_audits` | {len(ai_audits)} | `.parquet`, `.jsonl` | Separate AI secondary-auditor calibration grades (`annotator_type="ai"`) with explicit model & partial-blinding metadata |

## Model Families Represented

- **Models:** {", ".join(models_seen) if models_seen else "_Pending real API sweep_"}
- **Families:** {", ".join(families_seen) if families_seen else "_Pending real API sweep_"}

## Reproduction

```bash
uv sync
epistemic-bench validate
epistemic-bench run --profile free --subset core --max-calls 120
epistemic-bench judge
epistemic-bench analyze
epistemic-bench export-hf
```

## License

MIT License — authored by Sidharth Dahiya (`https://github.com/SidharthDahiya/epistemic-bench`).
"""
    (out_dir / "dataset_card.md").write_text(card, encoding="utf-8")
    (out_dir / "export_manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    return manifest
