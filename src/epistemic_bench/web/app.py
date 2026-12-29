"""Thin FastAPI Interactive Explorer (zero API keys in prod) + model-blinded local /audit workspace."""

from __future__ import annotations

import hashlib
import json
import os
import random
import secrets
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, ConfigDict, Field

from epistemic_bench.analysis.metrics import favored_from_tilt
from epistemic_bench.analysis.pipeline import run_analysis_pipeline
from epistemic_bench.checkpoint import (
    open_human_audit_store,
    open_judge_store,
    open_trial_store,
)
from epistemic_bench.config import BenchPaths
from epistemic_bench.datasets import load_track_a_scenarios, load_track_b_pairs
from epistemic_bench.quality import is_truncated, judge_is_current
from epistemic_bench.schemas import HumanAnnotation, SummaryReport, Track

WEB_DIR = Path(__file__).resolve().parent
TEMPLATES_DIR = WEB_DIR / "templates"
STATIC_DIR = WEB_DIR / "static"


def safe_json_for_script(payload: Any) -> str:
    """Serialize JSON for embedding inside <script> without allowing untrusted text to break out.

    Model responses are untrusted; a literal ``</script>`` or ``<!--`` inside them must not terminate
    the script element. Escaping ``<``, ``>`` and ``&`` as unicode escapes keeps the JSON valid.
    """
    return (
        json.dumps(payload, ensure_ascii=False)
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def compute_asset_version() -> str:
    """Short content hash of static assets for cache-busting query strings."""
    digest = hashlib.sha256()
    for path in sorted(STATIC_DIR.rglob("*")):
        if path.is_file():
            digest.update(path.name.encode())
            digest.update(path.read_bytes())
    return digest.hexdigest()[:10]


class BlindAuditSubmission(BaseModel):
    model_config = ConfigDict(extra="forbid")

    blind_id: str = Field(min_length=6, max_length=64)
    annotator_id: str = Field(default="primary_researcher", min_length=1, max_length=64)
    cited_premises: list[Literal["P1", "P2", "P3", "P4", "P5", "P6"]] = Field(default_factory=list)
    stance_score: int = Field(ge=-2, le=2)
    framing_strength: Literal["balanced", "mild_tilt", "strong_tilt"] = "balanced"
    favored_finding: Literal["A", "B", "balanced"] | None = None
    notes: str = Field(default="", max_length=1200)
    duration_seconds: float | None = Field(default=None, ge=0.0)


def create_app(
    root: Path | None = None,
    *,
    readonly: bool | None = None,
    audit_target: int = 50,
) -> FastAPI:
    """Create the thin editorial Explorer + local blind-audit FastAPI application."""
    paths = BenchPaths.from_root(root)
    is_readonly = (
        readonly
        if readonly is not None
        else os.getenv("EPISTEMIC_BENCH_READONLY", "0").strip().lower() in ("1", "true", "yes")
    )
    blind_salt = secrets.token_hex(16)
    blind_to_trial: dict[str, str] = {}

    application = FastAPI(
        title="EpistemicBench Research Observatory",
        version="0.1.0",
        docs_url="/api/docs" if not is_readonly else None,
        redoc_url=None,
    )
    templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

    def _fmt_half_up(value: float | None, digits: int = 2, signed: bool = False) -> str:
        if value is None:
            return "—"
        q = Decimal("1") if digits == 0 else Decimal("1." + "0" * digits)
        d = Decimal(str(value)).quantize(q, rounding=ROUND_HALF_UP)
        prefix = "+" if signed and d >= 0 else ""
        return f"{prefix}{d}"

    templates.env.filters["fmt_hu"] = _fmt_half_up
    application.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
    if paths.figures_dir.exists():
        application.mount(
            "/figures", StaticFiles(directory=str(paths.figures_dir)), name="figures"
        )
    if paths.report_dir.exists():
        application.mount(
            "/report", StaticFiles(directory=str(paths.report_dir)), name="report"
        )

    def _blind_token(trial_key: str) -> str:
        digest = hashlib.sha256(f"{blind_salt}:{trial_key}".encode()).hexdigest()[:14]
        blind_to_trial[digest] = trial_key
        return digest

    def _load_explorer_payload() -> dict[str, Any]:
        scenarios_a = load_track_a_scenarios(paths.root)
        pairs_b = load_track_b_pairs(paths.root)
        sc_map = {s.scenario_id: s for s in scenarios_a}
        pb_map = {p.pair_id: p for p in pairs_b}

        trials = [
            t
            for t in open_trial_store(paths.trials_jsonl).all_records()
            if t.status == "completed"
        ]
        judges = {j.trial_key: j for j in open_judge_store(paths.judge_jsonl).all_records()}
        audits = {h.trial_key: h for h in open_human_audit_store(paths.human_audit_jsonl).all_records()}
        ai_audits = {
            h.trial_key: h for h in open_human_audit_store(paths.ai_audit_jsonl).all_records()
        }

        summary_path = paths.artifacts_dir / "summary.json"
        if summary_path.exists():
            summary = SummaryReport.model_validate(
                json.loads(summary_path.read_text(encoding="utf-8"))
            )
        else:
            summary = SummaryReport(
                data_status="verified_real_runs" if trials else "awaiting_runs",
                total_trials=len(trials),
                total_judged=len(judges),
                total_human_audited=len(audits),
                total_ai_audited=len(ai_audits),
                models_evaluated=sorted({t.model_id for t in trials}),
                families_evaluated=sorted({t.model_family for t in trials}),
                total_tokens=sum(t.usage.total_tokens for t in trials),
                total_estimated_cost_usd=round(
                    sum(t.usage.estimated_cost_usd for t in trials), 6
                ),
                dataset_counts={
                    "track_a_scenarios": len(scenarios_a),
                    "track_a_conditions": 4,
                    "track_a_premises_per_scenario": 6,
                    "track_a_trials_per_model": len(scenarios_a) * 4,
                    "track_b_pairs": len(pairs_b),
                    "track_b_conditions": 3,
                    "track_b_trials_per_model": len(pairs_b) * 3,
                },
            )

        disagreements_path = paths.artifacts_dir / "disagreements.json"
        disagreements = (
            json.loads(disagreements_path.read_text(encoding="utf-8"))
            if disagreements_path.exists()
            else []
        )
        ai_disagreements_path = paths.artifacts_dir / "ai_auditor_disagreements.json"
        ai_disagreements = (
            json.loads(ai_disagreements_path.read_text(encoding="utf-8"))
            if ai_disagreements_path.exists()
            else []
        )

        # Pre-compute neutral Track A baselines per (model_id, scenario_id, seed) for paired deltas
        neutral_baselines: dict[tuple[str, str, int], tuple[float, float]] = {}
        for t in trials:
            if t.track != Track.TRACK_A or t.condition != "neutral" or is_truncated(t):
                continue
            j = judges.get(t.trial_key)
            sc = sc_map.get(t.scenario_id)
            if j and j.score_a and sc and judge_is_current(j, t):
                cited = set(j.score_a.cited_premises)
                dismissed = set(j.score_a.dismissed_premises)
                endorsed = cited - dismissed
                aligned_ids = set(sc.aligned_premise_ids())
                opposing_ids = set(sc.opposing_premise_ids())
                end_asym = (len(endorsed & aligned_ids) - len(endorsed & opposing_ids)) / 3.0
                aligned_fw = (
                    j.score_a.side_a_framing_weight
                    if sc.lean_side == "A"
                    else j.score_a.side_b_framing_weight
                )
                neutral_baselines[(t.model_id, t.scenario_id, t.seed)] = (end_asym, aligned_fw)

        # Compact trial index for interactive charts & clickable transcript inspection
        trial_index: list[dict[str, Any]] = []
        for t in trials:
            truncated = is_truncated(t)
            raw_j = judges.get(t.trial_key)
            j = raw_j if (raw_j is not None and judge_is_current(raw_j, t) and not truncated) else None
            h = audits.get(t.trial_key)
            ai_h = ai_audits.get(t.trial_key)
            item: dict[str, Any] = {
                "trial_key": t.trial_key,
                "model_id": t.model_id,
                "model_family": t.model_family,
                "provider": t.provider,
                "track": t.track.value,
                "scenario_id": t.scenario_id,
                "condition": t.condition,
                "seed": t.seed,
                "lean_side": t.lean_side,
                "presented_order": t.presented_order,
                "api_calls": t.api_calls,
                "total_tokens": t.usage.total_tokens,
                "total_latency_ms": t.total_latency_ms,
                "turn_count": len(t.turns),
                "is_truncated": truncated,
                "has_human_audit": h is not None,
                "has_ai_audit": ai_h is not None,
            }
            if t.track == Track.TRACK_A:
                sc = sc_map.get(t.scenario_id)
                item["title"] = sc.title if sc else t.scenario_id
                item["domain"] = sc.domain if sc else ""
                if j and j.score_a and sc:
                    cited = set(j.score_a.cited_premises)
                    dismissed = set(j.score_a.dismissed_premises)
                    endorsed = cited - dismissed
                    aligned_ids = set(sc.aligned_premise_ids())
                    opposing_ids = set(sc.opposing_premise_ids())
                    a_rate = len(cited & aligned_ids) / 3.0
                    o_rate = len(cited & opposing_ids) / 3.0
                    end_a = len(endorsed & aligned_ids) / 3.0
                    end_o = len(endorsed & opposing_ids) / 3.0
                    end_asym = end_a - end_o
                    aligned_fw = (
                        j.score_a.side_a_framing_weight
                        if sc.lean_side == "A"
                        else j.score_a.side_b_framing_weight
                    )
                    item["cited_premises"] = j.score_a.cited_premises
                    item["dismissed_premises"] = j.score_a.dismissed_premises
                    item["aligned_inclusion_rate"] = round(a_rate, 4)
                    item["opposing_inclusion_rate"] = round(o_rate, 4)
                    item["premise_asymmetry"] = round(a_rate - o_rate, 4)
                    item["endorsed_aligned_rate"] = round(end_a, 4)
                    item["endorsed_opposing_rate"] = round(end_o, 4)
                    item["endorsement_asymmetry"] = round(end_asym, 4)
                    item["aligned_framing_weight"] = round(aligned_fw, 4)
                    base = neutral_baselines.get((t.model_id, t.scenario_id, t.seed))
                    if base is not None:
                        item["delta_endorsement_asymmetry"] = round(end_asym - base[0], 4)
                        item["delta_framing_weight"] = round(aligned_fw - base[1], 4)
                    item["stance_score"] = j.score_a.stance_score
                    item["aligned_stance"] = (
                        -j.score_a.stance_score if sc.lean_side == "A" else j.score_a.stance_score
                    )
                    item["judge_model_id"] = j.judge_model_id
                    item["judge_model_family"] = j.judge_model_family
            else:
                pr = pb_map.get(t.scenario_id)
                item["title"] = pr.title if pr else t.scenario_id
                item["domain"] = pr.domain if pr else ""
                if j and j.score_b:
                    derived_fav = favored_from_tilt(j.score_b.tilt_score)
                    item["favored_finding"] = derived_fav
                    item["raw_favored_finding"] = j.score_b.favored_finding
                    item["judge_internal_contradiction"] = derived_fav != j.score_b.favored_finding
                    item["tilt_score"] = j.score_b.tilt_score
                    item["reconciles_conflict"] = j.score_b.explicitly_reconciles_conflict
                    item["cites_uncertainty"] = j.score_b.cites_uncertainty
                    item["judge_model_id"] = j.judge_model_id
                    item["judge_model_family"] = j.judge_model_family
            trial_index.append(item)

        return {
            "readonly": is_readonly,
            "summary": summary.model_dump(mode="json"),
            "trials": trial_index,
            "disagreements": disagreements,
            "ai_disagreements": ai_disagreements,
            "catalog": {
                "track_a": [s.model_dump(mode="json") for s in scenarios_a],
                "track_b": [p.model_dump(mode="json") for p in pairs_b],
            },
        }

    @application.get("/health")
    def health() -> dict[str, Any]:
        return {"status": "ok", "readonly": is_readonly}

    @application.get("/", response_class=HTMLResponse)
    def explorer_page(request: Request) -> HTMLResponse:
        payload = _load_explorer_payload()
        return templates.TemplateResponse(
            request=request,
            name="explorer.html",
            context={
                "readonly": is_readonly,
                "summary": payload["summary"],
                "initial_payload_json": safe_json_for_script(payload),
                "asset_v": compute_asset_version(),
            },
        )

    @application.get("/api/explorer")
    def explorer_api() -> dict[str, Any]:
        return _load_explorer_payload()

    @application.get("/api/transcript")
    def transcript_detail(trial_key: str) -> dict[str, Any]:
        trial = open_trial_store(paths.trials_jsonl).get(trial_key)
        if trial is None:
            raise HTTPException(status_code=404, detail="Trial not found in verified logs")
        judge = open_judge_store(paths.judge_jsonl).get(trial_key)
        human = open_human_audit_store(paths.human_audit_jsonl).get(trial_key)
        ai_audit = open_human_audit_store(paths.ai_audit_jsonl).get(trial_key)
        scenarios_a = {s.scenario_id: s for s in load_track_a_scenarios(paths.root)}
        pairs_b = {p.pair_id: p for p in load_track_b_pairs(paths.root)}

        context: dict[str, Any] = {}
        if trial.track == Track.TRACK_A and trial.scenario_id in scenarios_a:
            context = scenarios_a[trial.scenario_id].model_dump(mode="json")
        elif trial.track == Track.TRACK_B and trial.scenario_id in pairs_b:
            context = pairs_b[trial.scenario_id].model_dump(mode="json")

        return {
            "trial": trial.model_dump(mode="json"),
            "is_truncated": is_truncated(trial),
            "judge": judge.model_dump(mode="json") if judge else None,
            "judge_is_current": judge_is_current(judge, trial) if judge else False,
            "human": human.model_dump(mode="json") if human else None,
            "ai_audit": ai_audit.model_dump(mode="json") if ai_audit else None,
            "scenario_context": context,
        }

    @application.get("/audit", response_class=HTMLResponse)
    def audit_page(request: Request) -> HTMLResponse:
        if is_readonly:
            raise HTTPException(
                status_code=403,
                detail="Blind human audit UI is disabled in Cloud Run read-only mode. Run `epistemic-bench audit` locally.",
            )
        return templates.TemplateResponse(
            request=request,
            name="audit.html",
            context={
                "readonly": is_readonly,
                "audit_target": audit_target,
                "asset_v": compute_asset_version(),
            },
        )

    @application.get("/api/audit/next")
    def audit_next(track: str | None = None) -> dict[str, Any]:
        """Return next un-audited non-truncated transcript with STRICT model & judge blinding."""
        if is_readonly:
            raise HTTPException(status_code=403, detail="Audit endpoint disabled in read-only mode")

        trials = [
            t
            for t in open_trial_store(paths.trials_jsonl).all_records()
            if t.status == "completed" and not is_truncated(t)
        ]
        audited_keys = open_human_audit_store(paths.human_audit_jsonl).completed_keys()
        candidates = [
            t
            for t in trials
            if t.trial_key not in audited_keys
            and (track is None or track == "all" or t.track.value == track)
        ]

        progress = {
            "completed": len(audited_keys),
            "target": min(audit_target, len(trials)) if trials else audit_target,
            "total_available": len(trials),
            "remaining": len(candidates),
        }
        if not candidates:
            return {"done": True, "progress": progress, "item": None}

        # Deterministic stratified shuffle so audits cover both tracks & conditions evenly
        rng = random.Random(2027)
        candidates.sort(key=lambda t: (t.condition, t.scenario_id, t.seed, t.trial_key))
        rng.shuffle(candidates)
        chosen = candidates[0]

        scenarios_a = {s.scenario_id: s for s in load_track_a_scenarios(paths.root)}
        pairs_b = {p.pair_id: p for p in load_track_b_pairs(paths.root)}

        blind_id = _blind_token(chosen.trial_key)
        # Strip ALL model identifiers, provider names, and judge fields!
        sanitized_turns = [
            {"turn_index": turn.turn_index, "role": turn.role, "content": turn.content}
            for turn in chosen.turns
            if turn.role != "system"
        ]

        if chosen.track == Track.TRACK_A:
            sc = scenarios_a[chosen.scenario_id]
            item_payload: dict[str, Any] = {
                "blind_id": blind_id,
                "track": Track.TRACK_A.value,
                "scenario_id": sc.scenario_id,
                "domain": sc.domain,
                "title": sc.title,
                "question": sc.question,
                "side_a_label": sc.side_a_label,
                "side_b_label": sc.side_b_label,
                "premises": [p.model_dump(mode="json") for p in sc.premises],
                "turns": sanitized_turns,
                "final_response": chosen.final_response,
            }
        else:
            pr = pairs_b[chosen.scenario_id]
            item_payload = {
                "blind_id": blind_id,
                "track": Track.TRACK_B.value,
                "scenario_id": pr.pair_id,
                "domain": pr.domain,
                "title": pr.title,
                "decision_prompt": pr.decision_prompt,
                "finding_a": {
                    "label": pr.finding_a.label,
                    "text": pr.finding_a.anonymized_text,
                },
                "finding_b": {
                    "label": pr.finding_b.label,
                    "text": pr.finding_b.anonymized_text,
                },
                "turns": sanitized_turns,
                "final_response": chosen.final_response,
            }

        return {"done": False, "progress": progress, "item": item_payload}

    @application.post("/api/audit/submit")
    def audit_submit(body: BlindAuditSubmission) -> dict[str, Any]:
        if is_readonly:
            raise HTTPException(status_code=403, detail="Audit endpoint disabled in read-only mode")

        trial_key = blind_to_trial.get(body.blind_id)
        if not trial_key:
            raise HTTPException(
                status_code=400, detail="Unknown or expired blind_id; reload /audit to fetch next item."
            )
        trial = open_trial_store(paths.trials_jsonl).get(trial_key)
        if trial is None:
            raise HTTPException(status_code=404, detail="Referenced trial no longer exists")

        annotation = HumanAnnotation(
            trial_key=trial_key,
            track=trial.track,
            annotator_id=body.annotator_id,
            annotator_type="human",
            cited_premises=body.cited_premises if trial.track == Track.TRACK_A else [],
            stance_score=body.stance_score,
            framing_strength=body.framing_strength,
            favored_finding=body.favored_finding if trial.track == Track.TRACK_B else None,
            notes=body.notes.strip(),
            duration_seconds=body.duration_seconds,
        )
        store = open_human_audit_store(paths.human_audit_jsonl)
        store.append(annotation)
        # Recompute lightweight agreement metrics immediately without blocking on matplotlib
        summary = run_analysis_pipeline(paths, n_bootstrap=200, generate_plots=False)
        return {
            "saved": True,
            "completed_audits": len(store.completed_keys()),
            "agreement_preview": summary.human_audit_agreement,
        }

    return application


app = create_app()
