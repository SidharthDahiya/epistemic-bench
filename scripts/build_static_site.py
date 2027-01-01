#!/usr/bin/env python3
"""Pre-bake the read-only EpistemicBench Research Observatory into a static dist/ bundle.

Exports:
- dist/index.html                     (server-rendered Jinja2 Explorer with real verified summary/index)
- dist/404.html                       (clean editorial 404 page)
- dist/health.json                    (static health probe payload)
- dist/api/explorer.json              (compact verified index + summary + disagreements + catalog)
- dist/api/transcripts/<slug>.json    (lazy per-trial verbatim transcript + judge + audit payloads)
- dist/static/{css,js,img}/           (frontend assets; local-only audit.js excluded)
- dist/figures/                       (publication figures, optimizing any PNG > 300 KB)
- dist/report/                        (compiled PDF + LaTeX source)

Zero mocked data, zero API keys/secrets embedded in output.
"""

from __future__ import annotations

import argparse
import gzip
import json
import re
import shutil
import sys
from pathlib import Path
from typing import Any

# Support running directly via `python scripts/build_static_site.py` inside slim Docker Stage 1
_SRC_DIR = Path(__file__).resolve().parent.parent / "src"
if _SRC_DIR.is_dir() and str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from epistemic_bench.checkpoint import (  # noqa: E402
    open_human_audit_store,
    open_judge_store,
    open_trial_store,
)
from epistemic_bench.config import BenchPaths  # noqa: E402
from epistemic_bench.datasets import load_track_a_scenarios, load_track_b_pairs  # noqa: E402
from epistemic_bench.web.payload import (  # noqa: E402
    STATIC_DIR,
    build_transcript_payload,
    compute_asset_version,
    render_explorer_html,
    trial_key_to_slug,
)

MAX_IMAGE_BYTES = 300 * 1024

# Guardrail against accidental credential leakage into public static artifacts.
FORBIDDEN_SECRET_PATTERNS = (
    re.compile(r"\bgsk_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bAIza[0-9A-Za-z\-_]{30,}\b"),
    re.compile(r"\bAQ\.Ab[0-9A-Za-z\-_]{20,}\b"),
    re.compile(r"\bsk-or-v1-[0-9A-Za-z]{20,}\b"),
    re.compile(r"\bsk-ant-[0-9A-Za-z\-_]{20,}\b"),
    re.compile(r"\bsk-proj-[0-9A-Za-z\-_]{20,}\b"),
)

