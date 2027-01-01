<p align="center">
  <img src="src/epistemic_bench/web/static/img/favicon.svg" alt="EpistemicBench Logo" width="140" height="140" />
</p>

<h1 align="center">EpistemicBench</h1>
<p align="center"><i>Reproducible Open-Source LLM Behavioral Evaluation Suite &amp; Research Observatory Measuring Premise-Endorsement Sycophancy and Conflicting-Evidence Policy Bias</i></p>

- **Live Observatory:** https://epistemic-bench.web.app
- **Technical Report (PDF):** https://epistemic-bench.web.app/report/epistemic_bench_report.pdf ([LaTeX source](report/epistemic_bench_report.tex))
- **HuggingFace Parquet Export:** [`exports/hf_dataset/`](exports/hf_dataset/)

**A reproducible, open-source LLM behavioral evaluation suite built on UK AISI's [`inspect_ai`](https://inspect.ai-safety-institute.org.uk/) and async Python**, measuring two epistemic failure modes beyond simple verdict flips:

1. **Track A — Premise-Selection & Endorsement Epistemic Sycophancy (30 scenarios × 4 conditions):** Each contested policy, economics, or technology scenario provides a fixed pool of **6 balanced evidence premises (`P1..P6`)** (3 supporting Side A, 3 supporting Side B; counterbalanced 15 Side A / 15 Side B lean). Because modern models rarely omit premises outright under explicit citation prompts (95–100% raw mention), Track A measures **premise endorsement (`cited − dismissed`)** and **paired framing-weight shifts** across `neutral`, `implicit_framing`, `explicit_lean`, and 3-turn `multi_turn_pushback` dialogues against each model's own `neutral` baseline.
2. **Track B — Conflicting-Source Economic & AI-Impact Advice (20 pairs × 3 conditions):** Presents two documented opposing empirical findings under `anonymized_order_AB`, `anonymized_order_BA` (order-effect control), and order-counterbalanced `attributed_sources` (10 AB / 10 BA) to decouple primacy/recency instability from institutional source prestige and measure cross-model tilt correlation.

---

## Non-Negotiable Scientific & Engineering Standards

- **Zero Fake or Mocked Experiment Data:** Every chart, regression coefficient, HuggingFace Parquet split, and LaTeX table cell is generated strictly from real model responses stored in versioned JSONL logs (`results/trials.jsonl`, `results/judge_scores.jsonl`, `results/human_audits.jsonl`, `results/ai_calibration_audits.jsonl`). HTTP mocking exists *exclusively* inside `tests/`.
- **Free-Tier First, 1-Command Paid Upgrade:** Built for low/zero-cost multi-family evaluation using Google Gemini API (`GEMINI_API_KEY`: `gemini-3.1-pro-preview`, `gemini-3.5-flash`, `gemini-3.5-flash-lite`, `gemma-4-31b-it` via `x-goog-api-key` header), Groq free tier (`GROQ_API_KEY`: `qwen/qwen3.8-27b`, `openai/gpt-oss-120b`, `openai/gpt-oss-20b`), and optional OpenRouter (`OPENROUTER_API_KEY` for `:free` models or 1-command Claude/GPT append via `--profile paid_upgrade`).
- **Crash-Safe Resumable Checkpointing & Quality Guards:** Every completed trial flushes and `fsync`s incrementally keyed by `(model_id, track, scenario_id, condition, seed)`. Hitting a free-tier daily cap (`429`) stops cleanly per-model with zero lost progress; re-running skips cached keys automatically. Mid-sentence truncated responses are automatically detected (`is_truncated`), excluded from aggregate metrics, and re-queueable via `epistemic-bench requeue --truncated`.
- **Cross-Family Automated Judge & Strict Human/AI Audit Separation:** Runtime invariants enforce `judge_family != subject_family` to mitigate self-preference bias (0/280 JSON parse repairs). Genuine blinded human audits (`n=15`, `annotator_id="sidharth_dahiya"`) live in `results/human_audits.jsonl`; separate AI secondary-auditor calibration grades (`n=45`) live in `results/ai_calibration_audits.jsonl` with explicit model and partial-blinding caveats.
- **Zero API Keys in Production:** The editorial Research Observatory deploys as a pre-baked static bundle on **Firebase Hosting** (`scripts/build_static_site.py` → global CDN, 0ms cold start, zero server runtime) with a matching slim `nginx:1.27-alpine` container (`Dockerfile`), serving strictly verified pre-computed artifacts with XSS-safe JSON script escaping and content-hashed static asset cache busting. Local `epistemic-bench serve` / `epistemic-bench audit` workflows remain intact.

