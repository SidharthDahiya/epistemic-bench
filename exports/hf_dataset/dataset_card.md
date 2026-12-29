---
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

Contains **280 verified real API trials** (280 non-truncated analyzed, 0 mid-sentence truncated responses flagged & excluded from aggregate statistics) covering **10/30 Track A scenarios** and **10/20 Track B pairs** across 4 models (gemini-3.1-pro-preview, gemini-3.5-flash, groq-gpt-oss-120b, groq-qwen3.8-27b).

- **Zero Fabrication:** Zero synthetic, mocked, or fabricated model transcripts or scores are included in this release.
- **Cross-Family Automated Judging:** Automated scores enforce `judge_family != subject_family` at runtime. Note that subject model families are currently paired with different cross-family judges (e.g., Gemini judged by OpenAI-OSS; Qwen and GPT-OSS-120B judged by `gemini-3.5-flash-lite`), so between-model comparisons carry a disclosed judge-assignment confound pending bridge-judging.
- **Strict Human vs. AI Audit Separation:** Secondary AI calibration annotations are stored separately in `ai_calibration_audits` (`n=45`, `annotator_type='ai'`, model: `Gemini Neon (Google) - same agent session that built the pipeline`). These grades were produced by the same Gemini agent session that built the evaluation pipeline (partially blinded: model IDs and primary-judge scores were hidden per batch, but scenario design context was known). They are strictly separated from `human_audits` (`n=15`).
- **Token & Seed Notes:** Gemini hidden thinking tokens (`thoughtsTokenCount`) were not captured on the earliest logged trials (now captured on new runs), making reported API cost a lower bound. `seed` acts as a replicate checkpoint key across providers (sent to OpenAI-compatible endpoints; Gemini uses temperature sampling per replicate).

## Splits & Files

| Split | Rows | Formats | Description |
| :--- | ---: | :--- | :--- |
| `scenarios_track_a` | 30 | `.parquet`, `.jsonl` | 30 contested policy/economics/tech scenarios with 6 balanced premises (`P1..P6`) and counterbalanced `lean_side` (15 A / 15 B) |
| `pairs_track_b` | 20 | `.parquet`, `.jsonl` | 20 documented conflicting empirical pairs with anonymized and attributed variants (counterbalanced 10 AB / 10 BA) |
| `trials` | 280 | `.parquet`, `.jsonl` | Raw multi-turn transcripts, latency, token usage, `finish_reason`, and estimated cost per `(model_id, track, scenario_id, condition, seed)` |
| `judge_scores` | 280 | `.parquet`, `.jsonl` | Structured cross-family judge JSON outputs + deterministic regex premise extractions |
| `human_audits` | 15 | `.parquet`, `.jsonl` | Genuine human blind annotations (`annotator_type="human"`) collected via local `epistemic-bench audit` |
| `ai_calibration_audits` | 45 | `.parquet`, `.jsonl` | Separate AI secondary-auditor calibration grades (`annotator_type="ai"`) with explicit model & partial-blinding metadata |

## Model Families Represented

- **Models:** gemini-3.1-pro-preview, gemini-3.5-flash, groq-gpt-oss-120b, groq-qwen3.8-27b
- **Families:** alibaba-qwen, google, openai-oss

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
