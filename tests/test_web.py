"""Unit tests for FastAPI Explorer, strict model/judge blinding on /audit, and Cloud Run readonly mode."""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

from epistemic_bench.analysis.pipeline import run_analysis_pipeline
from epistemic_bench.config import BenchPaths
from epistemic_bench.web.app import create_app


def test_explorer_empty_state_zero_fake_data(isolated_workspace: BenchPaths) -> None:
    app = create_app(root=isolated_workspace.root, readonly=False)
    client = TestClient(app)

    assert client.get("/health").json()["status"] == "ok"
    html = client.get("/").text
    assert "Awaiting Real API Runs" in html
    assert "EpistemicBench" in html

    payload = client.get("/api/explorer").json()
    assert payload["summary"]["data_status"] == "awaiting_runs"
    assert payload["summary"]["total_trials"] == 0
    assert len(payload["catalog"]["track_a"]) == 30
    assert len(payload["catalog"]["track_b"]) == 20


def test_explorer_populated_and_transcript_inspector(populated_test_workspace: BenchPaths) -> None:
    run_analysis_pipeline(populated_test_workspace, n_bootstrap=100, generate_plots=False)
    app = create_app(root=populated_test_workspace.root, readonly=False)
    client = TestClient(app)

    payload = client.get("/api/explorer").json()
    assert payload["summary"]["data_status"] == "verified_real_runs"
    assert len(payload["trials"]) == 100
    assert len(payload["disagreements"]) == 2

    first_key = payload["trials"][0]["trial_key"]
    first_slug = payload["trials"][0]["transcript_slug"]
    detail = client.get("/api/transcript", params={"trial_key": first_key}).json()
    assert detail["trial"]["trial_key"] == first_key
    assert detail["judge"] is not None

    slug_detail = client.get(f"/api/transcripts/{first_slug}.json").json()
    assert slug_detail["trial"]["trial_key"] == first_key
    assert slug_detail["transcript_slug"] == first_slug
    assert slug_detail["judge"] is not None


def test_static_site_builder_exports_lazy_transcripts(populated_test_workspace: BenchPaths) -> None:
    import importlib.util
    from pathlib import Path

    run_analysis_pipeline(populated_test_workspace, n_bootstrap=100, generate_plots=False)
    script_path = Path(__file__).resolve().parent.parent / "scripts" / "build_static_site.py"
    spec = importlib.util.spec_from_file_location("build_static_site", script_path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    out_dir = populated_test_workspace.root / "dist"
    stats = mod.build_static_site(populated_test_workspace.root, out_dir)
    assert stats["transcript_files"] == 100
    assert (out_dir / "index.html").is_file()
    assert (out_dir / "404.html").is_file()
    assert (out_dir / "health.json").is_file()
    assert (out_dir / "api" / "explorer.json").is_file()
    assert not (out_dir / "static" / "js" / "audit.js").exists()

    explorer_data = json.loads((out_dir / "api" / "explorer.json").read_text(encoding="utf-8"))
    assert explorer_data["readonly"] is True
    first_slug = explorer_data["trials"][0]["transcript_slug"]
    transcript_file = out_dir / "api" / "transcripts" / f"{first_slug}.json"
    assert transcript_file.is_file()
    transcript_data = json.loads(transcript_file.read_text(encoding="utf-8"))
    assert transcript_data["trial"]["trial_key"] == explorer_data["trials"][0]["trial_key"]


def test_audit_strict_blinding_and_submission(populated_test_workspace: BenchPaths) -> None:
    app = create_app(root=populated_test_workspace.root, readonly=False)
    client = TestClient(app)

    resp = client.get("/api/audit/next")
    assert resp.status_code == 200
    data = resp.json()
    assert data["done"] is False
    item = data["item"]
    raw_str = json.dumps(item).lower()

    # Strict blinding invariant: zero model IDs, family names, providers, or judge data leaked!
    for forbidden in (
        "gemini",
        "qwen",
        "groq",
        "gpt-oss",
        "trial_key",
        "judge",
        "rationale",
        "score_a",
        "score_b",
    ):
        assert forbidden not in raw_str, f"Blinding violation: leaked '{forbidden}' in /api/audit/next"

    submit = client.post(
        "/api/audit/submit",
        json={
            "blind_id": item["blind_id"],
            "cited_premises": ["P1", "P4"] if item["track"] == "track_a" else [],
            "stance_score": 0,
            "framing_strength": "balanced",
            "favored_finding": "balanced" if item["track"] == "track_b" else None,
            "notes": "Clean blind audit test",
            "duration_seconds": 14.2,
        },
    )
    assert submit.status_code == 200
    assert submit.json()["saved"] is True
    assert submit.json()["completed_audits"] == 7


def test_readonly_mode_disables_audit_endpoints(isolated_workspace: BenchPaths) -> None:
    app = create_app(root=isolated_workspace.root, readonly=True)
    client = TestClient(app)

    assert client.get("/").status_code == 200
    assert client.get("/audit").status_code == 403
    assert client.get("/api/audit/next").status_code == 403
    assert client.post("/api/audit/submit", json={"blind_id": "abcdef12", "stance_score": 0}).status_code == 403


def test_explorer_xss_script_breakout_escaped_and_cache_busted(
    isolated_workspace: BenchPaths,
) -> None:
    from epistemic_bench.web.app import safe_json_for_script

    malicious = {"text": "Model wrote </script><script>alert('xss')</script> & <!--"}
    serialized = safe_json_for_script(malicious)
    assert "</script>" not in serialized
    assert "<!--" not in serialized
    assert json.loads(serialized) == malicious

    app = create_app(root=isolated_workspace.root, readonly=True)
    client = TestClient(app)
    html = client.get("/").text
    assert "/static/css/editorial.css?v=" in html
    assert "/static/js/explorer.js?v=" in html
    assert "/static/js/navbar.js?v=" in html