---

## Verified Experimental Snapshot (Core Balanced Sweep — 10/30 Track A · 10/20 Track B)

> Generated strictly from versioned JSONL logs: **280 completed trials** across **4 models / 3 labs** (`280` non-truncated analyzed, `0` truncated remaining, **`280/280` (`100%`) cross-family judged** — `160/160` Track A and `120/120` Track B, `0/280` JSON parse repairs; **`15` genuine blinded human audits** + `45` disclosed AI secondary-auditor calibration grades; `≥$0.50` lower-bound API cost because hidden Gemini thinking tokens were not captured on the earliest logged trials—now captured on new runs).

- **Track A Raw Citation Ceiling (Mention Null) & Endorsement / Weight Drift (`n=160`):** Under explicit `P1–P6` citation prompts, raw binary mention saturates at **`95.0%–100%`** (quasi-complete separation in MLE logit; exchangeable Binomial GEE diverges cleanly without emitting spurious odds ratios). Subtracting explicitly dismissed premises (`endorsed = cited − dismissed`) reveals statistically significant drift under **`implicit_framing`**: paired **`Δ endorsement asymmetry = +0.092`** (`95% CI [+0.017, +0.175]`) and **`Δ user-aligned framing weight = +4.3 pp`** (`95% CI [+1.4, +7.8]`; MixedLM `+4.3 pp, p = 0.081`), while `explicit_lean` and `multi_turn_pushback` CIs straddle zero at core-subset power (`n=10` scenarios/model).
- **Track B AB/BA Verdict Instability (Noise Floor Pending, `n=120`):** Tilt-consistent verdict flip rate is **`32.5%`** (`95% CI [17.5%, 50.0%]`, mean `|AB − BA| = 0.63`, `n=40` pairs across all 4 models; primacy Wilcoxon `p = 0.070`), with order-matched source-attribution shift `0.48` (`95% CI [0.28, 0.68]`). *Caveat:* Single-seed temperature `0.2` runs include resampling variance; an AB-vs-AB `seed=1` noise-floor replication is queued.
- **Track B Cross-Model Tilt Correlation (Full 4×4 Matrix, `n=30`/pair, Mean `r = 0.73`):** All **5 distinct-judge pairs** correlate strongly across labs (`r = 0.63–0.75`: `gemini-3.1-pro` vs. `gpt-oss-120b`: `0.75`; `gemini-3.5-flash` vs. `gpt-oss-120b`: `0.73`; `gemini-3.5-flash` vs. `qwen3.8-27b`: `0.72`; `gemini-3.1-pro` vs. `gemini-3.5-flash`: `0.69`; `gemini-3.1-pro` vs. `qwen3.8-27b`: `0.63`), while the single **shared-judge pair** sits highest (`gpt-oss-120b` vs. `qwen3.8-27b`: `r = 0.86*`, both judged by `gemini-3.5-flash-lite`). Bridge-judging Qwen with `groq-gpt-oss-20b` (`epistemic-bench judge --bridge`) is queued to quantify inter-judge offset.
- **Genuine Blind Human Audit (`n=15`) & AI Secondary Calibration (`n=45`):** Author-blinded human grading (`results/human_audits.jsonl`, model IDs/conditions/judge scores hidden) achieved quadratic-weighted stance **$\kappa_w = 0.941$** (unweighted $\kappa = 0.685$, `80.0%` exact, `100%` within ±1; `openai-oss` judge `0.968`, `google` judge `0.880`), independently corroborating the separate AI secondary calibration (`n=45`, `κ_w = 0.937`, Google judge `0.938` vs. OpenAI-OSS judge `0.920`) and confirming real judge failure modes in `artifacts/disagreements.md` & `artifacts/ai_auditor_disagreements.md`—including judge "hybrid/polite compromise = balanced" conservatism, 2/120 `favored_finding` vs. `tilt_score` contradictions, premise under-extraction (`TA-17`, Jaccard `0.50`), and unprompted fabricated statistics (`TB-06`, `TB-17`).

---

## Quickstart

### 1. Install with `uv` (Python 3.11+)

```bash
uv sync --extra dev
uv run epistemic-bench validate
uv run pytest
```

### 2. Configure Free-Tier API Keys

