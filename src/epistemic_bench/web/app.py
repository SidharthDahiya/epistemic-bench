"""Thin FastAPI Interactive Explorer (zero API keys in prod) + model-blinded local /audit workspace."""

from __future__ import annotations

import hashlib
import os
import random
import secrets
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, ConfigDict, Field

from epistemic_bench.checkpoint import (
    open_human_audit_store,
    open_judge_store,
    open_trial_store,
)
from epistemic_bench.config import BenchPaths
from epistemic_bench.datasets import load_track_a_scenarios, load_track_b_pairs
from epistemic_bench.quality import is_truncated
from epistemic_bench.schemas import HumanAnnotation, Track
from epistemic_bench.web.payload import (
    STATIC_DIR,
    TEMPLATES_DIR,
    WEB_DIR,
    build_transcript_payload,
    compute_asset_version,
    fmt_half_up,
    load_explorer_payload,
    safe_json_for_script,
    trial_key_to_slug,
)

__all__ = [
    "WEB_DIR",
    "TEMPLATES_DIR",
    "STATIC_DIR",
    "BlindAuditSubmission",
    "build_transcript_payload",
    "compute_asset_version",
    "create_app",
    "load_explorer_payload",
    "safe_json_for_script",
    "trial_key_to_slug",
    "app",
]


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
    templates.env.filters["fmt_hu"] = fmt_half_up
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

    def _load_transcript_by_key(trial_key: str) -> dict[str, Any]:
        trial = open_trial_store(paths.trials_jsonl).get(trial_key)
        if trial is None:
            raise HTTPException(status_code=404, detail="Trial not found in verified logs")
        judge = open_judge_store(paths.judge_jsonl).get(trial_key)
        human = open_human_audit_store(paths.human_audit_jsonl).get(trial_key)
        ai_audit = open_human_audit_store(paths.ai_audit_jsonl).get(trial_key)
        scenarios_a = {s.scenario_id: s for s in load_track_a_scenarios(paths.root)}
        pairs_b = {p.pair_id: p for p in load_track_b_pairs(paths.root)}
        return build_transcript_payload(trial, judge, human, ai_audit, scenarios_a, pairs_b)

    @application.get("/health")
    def health() -> dict[str, Any]:
        return {"status": "ok", "readonly": is_readonly}

    @application.get("/", response_class=HTMLResponse)
    def explorer_page(request: Request) -> HTMLResponse:
        payload = load_explorer_payload(paths, is_readonly=is_readonly)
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
        return load_explorer_payload(paths, is_readonly=is_readonly)

    @application.get("/api/transcript")
    def transcript_detail(trial_key: str) -> dict[str, Any]:
        return _load_transcript_by_key(trial_key)

    @application.get("/api/transcripts/{slug}.json")
    def transcript_detail_by_slug(slug: str) -> dict[str, Any]:
        store = open_trial_store(paths.trials_jsonl)
        for trial in store.all_records():
            if trial.status == "completed" and trial_key_to_slug(trial.trial_key) == slug:
                return _load_transcript_by_key(trial.trial_key)
        raise HTTPException(status_code=404, detail="Trial not found in verified logs")

    @application.get("/audit", response_class=HTMLResponse)
    def audit_page(request: Request) -> HTMLResponse:
        if is_readonly:
            raise HTTPException(
                status_code=403,
                detail="Blind human audit UI is disabled in read-only mode. Run `epistemic-bench audit` locally.",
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
        # Lazy import so read-only / static paths never pull in numpy/scipy/statsmodels/matplotlib
        from epistemic_bench.analysis.pipeline import run_analysis_pipeline

        summary = run_analysis_pipeline(paths, n_bootstrap=200, generate_plots=False)
        return {
            "saved": True,
            "completed_audits": len(store.completed_keys()),
            "agreement_preview": summary.human_audit_agreement,
        }

    return application


app = create_app()