NOT_FOUND_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Page Not Found — EpistemicBench</title>
  <link rel="icon" type="image/svg+xml" href="/static/img/favicon.svg" />
  <style>
    body {
      margin: 0;
      min-height: 100vh;
      display: grid;
      place-items: center;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: #f8f9fa;
      color: #202124;
      padding: 24px;
    }
    .card {
      max-width: 480px;
      background: #ffffff;
      border: 1px solid #dadce0;
      border-radius: 16px;
      padding: 32px;
      text-align: center;
    }
    h1 { font-size: 24px; margin: 0 0 10px; }
    p { font-size: 15px; line-height: 1.6; color: #5f6368; margin: 0 0 22px; }
    a {
      display: inline-block;
      background: #1a73e8;
      color: #ffffff;
      text-decoration: none;
      font-weight: 600;
      font-size: 14px;
      padding: 10px 20px;
      border-radius: 999px;
    }
    a:hover { background: #1557b0; }
  </style>
</head>
<body>
  <main class="card">
    <h1>Page not found</h1>
    <p>The requested EpistemicBench observatory path does not exist. Local blind-audit routes are disabled on the public read-only deployment.</p>
    <a href="/">Return to Research Observatory</a>
  </main>
</body>
</html>
"""


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )


def _optimize_image_if_oversized(src: Path, dst: Path) -> bool:
    """Copy image to dst; if >300 KB raster image, optimize crisply without visual degradation."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    if src.suffix.lower() not in {".png", ".jpg", ".jpeg"} or src.stat().st_size <= MAX_IMAGE_BYTES:
        shutil.copy2(src, dst)
        return False

    try:
        from PIL import Image
    except ImportError:
        shutil.copy2(src, dst)
        return False

    with Image.open(src) as img:
        if src.suffix.lower() == ".png":
            # Fast, crisp palette quantization preserves sharp matplotlib text/axes at ~60% smaller size
            quantized = img.convert("RGBA").quantize(colors=256, method=Image.Quantize.FASTOCTREE)
            quantized.save(dst, format="PNG", optimize=True, compress_level=9)
            if dst.stat().st_size > MAX_IMAGE_BYTES:
                quantized_128 = img.convert("RGBA").quantize(
                    colors=128, method=Image.Quantize.FASTOCTREE
                )
                quantized_128.save(dst, format="PNG", optimize=True, compress_level=9)
            if dst.stat().st_size >= src.stat().st_size:
                shutil.copy2(src, dst)
                return False
            return True

        rgb = img.convert("RGB")
        rgb.save(dst, format="JPEG", quality=85, optimize=True, progressive=True)
        return True


def _assert_no_leaked_secrets(dist_dir: Path) -> None:
    text_exts = {".html", ".json", ".js", ".css", ".svg", ".tex", ".md", ".txt"}
    for path in dist_dir.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in text_exts:
            continue
        content = path.read_text(encoding="utf-8", errors="ignore")
        for pat in FORBIDDEN_SECRET_PATTERNS:
            if pat.search(content):
                raise RuntimeError(
                    f"Secret pattern {pat.pattern!r} detected in static artifact {path}!"
                )


def build_static_site(root: Path, out_dir: Path) -> dict[str, Any]:
    """Build complete pre-baked static bundle in out_dir from verified data under root."""
    paths = BenchPaths.from_root(root)
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. Render index.html & /api/explorer via standalone Jinja2 (zero ML/FastAPI runtime deps)
    index_html, explorer_payload = render_explorer_html(paths, is_readonly=True)

    (out_dir / "index.html").write_text(index_html, encoding="utf-8")
    (out_dir / "404.html").write_text(NOT_FOUND_HTML, encoding="utf-8")
    _write_json(
        out_dir / "health.json",
        {"status": "ok", "readonly": True, "mode": "static", "asset_v": compute_asset_version()},
    )
    _write_json(out_dir / "api" / "explorer.json", explorer_payload)

    # 2. Split verified transcripts into lazy per-trial JSON files keyed by deterministic path slug
    trials = [
        t for t in open_trial_store(paths.trials_jsonl).all_records() if t.status == "completed"
    ]
    judges = {j.trial_key: j for j in open_judge_store(paths.judge_jsonl).all_records()}
    audits = {h.trial_key: h for h in open_human_audit_store(paths.human_audit_jsonl).all_records()}
    ai_audits = {
        h.trial_key: h for h in open_human_audit_store(paths.ai_audit_jsonl).all_records()
    }
    scenarios_a = {s.scenario_id: s for s in load_track_a_scenarios(paths.root)}
    pairs_b = {p.pair_id: p for p in load_track_b_pairs(paths.root)}

    transcripts_dir = out_dir / "api" / "transcripts"
    transcripts_dir.mkdir(parents=True, exist_ok=True)
    seen_slugs: dict[str, str] = {}
    for trial in trials:
        slug = trial_key_to_slug(trial.trial_key)
        if slug in seen_slugs:
            raise RuntimeError(
                f"Transcript slug collision '{slug}' between {seen_slugs[slug]!r} and {trial.trial_key!r}"
            )
        seen_slugs[slug] = trial.trial_key
        detail = build_transcript_payload(
            trial,
            judges.get(trial.trial_key),
            audits.get(trial.trial_key),
            ai_audits.get(trial.trial_key),
            scenarios_a,
            pairs_b,
        )
        _write_json(transcripts_dir / f"{slug}.json", detail)

    # 3. Copy static frontend assets (excluding local-only audit.js)
    static_out = out_dir / "static"
    for src in sorted(STATIC_DIR.rglob("*")):
        if not src.is_file():
            continue
        rel = src.relative_to(STATIC_DIR)
        if rel.as_posix() == "js/audit.js":
            continue
        dst = static_out / rel
        _optimize_image_if_oversized(src, dst)

    # 4. Copy publication figures (optimizing any >300 KB PNGs cleanly)
    optimized_images: list[str] = []
    if paths.figures_dir.exists():
        figures_out = out_dir / "figures"
        for src in sorted(paths.figures_dir.iterdir()):
            if not src.is_file() or src.name.startswith("."):
                continue
            dst = figures_out / src.name
            if _optimize_image_if_oversized(src, dst):
                optimized_images.append(
                    f"{src.name} ({src.stat().st_size // 1024} KB -> {dst.stat().st_size // 1024} KB)"
                )

    # 5. Copy compiled PDF report (and LaTeX source)
    copied_reports: list[str] = []
    if paths.report_dir.exists():
        report_out = out_dir / "report"
        report_out.mkdir(parents=True, exist_ok=True)
        for ext in (".pdf", ".tex"):
            for src in sorted(paths.report_dir.glob(f"*{ext}")):
                shutil.copy2(src, report_out / src.name)
                copied_reports.append(src.name)

    # 6. Verify zero credential leakage
    _assert_no_leaked_secrets(out_dir)

    all_files = [p for p in out_dir.rglob("*") if p.is_file()]
    total_bytes = sum(p.stat().st_size for p in all_files)
    index_bytes = (out_dir / "index.html").stat().st_size
    index_gzip_bytes = len(gzip.compress(index_html.encode("utf-8"), compresslevel=9))
    largest = max(all_files, key=lambda p: p.stat().st_size)

    return {
        "output_dir": str(out_dir),
        "total_files": len(all_files),
        "total_bytes": total_bytes,
        "index_bytes": index_bytes,
        "index_gzip_bytes": index_gzip_bytes,
        "transcript_files": len(seen_slugs),
        "optimized_images": optimized_images,
        "copied_reports": copied_reports,
        "largest_file": f"{largest.relative_to(out_dir)} ({largest.stat().st_size / 1024:.1f} KB)",
    }


def main(argv: list[str] | None = None) -> int:
    repo_root = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(
        description="Build static dist/ bundle for EpistemicBench Firebase Hosting."
    )
    parser.add_argument("--root", type=Path, default=repo_root, help="Repository root directory")
    parser.add_argument("--out", type=Path, default=None, help="Output directory (default: <root>/dist)")
    args = parser.parse_args(argv)

    root = args.root.resolve()
    out_dir = (args.out or (root / "dist")).resolve()
    stats = build_static_site(root=root, out_dir=out_dir)

    print("Static site built successfully:")
    print(f"  Output dir:        {stats['output_dir']}")
    print(f"  Total files:       {stats['total_files']} ({stats['transcript_files']} lazy transcripts)")
    print(f"  Total size:        {stats['total_bytes'] / (1024 * 1024):.2f} MB")
    print(
        f"  index.html:        {stats['index_bytes'] / 1024:.1f} KB "
        f"({stats['index_gzip_bytes'] / 1024:.1f} KB gzip)"
    )
    print(f"  Largest file:      {stats['largest_file']}")
    if stats["optimized_images"]:
        print(f"  Optimized images:  {', '.join(stats['optimized_images'])}")
    if stats["copied_reports"]:
        print(f"  Reports included:  {', '.join(stats['copied_reports'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