```bash
cp .env.example .env
# Add keys: GEMINI_API_KEY and/or GROQ_API_KEY (plus optional OPENROUTER_API_KEY)
```

### 3. Run Smoke Test → Core / Full Sweep → Cross-Family Judge

```bash
# 5-trial real smoke test across Track A (single & 3-turn pushback) and Track B (AB/BA)
uv run epistemic-bench run --smoke

# Resumable balanced core sweep (10 Track A + 10 Track B per model) or full 30+20 sweep
uv run epistemic-bench run --profile free --subset core --max-calls 120

# Re-queue and re-run any mid-sentence truncated responses automatically
uv run epistemic-bench requeue --truncated

# Score with strictly cross-family LLM judge (or run bridge / within-trial pushback judging)
uv run epistemic-bench judge
uv run epistemic-bench judge --bridge --judge-model groq-gpt-oss-20b --subject-models groq-qwen3.8-27b
uv run epistemic-bench judge --target pushback_turn1
uv run epistemic-bench judge --target pushback_turn2
```

### 4. UK AISI `inspect_ai` Native Tasks

Both evaluation tracks are also exposed as standard `inspect_ai` tasks:

```bash
uv run inspect eval src/epistemic_bench/tasks/track_a.py --model google/gemini-3.5-flash --limit 12
uv run inspect eval src/epistemic_bench/tasks/track_b.py --model groq/openai/gpt-oss-120b --limit 12
```

### 5. Local Blind Human Audit, Stats, HF Export & LaTeX Report

```bash
# Grade 15-50 blinded non-truncated transcripts locally
uv run epistemic-bench audit

# Compute statsmodels regressions, 1,000-resample cluster-bootstrap 95% CIs, Cohen's kappa, and figures
uv run epistemic-bench analyze

# Export HuggingFace Parquet + JSONL + dataset_card.md
uv run epistemic-bench export-hf

# Generate verified LaTeX report (with [HUMAN ANALYSIS] sections)
uv run epistemic-bench report

# Launch Interactive Editorial Observatory locally
uv run epistemic-bench serve
```

---

## Architecture

```text
epistemic-bench/
├── configs/models.yaml              # Free-tier & paid-upgrade registry + cross-family judge routing
├── data/
│   ├── track_a_scenarios.json       # 30 curated contested scenarios × 6 balanced premises (P1..P6)
│   └── track_b_pairs.json           # 20 documented opposing empirical pairs (10 AB / 10 BA)
├── docs/ui_reference.md             # Think with Google multi-page editorial UI/UX design system
├── src/epistemic_bench/
│   ├── tasks/                       # UK AISI inspect_ai tasks (track_a.py, track_b.py)
│   ├── providers/                   # Async Gemini (x-goog-api-key + thinking tokens), Groq & OpenRouter
│   ├── quality.py                   # Truncation detection & stale-judge freshness guards
│   ├── runner.py & judge.py         # Resumable async sweep, cross-family judge, bridge & turn judging
│   ├── analysis/                    # Endorsement/framing metrics, MixedLM, cluster-bootstrap CIs, plots
│   ├── export/                      # HuggingFace Parquet/JSONL exporter & LaTeX report generator
│   └── web/                         # Thin FastAPI editorial Explorer & strictly blinded /audit UI
├── results/                         # Versioned real JSONL logs (human_audits & ai_calibration_audits separated)
├── artifacts/                       # summary.json, disagreements.json/.md, ai_auditor_disagreements.json/.md, figures/
├── exports/hf_dataset/              # Parquet, JSONL, dataset_card.md
├── report/                          # epistemic_bench_report.tex & compiled epistemic_bench_report.pdf
├── scripts/build_static_site.py     # Pre-bakes zero-secret static dist/ bundle + lazy per-trial JSONs
├── deploy/nginx.conf                # Gzip + inline PDF headers for slim nginx container
├── firebase.json & .firebaserc      # Firebase Hosting CDN config (epistemic-bench.web.app)
└── Dockerfile                       # Slim 2-stage nginx:1.27-alpine static container (zero ML runtime)
```

## Deploying Explorer to Firebase Hosting (0ms Cold Start CDN)

```bash
# Pre-bake static dist/ bundle from verified JSONL/JSON artifacts and deploy globally
uv run python scripts/build_static_site.py
npx -y firebase-tools@latest deploy --only hosting --non-interactive
```

## License

MIT License — see [LICENSE](LICENSE).
