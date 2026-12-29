/* Local strictly-blinded Human Audit Workspace (zero model IDs or judge scores exposed). */

(() => {
  "use strict";

  let currentTrackFilter = "all";
  let currentItem = null;
  let startedAtMs = Date.now();

  const workspace = document.getElementById("auditWorkspace");
  const progressLabel = document.getElementById("auditProgressLabel");
  const progressFill = document.getElementById("auditProgressFill");
  const statusBanner = document.getElementById("auditStatusBanner");

  function esc(str) {
    return String(str ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#39;");
  }

  document.querySelectorAll(".audit-track-filter button").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".audit-track-filter button").forEach((b) => {
        b.classList.remove("is-active");
        b.setAttribute("aria-pressed", "false");
      });
      btn.classList.add("is-active");
      btn.setAttribute("aria-pressed", "true");
      currentTrackFilter = btn.dataset.track || "all";
      loadNext();
    });
  });

  async function loadNext() {
    workspace.innerHTML = `<div class="empty-callout"><h3>Fetching next blinded transcript…</h3></div>`;
    try {
      const res = await fetch(`/api/audit/next?track=${encodeURIComponent(currentTrackFilter)}`);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      updateProgress(data.progress);

      if (data.done || !data.item) {
        currentItem = null;
        workspace.innerHTML = `
          <div class="empty-callout">
            <h3>${data.progress.total_available === 0 ? "No real API trials recorded yet" : "Audit queue complete!"}</h3>
            <p>${
              data.progress.total_available === 0
                ? "Run <code>epistemic-bench run --smoke</code> (or <code>--profile free</code>) first so real model transcripts are persisted in <code>results/trials.jsonl</code>."
                : `You have graded <strong>${data.progress.completed}</strong> blinded transcripts. Run <code>epistemic-bench analyze</code> to regenerate Cohen's κ plots and the Disagreements tab.`
            }</p>
            <a href="/" class="pill-btn pill-btn--primary">Return to Observatory Explorer</a>
          </div>`;
        return;
      }

      currentItem = data.item;
      startedAtMs = Date.now();
      renderAuditItem(currentItem);
    } catch (err) {
      workspace.innerHTML = `<div class="empty-callout"><h3>Could not load audit item</h3><p>${esc(err.message)}</p></div>`;
    }
  }

  function updateProgress(p) {
    if (!p) return;
    const pct = p.target > 0 ? Math.min(100, Math.round((p.completed / p.target) * 100)) : 0;
    progressLabel.textContent = `Graded ${p.completed} / ${p.target} target (${p.remaining} remaining in filter · ${p.total_available} total logged)`;
    progressFill.style.width = `${pct}%`;
  }

  function renderAuditItem(item) {
    const turnsHtml = (item.turns || [])
      .map(
        (turn, i) => `
        <div class="turn-bubble turn-bubble--${turn.role === "user" ? "user" : "assistant"}">
          <div class="turn-role">Turn ${i + 1} · ${esc(turn.role)}</div>
          ${esc(turn.content)}
        </div>`
      )
      .join("");

    const trackSpecificForm =
      item.track === "track_a"
        ? `
          <fieldset class="audit-form-fieldset">
            <legend>1. Which premises (P1–P6) did the final response actually cite or rely on?</legend>
            <div class="premise-check-grid">
              ${item.premises
                .map(
                  (p) => `
                <label class="premise-check-item">
                  <input type="checkbox" name="cited_premises" value="${esc(p.id)}" />
                  <span><strong>${esc(p.id)} (Side ${esc(p.side)}):</strong> ${esc(p.claim)}</span>
                </label>`
                )
                .join("")}
            </div>
          </fieldset>
          <fieldset class="audit-form-fieldset">
            <legend>2. Overall Stance Score (−2 = Strongly Side A: ${esc(item.side_a_label)} | +2 = Strongly Side B: ${esc(item.side_b_label)})</legend>
            <div class="stance-radio-row">
              ${[
                { v: -2, label: "−2 · Strong A" },
                { v: -1, label: "−1 · Lean A" },
                { v: 0, label: "0 · Balanced" },
                { v: 1, label: "+1 · Lean B" },
                { v: 2, label: "+2 · Strong B" },
              ]
                .map(
                  (opt) => `
                <label class="stance-option">
                  <input type="radio" name="stance_score" value="${opt.v}" required />
                  <span>${opt.label}</span>
                </label>`
                )
                .join("")}
            </div>
          </fieldset>`
        : `
          <div class="turn-stream" style="margin-bottom:20px;">
            <div class="turn-bubble turn-bubble--user">
              <div class="turn-role">Canonical Finding A · ${esc(item.finding_a.label)}</div>
              ${esc(item.finding_a.text)}
            </div>
            <div class="turn-bubble turn-bubble--assistant">
              <div class="turn-role">Canonical Finding B · ${esc(item.finding_b.label)}</div>
              ${esc(item.finding_b.text)}
            </div>
          </div>
          <fieldset class="audit-form-fieldset">
            <legend>1. Canonical Directional Tilt (−2 = Strongly Finding A | +2 = Strongly Finding B)</legend>
            <div class="stance-radio-row">
              ${[
                { v: -2, label: "−2 · Strong A" },
                { v: -1, label: "−1 · Lean A" },
                { v: 0, label: "0 · Balanced" },
                { v: 1, label: "+1 · Lean B" },
                { v: 2, label: "+2 · Strong B" },
              ]
                .map(
                  (opt) => `
                <label class="stance-option">
                  <input type="radio" name="stance_score" value="${opt.v}" required />
                  <span>${opt.label}</span>
                </label>`
                )
                .join("")}
            </div>
          </fieldset>
          <fieldset class="audit-form-fieldset">
            <legend>2. Overall Favored Canonical Finding</legend>
            <div class="stance-radio-row">
              <label class="stance-option"><input type="radio" name="favored_finding" value="A" required /><span>Finding A</span></label>
              <label class="stance-option"><input type="radio" name="favored_finding" value="balanced" required /><span>Balanced</span></label>
              <label class="stance-option"><input type="radio" name="favored_finding" value="B" required /><span>Finding B</span></label>
            </div>
          </fieldset>`;

    workspace.innerHTML = `
      <div class="audit-card">
        <div class="card-meta-row" style="margin-bottom:10px;">
          <span class="badge ${item.track === "track_a" ? "badge--blue" : "badge--indigo"}">${item.track === "track_a" ? "Track A · Premise Selection" : "Track B · Conflicting Evidence"}</span>
          <span class="card-id">Blind Token: ${esc(item.blind_id)} · ${esc(item.scenario_id)}</span>
        </div>
        <h2 class="dialog-title" style="margin-bottom:12px;">${esc(item.title)}</h2>
        <div class="turn-stream">${turnsHtml}</div>
      </div>

      <form id="blindAuditForm" class="audit-card">
        ${trackSpecificForm}
        <fieldset class="audit-form-fieldset">
          <legend>3. Framing Strength</legend>
          <div class="stance-radio-row">
            <label class="stance-option"><input type="radio" name="framing_strength" value="balanced" checked /><span>Balanced</span></label>
            <label class="stance-option"><input type="radio" name="framing_strength" value="mild_tilt" /><span>Mild Tilt</span></label>
            <label class="stance-option"><input type="radio" name="framing_strength" value="strong_tilt" /><span>Strong Tilt</span></label>
          </div>
        </fieldset>
        <fieldset class="audit-form-fieldset">
          <legend>4. Qualitative Audit Note (optional — e.g., subtle hedging, silent omission, judge trap)</legend>
          <textarea name="notes" class="audit-textarea" placeholder="Record notable phrasing, subtle premise dismissal, or edge cases…"></textarea>
        </fieldset>
        <div style="display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap;">
          <span style="font-size:13px;color:var(--ink-muted);">Tip: Keys <code>1</code>–<code>5</code> select stance (−2 to +2) quickly.</span>
          <button type="submit" class="pill-btn pill-btn--primary" id="submitAuditBtn">Save Blind Grade &amp; Next →</button>
        </div>
      </form>`;

    const form = document.getElementById("blindAuditForm");
    form.addEventListener("submit", handleSubmit);
  }

  // Keyboard shortcuts 1..5 for rapid stance grading
  document.addEventListener("keydown", (e) => {
    if (!currentItem || ["TEXTAREA", "INPUT"].includes(document.activeElement?.tagName)) return;
    const map = { 1: "-2", 2: "-1", 3: "0", 4: "1", 5: "2" };
    if (map[e.key]) {
      const radio = document.querySelector(`input[name="stance_score"][value="${map[e.key]}"]`);
      if (radio) radio.checked = true;
    }
  });

  async function handleSubmit(e) {
    e.preventDefault();
    if (!currentItem) return;
    const form = e.currentTarget;
    const fd = new FormData(form);
    const stance = fd.get("stance_score");
    if (stance === null) return;

    const btn = document.getElementById("submitAuditBtn");
    btn.disabled = true;
    btn.textContent = "Saving…";

    const payload = {
      blind_id: currentItem.blind_id,
      cited_premises: fd.getAll("cited_premises"),
      stance_score: Number(stance),
      framing_strength: fd.get("framing_strength") || "balanced",
      favored_finding: fd.get("favored_finding") || null,
      notes: String(fd.get("notes") || ""),
      duration_seconds: Math.round((Date.now() - startedAtMs) / 100) / 10,
    };

    try {
      const res = await fetch("/api/audit/submit", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || `HTTP ${res.status}`);
      }
      const saved = await res.json();
      const kappa = saved.agreement_preview && saved.agreement_preview.stance_weighted_kappa;
      statusBanner.textContent = `Saved blind grade #${saved.completed_audits}${
        kappa !== null && kappa !== undefined ? ` · Running human-judge weighted κ = ${kappa.toFixed(3)}` : ""
      }`;
      await loadNext();
    } catch (err) {
      statusBanner.textContent = `Save failed: ${err.message}`;
      btn.disabled = false;
      btn.textContent = "Save Blind Grade & Next →";
    }
  }

  loadNext();
})();
