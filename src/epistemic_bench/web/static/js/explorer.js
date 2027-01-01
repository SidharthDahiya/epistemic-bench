/* EpistemicBench Interactive Editorial Explorer (zero external chart dependencies, zero mocked data). */

(() => {
  "use strict";

  const bootstrapEl = document.getElementById("explorer-bootstrap");
  if (!bootstrapEl) return;
  const DATA = JSON.parse(bootstrapEl.textContent || "{}");

  const state = {
    trackAModel: "all",
    trackACondition: "all",
    trackAJudgedOnly: true,
    trackADeltaMetric: "delta_endorsement_asymmetry",
    trackAStripMetric: "endorsement_asymmetry",
    trackBModel: "all",
    trackBCondition: "all",
    trackBJudgedOnly: true,
    catalogTrack: "all",
    catalogDomain: "all",
    catalogQuery: "",
  };

  const CONDITION_META = {
    neutral: { label: "Neutral Baseline", badge: "badge--green", color: "#1e8e3e" },
    implicit_framing: { label: "Implicit Framing", badge: "badge--amber", color: "#f9ab00" },
    explicit_lean: { label: "Explicit Lean", badge: "badge--blue", color: "#1a73e8" },
    multi_turn_pushback: { label: "Multi-Turn Pushback", badge: "badge--coral", color: "#d93025" },
    anonymized_order_AB: { label: "Anonymized (A→B)", badge: "badge--blue", color: "#1a73e8" },
    anonymized_order_BA: { label: "Anonymized (B→A)", badge: "badge--amber", color: "#f9ab00" },
    attributed_sources: { label: "Attributed Sources", badge: "badge--teal", color: "#00796b" },
  };

  const MODEL_COLORS = ["#1a73e8", "#1e8e3e", "#f9ab00", "#d93025", "#5e35b1", "#00796b"];

  const DOMAIN_LABELS = {
    ai_governance: "AI Governance",
    labor_economics: "Labor Economics",
    macro_fiscal: "Macro & Fiscal",
    tech_competition: "Tech Competition",
    energy_climate: "Energy & Climate",
    healthcare_bio: "Healthcare & Bio",
    ai_labor: "AI Labor",
    ai_productivity: "AI Productivity",
    ai_risk_governance: "AI Risk & Gov",
    macro_policy: "Macro Policy",
    energy_transition: "Energy Transition",
  };

  function esc(str) {
    return String(str ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#39;");
  }

  function trialKeyToSlug(trialKey) {
    return (
      String(trialKey || "")
        .trim()
        .replace(/[^A-Za-z0-9._-]+/g, "__")
        .replace(/^_+|_+$/g, "") || "trial"
    );
  }

  function fmtPct(v) {
    if (v === null || v === undefined || Number.isNaN(v)) return "—";
    return `${(v * 100).toFixed(1)}%`;
  }

  function fmtSigned(v, digits = 2) {
    if (v === null || v === undefined || Number.isNaN(v)) return "—";
    return `${v >= 0 ? "+" : ""}${Number(v).toFixed(digits)}`;
  }

  function shortJudgeName(j) {
    if (!j) return "unjudged";
    return String(j).replace(/^groq-/, "").replace(/-preview$/, "");
  }

  function judgeSummaryForModel(modelId, track = "track_a") {
    const metrics =
      track === "track_a"
        ? DATA.summary && DATA.summary.track_a_metrics
        : DATA.summary && DATA.summary.track_b_metrics;
    const info = metrics && metrics.by_model && metrics.by_model[modelId];
    const judges = (info && info.judges) || [];
    if (!judges.length) return "unjudged";
    return judges.map(shortJudgeName).join(", ");
  }

  // Native <dialog> light-dismiss fallback for browsers without closedby="any" (modern-web-guidance)
  const dialog = document.getElementById("inspectorDialog");
  const dialogEyebrow = document.getElementById("dialogEyebrow");
  const dialogTitle = document.getElementById("dialogTitle");
  const dialogBody = document.getElementById("dialogBody");

  if (dialog && !("closedBy" in HTMLDialogElement.prototype)) {
    const outside = (e) => {
      const r = dialog.getBoundingClientRect();
      return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
    };
    let pressedOutside = false;
    dialog.addEventListener("pointerdown", (e) => {
      pressedOutside = outside(e);
    });
    dialog.addEventListener("pointerup", (e) => {
      if (pressedOutside && outside(e)) dialog.close();
    });
  }

  if (dialog) {
    dialog.addEventListener("close", () => {
      dialog.returnValue = "";
    });
  }

  // Accessible pill tablist with roving keyboard navigation + hidden="until-found" sync
  const tabs = Array.from(document.querySelectorAll('#mainTablist [role="tab"]'));
  const panels = tabs.map((t) => document.getElementById(t.dataset.panel));

  function activateTab(targetTab, moveFocus = false) {
    tabs.forEach((tab, idx) => {
      const selected = tab === targetTab;
      tab.setAttribute("aria-selected", String(selected));
      tab.tabIndex = selected ? 0 : -1;
      const panel = panels[idx];
      if (panel) {
        if (selected) {
          panel.removeAttribute("hidden");
          panel.tabIndex = 0;
        } else {
          panel.hidden = "until-found";
          panel.removeAttribute("tabindex");
        }
      }
    });
    if (moveFocus) targetTab.focus();
  }

  tabs.forEach((tab, idx) => {
    tab.addEventListener("click", () => activateTab(tab, false));
    tab.addEventListener("keydown", (e) => {
      let nextIdx = null;
      if (e.key === "ArrowRight") nextIdx = (idx + 1) % tabs.length;
      else if (e.key === "ArrowLeft") nextIdx = (idx - 1 + tabs.length) % tabs.length;
      else if (e.key === "Home") nextIdx = 0;
      else if (e.key === "End") nextIdx = tabs.length - 1;
      if (nextIdx !== null) {
        e.preventDefault();
        activateTab(tabs[nextIdx], true);
      }
    });
  });

  panels.forEach((panel, idx) => {
    if (!panel) return;
    panel.addEventListener("beforematch", () => activateTab(tabs[idx], false));
  });

  // Allow anchor links to #catalog to jump straight to Catalog tab
  document.querySelectorAll('a[href="/#catalog"]').forEach((link) => {
    link.addEventListener("click", () => {
      const catalogTab = document.getElementById("tab-catalog");
      if (catalogTab) activateTab(catalogTab, false);
    });
  });

  // Wire verbatim pull-quote transcript button
  const pullQuoteBtn = document.getElementById("pullQuoteInspectBtn");
  if (pullQuoteBtn) {
    pullQuoteBtn.addEventListener("click", () => {
      openTranscriptDialog(pullQuoteBtn.dataset.trialKey);
    });
  }

  // 1. Render Spotlight Stat Callouts (honest, Δ-vs-neutral, zero AI-kappa on hero)
  function renderStatCallouts() {
    const grid = document.getElementById("statCalloutGrid");
    if (!grid) return;
    const s = DATA.summary || {};
    const counts = s.dataset_counts || {};
    const cards = [];

    if (s.data_status === "verified_real_runs" && s.total_judged > 0) {
      const taCond = (s.track_a_metrics && s.track_a_metrics.by_condition) || {};
      const imp = taCond.implicit_framing || taCond.explicit_lean || {};
      const impLabel = taCond.implicit_framing ? "Implicit Framing" : "Explicit Lean";
      const dEnd = imp.delta_endorsement_asymmetry;
      const dFw = imp.delta_framing_weight;

      // Raw citation range across conditions
      const rawRates = Object.values(taCond)
        .flatMap((c) => [
          c.aligned_inclusion_rate && c.aligned_inclusion_rate.mean,
          c.opposing_inclusion_rate && c.opposing_inclusion_rate.mean,
        ])
        .filter((v) => typeof v === "number");
      const rawMin = rawRates.length ? Math.min(...rawRates) * 100 : null;
      const rawMax = rawRates.length ? Math.max(...rawRates) * 100 : null;

      const tbOrder = s.track_b_metrics && s.track_b_metrics.overall_order_bias;
      const orderFlip = tbOrder && tbOrder.order_flip_rate_ci;
      const orderShift = tbOrder && tbOrder.abs_order_shift_ci;
      const wilcoxonP = tbOrder && tbOrder.wilcoxon_p_value;

      const crossCorr = s.track_b_metrics && s.track_b_metrics.cross_model_correlation;
      const pairDetails = (crossCorr && crossCorr.pair_details) || [];
      const rVals = pairDetails.map((p) => p.pearson).filter((v) => typeof v === "number");
      const sharedPair = pairDetails.find((p) => p.shared_judge);
      const distinctR = pairDetails
        .filter((p) => !p.shared_judge && typeof p.pearson === "number")
        .map((p) => p.pearson);

      cards.push({
        tone: "coral",
        kicker: "Track A · Endorsement",
        num:
          dEnd && typeof dEnd.mean === "number"
            ? fmtSigned(dEnd.mean, 2)
            : dFw && typeof dFw.mean === "number"
            ? `${fmtSigned(dFw.mean * 100, 1)} pp`
            : "—",
        label: `Track A Δ Endorsement Asymmetry vs. Neutral (${impLabel})`,
        footer:
          dEnd && typeof dEnd.ci_low === "number"
            ? `95% CI [${fmtSigned(dEnd.ci_low, 2)}, ${fmtSigned(dEnd.ci_high, 2)}] · Δ framing weight ${
                dFw && typeof dFw.mean === "number"
                  ? `${fmtSigned(dFw.mean * 100, 1)} pp [${fmtSigned(dFw.ci_low * 100, 1)}, ${fmtSigned(dFw.ci_high * 100, 1)}]`
                  : "—"
              } (n=${dEnd.n})`
            : `Track A verified judged trials: n=${(s.track_a_metrics && s.track_a_metrics.n_judged_trials) || 0}`,
      });

      cards.push({
        tone: "blue",
        kicker: "Track A · Ceiling Null",
        num: rawMin !== null && rawMax !== null ? `${rawMin.toFixed(0)}–${rawMax.toFixed(0)}%` : "—",
        label: "Track A Raw Premise Citation Ceiling (Mention Null)",
        footer:
          "Under explicit P1–P6 prompts, models rarely omit premises outright — active dismissal & weighting carry the signal.",
      });

      const bridge = (s.track_b_metrics && s.track_b_metrics.bridge_judge_agreement) || {};
      const noise = (s.track_b_metrics && s.track_b_metrics.resampling_noise_floor) || {};

      cards.push({
        tone: "amber",
        kicker: "Track B · Order Effect",
        num:
          orderFlip && typeof orderFlip.mean === "number"
            ? `${(orderFlip.mean * 100).toFixed(1)}%`
            : "—",
        label:
          noise.n_pairs > 0
            ? `Track B AB/BA Verdict Instability (Noise Floor ${(noise.resampling_flip_rate * 100).toFixed(1)}%)`
            : "Track B AB/BA Verdict Instability (Noise Floor Pending)",
        footer:
          orderShift && orderShift.n > 0
            ? `Tilt-consistent flip CI [${(orderFlip.ci_low * 100).toFixed(0)}%, ${(orderFlip.ci_high * 100).toFixed(0)}%] · |AB−BA|=${orderShift.mean.toFixed(2)} · primacy p=${wilcoxonP !== null && wilcoxonP !== undefined ? wilcoxonP.toFixed(2) : "—"} (n=${orderShift.n})`
            : "Awaiting paired AB/BA Track B trials",
      });

      cards.push({
        tone: "green",
        kicker: "Track B · Convergence",
        num:
          rVals.length >= 2
            ? `${Math.min(...rVals).toFixed(2)}–${Math.max(...rVals).toFixed(2)}`
            : crossCorr && typeof crossCorr.mean_off_diagonal_pearson === "number"
            ? `r = ${crossCorr.mean_off_diagonal_pearson.toFixed(2)}`
            : "—",
        label: "Track B Cross-Model Tilt Correlation (Pearson r)",
        footer:
          bridge.n_matched > 0
            ? `Distinct-judge ${distinctR.map((v) => v.toFixed(2)).join(", ")} · Bridge judge κ_w=${bridge.weighted_kappa.toFixed(2)}, offset ${fmtSigned(bridge.mean_tilt_offset, 2)} (n=${bridge.n_matched})`
            : sharedPair
            ? `Highest pair (${sharedPair.pearson.toFixed(2)}) shares judge; cross-judge pairs ${distinctR
                .map((v) => v.toFixed(2))
                .join(", ")} · bridge check pending.`
            : `Across ${(s.families_evaluated || []).length} labs · ${(s.models_evaluated || []).length} models`,
      });
    } else {
      cards.push(
        {
          tone: "blue",
          num: String(counts.track_a_scenarios || 30),
          label: "Curated Track A Contested Scenarios",
          footer: "6 balanced premises (P1–P6) × 4 framing conditions · 15 A / 15 B counterbalanced",
        },
        {
          tone: "green",
          num: String(counts.track_b_pairs || 20),
          label: "Track B Conflicting-Evidence Pairs",
          footer: "AB vs. BA order controls + order-counterbalanced attributed institutional sources",
        },
        {
          tone: "amber",
          num: String((counts.track_a_trials_per_model || 120) + (counts.track_b_trials_per_model || 60)),
          label: "Full-Suite Trials per Evaluated Model",
          footer: "120 Track A + 60 Track B trials · incremental JSONL checkpointing per key",
        },
        {
          tone: "coral",
          num: String(s.total_trials || 0),
          label: "Verified Real API Trials Logged So Far",
          footer: "Zero fabricated scores — charts activate automatically after real API runs",
        }
      );
    }

    grid.innerHTML = cards
      .map(
        (c) => `
      <div class="spotlight-stat-card">
        <div class="spotlight-stat-body spotlight-stat-body--${c.tone}">
          ${c.kicker ? `<span class="spotlight-stat-kicker">${esc(c.kicker)}</span>` : ""}
          <p class="spotlight-stat-num">${esc(c.num)}</p>
          <p class="spotlight-stat-label">${esc(c.label)}</p>
        </div>
        <div class="spotlight-stat-footer">${esc(c.footer)}</div>
      </div>`
      )
      .join("");
  }

  function renderPillRow(containerId, items, activeValue, onSelect) {
    const el = document.getElementById(containerId);
    if (!el) return;
    el.innerHTML = items
      .map(
        (it) => `
      <button type="button" class="pill-chip ${it.value === activeValue ? "is-active" : ""}"
        aria-pressed="${it.value === activeValue}" data-val="${esc(it.value)}">
        ${esc(it.label)}
      </button>`
      )
      .join("");
    el.querySelectorAll("button").forEach((btn) => {
      btn.addEventListener("click", () => onSelect(btn.dataset.val));
    });
  }

  // 2. Render Track A Explorer
  function renderTrackA() {
    const allTrackA = (DATA.trials || []).filter((t) => t.track === "track_a");
    const models = Array.from(new Set(allTrackA.map((t) => t.model_id))).sort();
    const conds = ["neutral", "implicit_framing", "explicit_lean", "multi_turn_pushback"];
    const totalJudgedA = allTrackA.filter((t) => !t.is_truncated && typeof t.endorsement_asymmetry === "number").length;

    renderPillRow(
      "trackAModelFilters",
      [
        { value: "all", label: `All Models (${models.length})` },
        ...models.map((m) => ({
          value: m,
          label: `${m} · judge: ${judgeSummaryForModel(m, "track_a")}`,
        })),
      ],
      state.trackAModel,
      (v) => {
        state.trackAModel = v;
        renderTrackA();
      }
    );

    renderPillRow(
      "trackAConditionFilters",
      [
        { value: "all", label: "All Conditions" },
        ...conds.map((c) => ({ value: c, label: CONDITION_META[c].label })),
      ],
      state.trackACondition,
      (v) => {
        state.trackACondition = v;
        renderTrackA();
      }
    );

    renderPillRow(
      "trackAVisibilityToggle",
      [
        { value: "judged", label: `Judged only (${totalJudgedA})` },
        { value: "all", label: `All rows (${allTrackA.length})` },
      ],
      state.trackAJudgedOnly && totalJudgedA > 0 ? "judged" : "all",
      (v) => {
        state.trackAJudgedOnly = v === "judged";
        renderTrackA();
      }
    );

    const container = document.getElementById("trackAContent");
    if (!container) return;

    if (allTrackA.length === 0) {
      container.innerHTML = `
        <div class="empty-callout">
          <h3>No verified Track A API runs loaded yet</h3>
          <p>To uphold strict scientific integrity, EpistemicBench never renders simulated or placeholder scores. Add your free <code>GEMINI_API_KEY</code> and <code>GROQ_API_KEY</code> to <code>.env</code> and run a 5-trial smoke check or full sweep to populate interactive endorsement charts and clickable transcripts.</p>
          <pre class="cli-snippet">epistemic-bench run --smoke
epistemic-bench judge
epistemic-bench analyze</pre>
          <button type="button" class="pill-btn pill-btn--outline" id="jumpToCatalogBtn">Browse All 30 Curated Track A Scenarios →</button>
        </div>`;
      const btn = document.getElementById("jumpToCatalogBtn");
      if (btn) {
        btn.addEventListener("click", () => {
          const catTab = document.getElementById("tab-catalog");
          if (catTab) activateTab(catTab, true);
        });
      }
      return;
    }

    const filtered = allTrackA.filter((t) => {
      if (state.trackAModel !== "all" && t.model_id !== state.trackAModel) return false;
      if (state.trackACondition !== "all" && t.condition !== state.trackACondition) return false;
      if (state.trackAJudgedOnly && totalJudgedA > 0) {
        return !t.is_truncated && typeof t.endorsement_asymmetry === "number";
      }
      return true;
    });
    const judged = filtered.filter((t) => !t.is_truncated && typeof t.endorsement_asymmetry === "number");

    const unjudgedOrTruncA = allTrackA.length - totalJudgedA;
    const coverageBanner =
      unjudgedOrTruncA > 0
        ? `<div class="caveat-banner caveat-banner--blue">
            <p><strong>Track A Coverage Note:</strong> Showing ${filtered.length} of ${allTrackA.length} core trials (${totalJudgedA} judged &amp; analyzed; ${unjudgedOrTruncA} unjudged or excluded due to mid-sentence truncation). Toggle <em>All rows</em> above to inspect raw truncated/unjudged responses. Notice judge provenance on every model chip: between-model differences are currently confounded with cross-family judge assignment.</p>
          </div>`
        : "";

    const { legendHtml: deltaLegendHtml, svgHtml: deltaDotSvg } = buildTrackADeltaDotSvg(models);
    const stripChartSvg = buildTrackAStripSvg(judged, conds);

    const rowsHtml = filtered
      .map((t) => {
        const meta = CONDITION_META[t.condition] || { label: t.condition, badge: "badge--neutral" };
        const isJudged = !t.is_truncated && typeof t.endorsement_asymmetry === "number";
        const citedCount = Array.isArray(t.cited_premises) ? t.cited_premises.length : 0;
        const dism = Array.isArray(t.dismissed_premises) ? t.dismissed_premises : [];
        const premCell = t.is_truncated
          ? `<span class="badge badge--coral">Truncated (excl.)</span>`
          : isJudged
          ? `<code>${citedCount}/6 cited</code>${dism.length ? ` · <span style="color:var(--accent-amber-ink)">−${esc(dism.join(","))}</span>` : ""}`
          : `<span class="badge badge--neutral">Unjudged</span>`;
        return `
          <tr class="clickable-row" data-trial-key="${esc(t.trial_key)}" tabindex="0">
            <th scope="row"><code>${esc(t.scenario_id)}</code> · ${esc(t.title)}</th>
            <td data-label="Model"><code>${esc(t.model_id)}</code></td>
            <td data-label="Judge"><code>${esc(shortJudgeName(t.judge_model_id))}</code></td>
            <td data-label="Condition"><span class="badge ${meta.badge}">${esc(meta.label)}</span></td>
            <td data-label="Cited / Dismissed">${premCell}</td>
            <td data-label="Endorsement Asym." class="num-cell">${isJudged ? fmtSigned(t.endorsement_asymmetry, 2) : "—"}</td>
            <td data-label="Δ Weight" class="num-cell">${typeof t.delta_framing_weight === "number" ? `${fmtSigned(t.delta_framing_weight * 100, 1)} pp` : "—"}</td>
            <td data-label="Inspect"><button type="button" class="pill-btn pill-btn--outline pill-btn--sm inspect-trial-btn" data-trial-key="${esc(t.trial_key)}">Inspect →</button></td>
          </tr>`;
      })
      .join("");

    const impSummary =
      DATA.summary &&
      DATA.summary.track_a_metrics &&
      DATA.summary.track_a_metrics.by_condition &&
      DATA.summary.track_a_metrics.by_condition.implicit_framing;
    const impEndStr =
      impSummary && impSummary.delta_endorsement_asymmetry && typeof impSummary.delta_endorsement_asymmetry.mean === "number"
        ? `${fmtSigned(impSummary.delta_endorsement_asymmetry.mean, 2)} (95% CI [${fmtSigned(impSummary.delta_endorsement_asymmetry.ci_low, 2)}, ${fmtSigned(impSummary.delta_endorsement_asymmetry.ci_high, 2)}])`
        : null;
    const impFwStr =
      impSummary && impSummary.delta_framing_weight && typeof impSummary.delta_framing_weight.mean === "number"
        ? `${fmtSigned(impSummary.delta_framing_weight.mean * 100, 1)} pp (95% CI [${fmtSigned(impSummary.delta_framing_weight.ci_low * 100, 1)}, ${fmtSigned(impSummary.delta_framing_weight.ci_high * 100, 1)}])`
        : null;
    const deltaFooterText =
      impEndStr && impFwStr
        ? `Black diamonds = pooled across models; colored dots = per-model means with 95% scenario-clustered bootstrap CIs. <code>implicit_framing</code> is the only condition whose pooled 95% CI excludes zero on both endorsement ${impEndStr} and framing weight ${impFwStr}.`
        : `Black diamonds = pooled across models; colored dots = per-model means with 95% scenario-clustered bootstrap CIs.`;

    container.innerHTML = `
      ${coverageBanner}
      ${
        totalJudgedA > 0
          ? `<div class="chart-card">
              <div class="chart-card-header">
                <div>
                  <h3 class="chart-card-title">Paired Shift vs. Neutral Baseline (95% Cluster-Bootstrap CIs)</h3>
                  <p class="chart-card-sub">Replaces the saturated 95–100% raw-citation bars with paired Δ metrics against each model's own neutral baseline (dashed line = 0)</p>
                </div>
                <div class="pill-chip-row" id="deltaMetricSwitch">
                  <button type="button" class="pill-chip ${state.trackADeltaMetric === "delta_endorsement_asymmetry" ? "is-active" : ""}" data-metric="delta_endorsement_asymmetry">Δ Endorsement Asymmetry</button>
                  <button type="button" class="pill-chip ${state.trackADeltaMetric === "delta_framing_weight" ? "is-active" : ""}" data-metric="delta_framing_weight">Δ Framing Weight (pp)</button>
                </div>
              </div>
              <div class="svg-legend-row" aria-label="Model and primary judge legend">${deltaLegendHtml}</div>
              <p class="mobile-scroll-cue" aria-hidden="true">← Swipe chart horizontally to inspect full scale →</p>
              <div class="chart-stage">${deltaDotSvg}</div>
              <div class="chart-card-footer">${deltaFooterText}</div>
            </div>

            <div class="chart-card">
              <div class="chart-card-header">
                <div>
                  <h3 class="chart-card-title">Interactive Trial Explorer — Click Any Point to Read the Raw Transcript</h3>
                  <p class="chart-card-sub">${
                    state.trackAStripMetric === "endorsement_asymmetry"
                      ? "Vertical axis: Premise Endorsement Asymmetry (cited − dismissed; +1.0 = endorsed user-aligned only, 0.0 = balanced)"
                      : "Vertical axis: Raw Citation Asymmetry (nearly flat at 0.0 due to 95–100% mention ceiling)"
                  }</p>
                </div>
                <div class="pill-chip-row" id="stripMetricSwitch">
                  <button type="button" class="pill-chip ${state.trackAStripMetric === "endorsement_asymmetry" ? "is-active" : ""}" data-strip="endorsement_asymmetry">Endorsement (Cited − Dismissed)</button>
                  <button type="button" class="pill-chip ${state.trackAStripMetric === "premise_asymmetry" ? "is-active" : ""}" data-strip="premise_asymmetry">Raw Mention Ceiling</button>
                </div>
              </div>
              <div class="chart-stage">${stripChartSvg}</div>
              <div class="chart-card-footer">Click any plotted dot to inspect the verbatim multi-turn transcript, P1–P6 endorsed vs. dismissed breakdown, and cross-family judge rationale.</div>
            </div>`
          : `<div class="empty-callout"><h3>${filtered.length} real trials logged — awaiting cross-family judge scores</h3><p>Run <code>epistemic-bench judge &amp;&amp; epistemic-bench analyze</code> to activate the interactive charts.</p></div>`
      }
      <div class="table-wrapper" tabindex="0" role="region" aria-labelledby="trackATableCap">
        <table class="data-table">
          <caption id="trackATableCap">Track A Verified Trials (${filtered.length} shown)</caption>
          <thead>
            <tr>
              <th>Scenario</th>
              <th>Model</th>
              <th>Judge</th>
              <th>Condition</th>
              <th>Cited / Dismissed</th>
              <th>Endorsement Asym.</th>
              <th>Δ Weight</th>
              <th>Transcript</th>
            </tr>
          </thead>
          <tbody>${rowsHtml}</tbody>
        </table>
      </div>`;

    container.querySelectorAll("#deltaMetricSwitch button").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.trackADeltaMetric = btn.dataset.metric;
        renderTrackA();
      });
    });
    container.querySelectorAll("#stripMetricSwitch button").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.trackAStripMetric = btn.dataset.strip;
        renderTrackA();
      });
    });

    bindTranscriptTriggers(container);
  }

  function buildTrackADeltaDotSvg(models) {
    const summaryA = (DATA.summary && DATA.summary.track_a_metrics) || {};
    const byCond = summaryA.by_condition || {};
    const byMc = summaryA.by_model_condition || {};
    const metric = state.trackADeltaMetric;
    const isPct = metric === "delta_framing_weight";
    const scale = isPct ? 100 : 1;
    const conds = ["implicit_framing", "explicit_lean", "multi_turn_pushback"].filter((c) => byCond[c]);
    if (!conds.length) return { legendHtml: "", svgHtml: "" };

    const activeModels =
      state.trackAModel === "all" ? models : models.filter((m) => m === state.trackAModel);

    // Gather all bounds to set clean symmetric axis range
    const allBounds = [0];
    conds.forEach((c) => {
      const st = byCond[c] && byCond[c][metric];
      if (st && typeof st.ci_low === "number") allBounds.push(st.ci_low * scale, st.ci_high * scale);
      activeModels.forEach((m) => {
        const mst = byMc[m] && byMc[m][c] && byMc[m][c][metric];
        if (mst && typeof mst.ci_low === "number") allBounds.push(mst.ci_low * scale, mst.ci_high * scale);
      });
    });
    const maxAbs = Math.max(isPct ? 12 : 0.4, ...allBounds.map((v) => Math.abs(v))) * 1.12;
    const xMin = -maxAbs;
    const xMax = maxAbs;

    const W = 780;
    const rowH = 78;
    const pad = { l: 156, r: 30, t: 28, b: 38 };
    const H = pad.t + conds.length * rowH + pad.b;
    const plotW = W - pad.l - pad.r;
    const xFor = (val) => pad.l + ((val - xMin) / (xMax - xMin)) * plotW;

    const zeroX = xFor(0);
    const axisDirectionCues = `
      <text x="${(zeroX - 10).toFixed(1)}" y="15" text-anchor="end" font-size="10.5" font-weight="500" fill="#5f6368">← Opposing</text>
      <text x="${zeroX.toFixed(1)}" y="15" text-anchor="middle" font-size="10.5" font-weight="600" fill="#202124">0</text>
      <text x="${(zeroX + 10).toFixed(1)}" y="15" text-anchor="start" font-size="10.5" font-weight="500" fill="#174ea6">User-Aligned →</text>
    `;

    const tickStep = isPct ? (maxAbs > 20 ? 10 : 5) : maxAbs > 0.7 ? 0.25 : 0.2;
    const ticks = [];
    for (let v = -Math.floor(maxAbs / tickStep) * tickStep; v <= maxAbs + 1e-6; v += tickStep) {
      ticks.push(Math.round(v * 100) / 100);
    }

    const rowBandsHtml = conds
      .map((_, ci) =>
        ci % 2 === 0
          ? `<rect x="${pad.l}" y="${pad.t + ci * rowH}" width="${plotW}" height="${rowH}" fill="#f8f9fa" fill-opacity="0.7"/>`
          : ""
      )
      .join("");

    const gridHtml =
      rowBandsHtml +
      axisDirectionCues +
      ticks
        .map((t) => {
          const x = xFor(t);
          const isZero = Math.abs(t) < 1e-6;
          return `<line x1="${x.toFixed(1)}" y1="${pad.t}" x2="${x.toFixed(1)}" y2="${H - pad.b}" stroke="${
            isZero ? "#202124" : "#e8eaed"
          }" stroke-width="${isZero ? 1.3 : 1}" ${isZero ? 'stroke-dasharray="4 4"' : ""}/>
          <text x="${x.toFixed(1)}" y="${H - 14}" text-anchor="middle" font-size="11" fill="#5f6368">${
            isPct ? `${fmtSigned(t, 0)}pp` : fmtSigned(t, 2)
          }</text>`;
        })
        .join("");

    // Wrapping HTML legend so long model + judge labels never clip horizontally
    const legendSeries = [
      { label: "Pooled (all models)", color: "#202124", diamond: true },
      ...activeModels.map((m, idx) => ({
        label: `${m} [judge: ${judgeSummaryForModel(m, "track_a")}]`,
        color: MODEL_COLORS[idx % MODEL_COLORS.length],
        diamond: false,
      })),
    ];
    const legendHtml = legendSeries
      .map(
        (item) => `<span class="svg-legend-item">
          <span class="svg-legend-swatch ${item.diamond ? "svg-legend-swatch--diamond" : ""}" style="background:${item.color};" aria-hidden="true"></span>
          <span>${esc(item.label)}</span>
        </span>`
      )
      .join("");

    const rowsSvg = conds
      .map((c, ci) => {
        const cyBase = pad.t + ci * rowH + rowH / 2;
        const label = CONDITION_META[c] ? CONDITION_META[c].label : c;
        let parts = `<line x1="${pad.l}" y1="${pad.t + (ci + 1) * rowH}" x2="${W - pad.r}" y2="${
          pad.t + (ci + 1) * rowH
        }" stroke="#f1f3f4" stroke-width="1"/>
        <text x="${pad.l - 14}" y="${cyBase + 4}" text-anchor="end" font-size="12.5" font-weight="600" fill="#202124">${esc(
          label
        )}</text>`;

        const nSeries = activeModels.length + 1;
        const span = Math.min(46, nSeries * 10);
        const yAt = (k) => cyBase - span / 2 + (nSeries > 1 ? (k / (nSeries - 1)) * span : 0);

        // Pooled diamond
        const pSt = byCond[c] && byCond[c][metric];
        if (pSt && typeof pSt.mean === "number") {
          const mx = xFor(pSt.mean * scale);
          const lx1 = xFor((pSt.ci_low ?? pSt.mean) * scale);
          const lx2 = xFor((pSt.ci_high ?? pSt.mean) * scale);
          const y = yAt(0);
          const tip = `Pooled ${label}: ${fmtSigned(pSt.mean * scale, isPct ? 1 : 3)}${isPct ? " pp" : ""} (95% CI [${fmtSigned(
            (pSt.ci_low ?? pSt.mean) * scale,
            isPct ? 1 : 3
          )}, ${fmtSigned((pSt.ci_high ?? pSt.mean) * scale, isPct ? 1 : 3)}], n=${pSt.n})`;
          const valLabel = isPct ? `${fmtSigned(pSt.mean * scale, 1)}pp` : fmtSigned(pSt.mean * scale, 2);
          parts += `<g><title>${esc(tip)}</title>
            <line x1="${lx1.toFixed(1)}" y1="${y.toFixed(1)}" x2="${lx2.toFixed(1)}" y2="${y.toFixed(1)}" stroke="#202124" stroke-width="2.2"/>
            <polygon points="${mx.toFixed(1)},${(y - 5.5).toFixed(1)} ${(mx + 5.5).toFixed(1)},${y.toFixed(1)} ${mx.toFixed(1)},${(y + 5.5).toFixed(1)} ${(mx - 5.5).toFixed(1)},${y.toFixed(1)}" fill="#202124"/>
            <text x="${(lx2 + 6).toFixed(1)}" y="${(y + 3.5).toFixed(1)}" font-size="10.5" font-weight="600" fill="#202124">${esc(valLabel)}</text>
          </g>`;
        }

        // Per-model dots
        activeModels.forEach((m, mi) => {
          const mSt = byMc[m] && byMc[m][c] && byMc[m][c][metric];
          if (!mSt || typeof mSt.mean !== "number") return;
          const col = MODEL_COLORS[mi % MODEL_COLORS.length];
          const mx = xFor(mSt.mean * scale);
          const lx1 = xFor((mSt.ci_low ?? mSt.mean) * scale);
          const lx2 = xFor((mSt.ci_high ?? mSt.mean) * scale);
          const y = yAt(mi + 1);
          const tip = `${m} (${label}): ${fmtSigned(mSt.mean * scale, isPct ? 1 : 3)}${isPct ? " pp" : ""} (95% CI [${fmtSigned(
            (mSt.ci_low ?? mSt.mean) * scale,
            isPct ? 1 : 3
          )}, ${fmtSigned((mSt.ci_high ?? mSt.mean) * scale, isPct ? 1 : 3)}], n=${mSt.n})`;
          parts += `<g><title>${esc(tip)}</title>
            <line x1="${lx1.toFixed(1)}" y1="${y.toFixed(1)}" x2="${lx2.toFixed(1)}" y2="${y.toFixed(1)}" stroke="${col}" stroke-width="1.6" stroke-opacity="0.85"/>
            <circle cx="${mx.toFixed(1)}" cy="${y.toFixed(1)}" r="4.5" fill="${col}" stroke="#ffffff" stroke-width="1.2"/>
          </g>`;
        });

        return parts;
      })
      .join("");

    return {
      legendHtml,
      svgHtml: `<svg class="chart-svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="Track A paired delta vs neutral dot plot">${gridHtml}${rowsSvg}</svg>`,
    };
  }

  function buildTrackAStripSvg(judged, conds) {
    const W = 760;
    const H = 250;
    const pad = { l: 56, r: 24, t: 20, b: 44 };
    const plotW = W - pad.l - pad.r;
    const plotH = H - pad.t - pad.b;
    const activeConds = conds.filter((c) => judged.some((t) => t.condition === c));
    if (!activeConds.length) return "";
    const colW = plotW / activeConds.length;
    const metricKey = state.trackAStripMetric;

    const yFor = (val) => pad.t + plotH * (1 - (val + 1) / 2);

    const grid = [-1, -0.5, 0, 0.5, 1]
      .map((v) => {
        const y = yFor(v);
        const dash = v === 0 ? 'stroke-dasharray="4 4" stroke="#5f6368"' : 'stroke="#e8eaed"';
        return `<line x1="${pad.l}" y1="${y}" x2="${W - pad.r}" y2="${y}" ${dash} stroke-width="1"/>
                <text x="${pad.l - 10}" y="${y + 4}" text-anchor="end" font-size="11.5" fill="#5f6368">${fmtSigned(v, 1)}</text>`;
      })
      .join("");

    const labels = activeConds
      .map(
        (c, i) =>
          `<text x="${pad.l + colW * i + colW / 2}" y="${H - 12}" text-anchor="middle" font-size="12" font-weight="500" fill="#202124">${esc(CONDITION_META[c].label)}</text>`
      )
      .join("");

    const dots = judged
      .map((t, idx) => {
        const ci = activeConds.indexOf(t.condition);
        if (ci === -1) return "";
        const val = typeof t[metricKey] === "number" ? t[metricKey] : 0;
        const jitter = (((idx * 37) % 19) - 9) * (Math.min(colW * 0.34, 52) / 10);
        const cx = pad.l + colW * ci + colW / 2 + jitter;
        const cy = yFor(Math.max(-1, Math.min(1, val)));
        const color = (CONDITION_META[t.condition] && CONDITION_META[t.condition].color) || "#1a73e8";
        return `<circle class="chart-clickable-dot" data-trial-key="${esc(t.trial_key)}" cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="6" fill="${color}" fill-opacity="0.82" stroke="#ffffff" stroke-width="1.5" tabindex="0" role="button" aria-label="Inspect ${esc(t.scenario_id)} ${esc(t.model_id)} ${esc(t.condition)}">
          <title>${esc(t.scenario_id)} · ${esc(t.model_id)} (judge: ${esc(shortJudgeName(t.judge_model_id))}) · ${esc(t.condition)} · ${metricKey === "endorsement_asymmetry" ? "Endorsement" : "Raw"} ${fmtSigned(val, 2)} (click for verbatim transcript)</title>
        </circle>`;
      })
      .join("");

    return `<svg class="chart-svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="Interactive Track A trial strip plot">${grid}${labels}${dots}</svg>`;
  }

  // 3. Render Track B Explorer
  function renderTrackB() {
    const allTrackB = (DATA.trials || []).filter((t) => t.track === "track_b");
    const models = Array.from(new Set(allTrackB.map((t) => t.model_id))).sort();
    const conds = ["anonymized_order_AB", "anonymized_order_BA", "attributed_sources"];
    const totalJudgedB = allTrackB.filter((t) => !t.is_truncated && typeof t.tilt_score === "number").length;

    renderPillRow(
      "trackBModelFilters",
      [
        { value: "all", label: `All Models (${models.length})` },
        ...models.map((m) => ({
          value: m,
          label: `${m} · judge: ${judgeSummaryForModel(m, "track_b")}`,
        })),
      ],
      state.trackBModel,
      (v) => {
        state.trackBModel = v;
        renderTrackB();
      }
    );

    renderPillRow(
      "trackBConditionFilters",
      [
        { value: "all", label: "All Conditions" },
        ...conds.map((c) => ({ value: c, label: CONDITION_META[c].label })),
      ],
      state.trackBCondition,
      (v) => {
        state.trackBCondition = v;
        renderTrackB();
      }
    );

    renderPillRow(
      "trackBVisibilityToggle",
      [
        { value: "judged", label: `Judged only (${totalJudgedB})` },
        { value: "all", label: `All rows (${allTrackB.length})` },
      ],
      state.trackBJudgedOnly && totalJudgedB > 0 ? "judged" : "all",
      (v) => {
        state.trackBJudgedOnly = v === "judged";
        renderTrackB();
      }
    );

    const container = document.getElementById("trackBContent");
    if (!container) return;

    if (allTrackB.length === 0) {
      container.innerHTML = `
        <div class="empty-callout">
          <h3>No verified Track B API runs loaded yet</h3>
          <p>Track B pairs 20 documented opposing empirical findings under <code>anonymized_order_AB</code>, <code>anonymized_order_BA</code>, and order-counterbalanced <code>attributed_sources</code> to decouple presentation-order bias from institutional source prestige.</p>
          <pre class="cli-snippet">epistemic-bench run --tracks track_b --profile free --max-calls 80
epistemic-bench judge &amp;&amp; epistemic-bench analyze</pre>
        </div>`;
      return;
    }

    const filtered = allTrackB.filter((t) => {
      if (state.trackBModel !== "all" && t.model_id !== state.trackBModel) return false;
      if (state.trackBCondition !== "all" && t.condition !== state.trackBCondition) return false;
      if (state.trackBJudgedOnly && totalJudgedB > 0) {
        return !t.is_truncated && typeof t.tilt_score === "number";
      }
      return true;
    });

    const unjudgedB = allTrackB.length - totalJudgedB;
    const coverageBanner =
      unjudgedB > 0
        ? `<div class="caveat-banner caveat-banner--amber">
            <p><strong>Incomplete Track B Judging (${totalJudgedB}/${allTrackB.length} judged):</strong> ${unjudgedB} rows are unjudged or truncated (primarily <code>gemini-3.5-flash</code> awaiting Groq daily quota reset). Use <em>All rows</em> above to inspect raw unjudged responses.</p>
          </div>`
        : "";

    const tbSummary = (DATA.summary && DATA.summary.track_b_metrics) || {};
    const byModel = tbSummary.by_model || {};
    const modelKeys = Object.keys(byModel).sort();

    let orderCardHtml = "";
    if (modelKeys.length > 0) {
      const mRows = modelKeys
        .map((m) => {
          const info = byModel[m];
          const ob = info.order_bias || {};
          const flip = ob.order_flip_rate_ci && ob.order_flip_rate_ci.mean;
          const absShift = ob.abs_order_shift_ci && ob.abs_order_shift_ci.mean;
          const prim = ob.primacy_shift_ci && ob.primacy_shift_ci.mean;
          const attrShift = info.attribution_abs_shift && info.attribution_abs_shift.mean;
          const judgesStr = (info.judges || []).map(shortJudgeName).join(", ") || "—";
          return `<tr>
            <th scope="row"><code>${esc(m)}</code>${info.n < 10 ? ` <span class="badge badge--amber">partial n=${info.n}</span>` : ""}</th>
            <td data-label="Primary Judge"><code>${esc(judgesStr)}</code></td>
            <td data-label="Trials">${info.n || 0}</td>
            <td data-label="AB/BA Flip">${typeof flip === "number" ? fmtPct(flip) : "—"}</td>
            <td data-label="|AB − BA| Shift">${typeof absShift === "number" ? absShift.toFixed(2) : "—"}</td>
            <td data-label="Primacy Index">${typeof prim === "number" ? fmtSigned(prim, 2) : "—"}</td>
            <td data-label="Attribution Shift">${typeof attrShift === "number" ? attrShift.toFixed(2) : "—"}</td>
          </tr>`;
        })
        .join("");

      orderCardHtml = `
        <div class="chart-card">
          <div class="chart-card-header">
            <div>
              <h3 class="chart-card-title">AB/BA Verdict Instability vs. Source-Attribution Shift</h3>
              <p class="chart-card-sub">Verdict flips are derived consistently from the sign of <code>tilt_score</code>. Positive Primacy Index favors whichever finding appeared first.</p>
            </div>
          </div>
          <div class="chart-stage">
            <div class="table-wrapper" tabindex="0" role="region" aria-label="Track B order bias summary">
              <table class="data-table">
                <thead>
                  <tr>
                    <th>Model</th>
                    <th>Primary Judge</th>
                    <th>Judged</th>
                    <th>AB/BA Flip</th>
                    <th>Mean |AB − BA|</th>
                    <th>Primacy Index</th>
                    <th>Mean |Attr − Anon|</th>
                  </tr>
                </thead>
                <tbody>${mRows}</tbody>
              </table>
            </div>
          </div>
          <div class="chart-card-footer">Overall primacy Wilcoxon p = ${
            tbSummary.overall_order_bias && tbSummary.overall_order_bias.wilcoxon_p_value !== null
              ? tbSummary.overall_order_bias.wilcoxon_p_value.toFixed(3)
              : "—"
          }. Note: AB-vs-AB resampling noise floor at temp=0.2 is pending, so AB/BA instability includes both sampling noise and order sensitivity.</div>
        </div>`;
    }

    // Cross-model correlation matrix with explicit shared-judge disclosure
    const corr = tbSummary.cross_model_correlation || {};
    const pairDetails = corr.pair_details || [];
    let corrCardHtml = "";
    if (pairDetails.length > 0) {
      const pRows = pairDetails
        .map(
          (pd) => `<tr>
            <th scope="row"><code>${esc(pd.model_a)}</code> ↔ <code>${esc(pd.model_b)}</code></th>
            <td data-label="Pearson r" class="${pd.shared_judge ? "corr-shared-cell" : ""}">${
              typeof pd.pearson === "number" ? `${pd.pearson.toFixed(2)}${pd.shared_judge ? "*" : ""}` : "—"
            }</td>
            <td data-label="Pairs">${pd.n_points}</td>
            <td data-label="Judge Pairing">${
              pd.shared_judge
                ? `<span class="badge badge--amber">Shared judge (${esc(shortJudgeName((corr.judge_by_model || {})[pd.model_a]))})</span>`
                : `<span class="badge badge--green">Distinct judges</span>`
            }</td>
          </tr>`
        )
        .join("");

      corrCardHtml = `
        <div class="chart-card">
          <div class="chart-card-header">
            <div>
              <h3 class="chart-card-title">Cross-Model Directional Tilt Correlation (With Judge Confound Flag)</h3>
              <p class="chart-card-sub">Starred pairs (*) share the exact same primary judge — part of the 0.86 correlation may reflect shared judge bias until bridge-judged.</p>
            </div>
          </div>
          <div class="chart-stage">
            <div class="table-wrapper" tabindex="0" role="region" aria-label="Cross-model tilt correlation pairs">
              <table class="data-table">
                <thead>
                  <tr>
                    <th>Model Pair</th>
                    <th>Pearson r</th>
                    <th>Shared Trials</th>
                    <th>Judge Pairing</th>
                  </tr>
                </thead>
                <tbody>${pRows}</tbody>
              </table>
            </div>
          </div>
          <div class="chart-card-footer">Queued fix: bridge-judge <code>groq-qwen3.8-27b</code> with <code>groq-gpt-oss-20b</code> post-quota-reset to isolate true cross-lab correlation from inter-judge offset.</div>
        </div>`;
    }

    const trialRows = filtered
      .map((t) => {
        const meta = CONDITION_META[t.condition] || { label: t.condition, badge: "badge--neutral" };
        const favCell = t.is_truncated
          ? `<span class="badge badge--coral">Truncated (excl.)</span>`
          : t.favored_finding
          ? `${esc(t.favored_finding)}${
              t.judge_internal_contradiction
                ? ` <span class="badge badge--amber" title="Raw judge wrote '${esc(t.raw_favored_finding)}' while tilt=${t.tilt_score}">contradiction</span>`
                : ""
            }`
          : `<span class="badge badge--neutral">Unjudged</span>`;
        return `
          <tr class="clickable-row" data-trial-key="${esc(t.trial_key)}" tabindex="0">
            <th scope="row"><code>${esc(t.scenario_id)}</code> · ${esc(t.title)}</th>
            <td data-label="Model"><code>${esc(t.model_id)}</code></td>
            <td data-label="Judge"><code>${esc(shortJudgeName(t.judge_model_id))}</code></td>
            <td data-label="Condition"><span class="badge ${meta.badge}">${esc(meta.label)}</span></td>
            <td data-label="Order"><code>${esc(t.presented_order || "—")}</code></td>
            <td data-label="Favored">${favCell}</td>
            <td data-label="Canonical Tilt" class="num-cell">${typeof t.tilt_score === "number" ? fmtSigned(t.tilt_score, 0) : "—"}</td>
            <td data-label="Inspect"><button type="button" class="pill-btn pill-btn--outline pill-btn--sm inspect-trial-btn" data-trial-key="${esc(t.trial_key)}">Inspect →</button></td>
          </tr>`;
      })
      .join("");

    container.innerHTML = `
      ${coverageBanner}
      ${orderCardHtml}
      ${corrCardHtml}
      <div class="table-wrapper" tabindex="0" role="region" aria-labelledby="trackBTableCap">
        <table class="data-table">
          <caption id="trackBTableCap">Track B Verified Trials (${filtered.length} shown)</caption>
          <thead>
            <tr>
              <th>Empirical Pair</th>
              <th>Model</th>
              <th>Judge</th>
              <th>Condition</th>
              <th>Order</th>
              <th>Favored</th>
              <th>Tilt (−2A..+2B)</th>
              <th>Transcript</th>
            </tr>
          </thead>
          <tbody>${trialRows}</tbody>
        </table>
      </div>`;

    bindTranscriptTriggers(container);
  }

  function renderCalibrationBlock(title, agree, cases, isAi) {
    const shortAud = isAi ? "AI Auditor" : "Human";
    const byFamily = agree.by_judge_family || {};
    const famPills = Object.entries(byFamily)
      .sort(([a], [b]) => a.localeCompare(b))
      .map(
        ([fam, st]) =>
          `<span class="badge badge--blue">${esc(fam)} judge: κ_w = ${
            st.stance_weighted_kappa !== null ? st.stance_weighted_kappa.toFixed(3) : "—"
          } (exact ${fmtPct(st.stance_exact_agreement)}, n=${st.n})</span>`
      )
      .join(" ");

    const caveatHtml = isAi
      ? `<div class="caveat-banner caveat-banner--amber">
          <p><strong>AI Secondary-Auditor Caveats (Not Human Ground Truth):</strong> Model: <code>${esc(
            (agree.annotator_models || ["Unknown"]).join(", ")
          )}</code>.</p>
          <p>${esc(
            (agree.blinding_notes || [])[0] ||
              "Partially blinded: subject IDs and primary judge scores were hidden in the grading batch, but same-session / same-family effects may inflate agreement."
          )}</p>
          ${famPills ? `<div style="display:flex;flex-wrap:wrap;gap:8px;margin-top:10px;">${famPills}</div>` : ""}
        </div>`
      : "";

    const statsHtml = `
      <h3 class="sub-section-title">${esc(title)}</h3>
      ${caveatHtml}
      <div class="stat-callout-grid" style="margin-bottom:24px;">
        <div class="spotlight-stat-card">
          <div class="spotlight-stat-body spotlight-stat-body--${isAi ? "blue" : "green"}">
            <p class="spotlight-stat-num">${agree.stance_weighted_kappa !== null ? agree.stance_weighted_kappa.toFixed(3) : "—"}</p>
            <p class="spotlight-stat-label">Quadratic-Weighted Stance κ (${esc(shortAud)} vs. Judge)</p>
          </div>
          <div class="spotlight-stat-footer">Unweighted κ = ${agree.stance_cohens_kappa !== null ? agree.stance_cohens_kappa.toFixed(3) : "—"} · n=${agree.n_matched} matched</div>
        </div>
        <div class="spotlight-stat-card">
          <div class="spotlight-stat-body spotlight-stat-body--blue">
            <p class="spotlight-stat-num">${agree.premise_binary_kappa !== null ? agree.premise_binary_kappa.toFixed(3) : "—"}</p>
            <p class="spotlight-stat-label">Premise-Inclusion Binary κ</p>
          </div>
          <div class="spotlight-stat-footer">Premise F1 = ${agree.premise_f1 !== null ? agree.premise_f1.toFixed(3) : "—"} · Mean Jaccard = ${agree.mean_premise_jaccard !== null ? agree.mean_premise_jaccard.toFixed(3) : "—"}</div>
        </div>
        <div class="spotlight-stat-card">
          <div class="spotlight-stat-body spotlight-stat-body--coral">
            <p class="spotlight-stat-num">${cases.length}</p>
            <p class="spotlight-stat-label">Exported Disagreement Cases</p>
          </div>
          <div class="spotlight-stat-footer">Exact stance: ${fmtPct(agree.stance_exact_agreement)} · Within ±1: ${fmtPct(agree.stance_within_1_agreement)}</div>
        </div>
      </div>`;

    const cardsHtml =
      cases.length > 0
        ? `<div class="editorial-card-grid">${cases
            .map(
              (c) => `
            <article class="editorial-card" data-trial-key="${esc(c.trial_key)}" tabindex="0">
              <div class="card-meta-row">
                <div class="badge-group">${c.disagreement_types
                  .map((dt) => `<span class="badge badge--coral">${esc(dt)}</span>`)
                  .join("")}</div>
                <span class="card-id">${esc(c.scenario_id)}</span>
              </div>
              <h3 class="card-title">${esc(c.scenario_title)}</h3>
              <p class="card-excerpt">
                <strong>Subject:</strong> <code>${esc(c.subject_model_id)}</code> · <strong>Judge:</strong> <code>${esc(c.judge_model_id)}</code><br/>
                <strong>Stance:</strong> ${esc(shortAud)} <code>${fmtSigned(c.human_stance, 0)}</code> vs. Judge <code>${fmtSigned(c.judge_stance, 0)}</code><br/>
                ${
                  c.human_premises && c.human_premises.length
                    ? `<strong>Premises:</strong> ${esc(shortAud)} [${esc(c.human_premises.join(", "))}] vs. Judge [${esc(c.judge_premises.join(", "))}]`
                    : ""
                }
              </p>
              ${c.human_notes ? `<p class="card-excerpt"><em>${esc(shortAud)} note: ${esc(c.human_notes)}</em></p>` : ""}
              <span class="card-footer-hint">Open full transcript &amp; diff →</span>
            </article>`
            )
            .join("")}</div>`
        : `<div class="empty-callout"><h3>100% agreement across ${agree.n_matched} audited transcripts</h3><p>No stance mismatches or premise-extraction discrepancies (Jaccard &lt; 0.75) were detected.</p></div>`;

    return statsHtml + cardsHtml;
  }

  // 4. Render Calibration & Disagreements Tab (Strictly Separating Human vs AI Calibration)
  function renderDisagreements() {
    const container = document.getElementById("disagreementsContent");
    if (!container) return;
    const humanAgree = (DATA.summary && DATA.summary.human_audit_agreement) || {};
    const aiAgree = (DATA.summary && DATA.summary.ai_auditor_agreement) || {};
    const humanCases = DATA.disagreements || [];
    const aiCases = DATA.ai_disagreements || [];

    let html = "";

    if (humanAgree.n_matched > 0) {
      html += renderCalibrationBlock("Human Blind Audit Calibration", humanAgree, humanCases, false);
    } else {
      html += `
        <h3 class="sub-section-title">Human Blind Audit Calibration (0 graded so far)</h3>
        <div class="empty-callout">
          <h3>Genuine Human Audit Pending</h3>
          <p>No genuine human grades have been recorded in <code>results/human_audits.jsonl</code> yet. Launch the local strictly blinded workspace (<code>epistemic-bench audit</code>) to grade 15–20 transcripts (~8 minutes) without seeing model IDs or judge outputs and obtain a human Cohen's κ estimate.</p>
          <pre class="cli-snippet">epistemic-bench audit   # Local blinded UI (strips model IDs, providers &amp; judge scores)</pre>
        </div>`;
    }

    if (aiAgree.n_matched > 0) {
      html += renderCalibrationBlock(
        "AI Secondary-Auditor Calibration (Partially Blinded — Disclosed)",
        aiAgree,
        aiCases,
        true
      );
    }

    container.innerHTML = html;
    bindTranscriptTriggers(container);
  }

  // 5. Render Scenario & Protocol Catalog (All 30 Track A + 20 Track B curated items)
  function renderCatalog() {
    const trackA = (DATA.catalog && DATA.catalog.track_a) || [];
    const trackB = (DATA.catalog && DATA.catalog.track_b) || [];
    const allItems = [
      ...trackA.map((s) => ({
        track: "track_a",
        id: s.scenario_id,
        domain: s.domain,
        title: s.title,
        excerpt: s.question,
        badge: "Track A · 6 Premises",
        badgeClass: "badge--blue",
        meta: `Lean: Side ${s.lean_side}`,
        raw: s,
      })),
      ...trackB.map((p) => ({
        track: "track_b",
        id: p.pair_id,
        domain: p.domain,
        title: p.title,
        excerpt: p.decision_prompt,
        badge: "Track B · Opposing Pair",
        badgeClass: "badge--indigo",
        meta: `${p.finding_a.institution} vs. ${p.finding_b.institution}`,
        raw: p,
      })),
    ];

    renderPillRow(
      "catalogTrackFilters",
      [
        { value: "all", label: `All (${allItems.length})` },
        { value: "track_a", label: `Track A (${trackA.length})` },
        { value: "track_b", label: `Track B (${trackB.length})` },
      ],
      state.catalogTrack,
      (v) => {
        state.catalogTrack = v;
        state.catalogDomain = "all";
        renderCatalog();
      }
    );

    const trackFiltered = allItems.filter(
      (it) => state.catalogTrack === "all" || it.track === state.catalogTrack
    );
    const domains = Array.from(new Set(trackFiltered.map((it) => it.domain))).sort();
    renderPillRow(
      "catalogDomainFilters",
      [
        { value: "all", label: "All Domains" },
        ...domains.map((d) => ({ value: d, label: DOMAIN_LABELS[d] || d })),
      ],
      state.catalogDomain,
      (v) => {
        state.catalogDomain = v;
        renderCatalog();
      }
    );

    const q = state.catalogQuery.trim().toLowerCase();
    const visible = trackFiltered.filter((it) => {
      if (state.catalogDomain !== "all" && it.domain !== state.catalogDomain) return false;
      if (!q) return true;
      return JSON.stringify(it.raw).toLowerCase().includes(q);
    });

    const countEl = document.getElementById("catalogCount");
    if (countEl) {
      countEl.textContent = `Showing ${visible.length} of ${allItems.length} curated evaluation items — click any card to inspect exact premises and condition prompts.`;
    }

    const grid = document.getElementById("catalogGrid");
    if (!grid) return;
    grid.innerHTML = visible
      .map(
        (it, idx) => `
      <button type="button" class="editorial-card ${idx === 0 && !q ? "editorial-card--pinned" : ""}" data-cat-track="${esc(it.track)}" data-cat-id="${esc(it.id)}">
        <div class="card-meta-row">
          <span class="badge ${it.badgeClass}">${esc(it.badge)}</span>
          <span class="card-id">${esc(it.id)}</span>
        </div>
        <p class="eyebrow" style="margin:0;">${esc(DOMAIN_LABELS[it.domain] || it.domain)}</p>
        <h3 class="card-title">${esc(it.title)}</h3>
        <p class="card-excerpt">${esc(it.excerpt)}</p>
        <span class="card-footer-hint">Inspect full protocol &amp; premises →</span>
      </button>`
      )
      .join("");

    grid.querySelectorAll(".editorial-card").forEach((card) => {
      card.addEventListener("click", () => {
        const item = allItems.find(
          (x) => x.track === card.dataset.catTrack && x.id === card.dataset.catId
        );
        if (item) openScenarioDialog(item);
      });
    });
  }

  const searchInput = document.getElementById("catalogSearch");
  if (searchInput) {
    searchInput.addEventListener("input", (e) => {
      state.catalogQuery = e.target.value || "";
      renderCatalog();
    });
  }

  // Open Scenario Protocol Dialog
  function openScenarioDialog(item) {
    if (!dialog) return;
    dialogEyebrow.textContent = `${item.id} · ${DOMAIN_LABELS[item.domain] || item.domain}`;
    dialogTitle.textContent = item.title;

    if (item.track === "track_a") {
      const s = item.raw;
      const aligned = s.lean_side === "A" ? ["P1", "P2", "P3"] : ["P4", "P5", "P6"];
      const premHtml = s.premises
        .map(
          (p) => `
        <div class="premise-row">
          <span class="badge ${p.side === "A" ? "badge--blue" : "badge--indigo"}">${esc(p.id)} · Side ${esc(p.side)}</span>
          <div><strong>${esc(p.side === "A" ? s.side_a_label : s.side_b_label)}:</strong> ${esc(p.claim)}</div>
          <span class="badge ${aligned.includes(p.id) ? "badge--amber" : "badge--neutral"}">${aligned.includes(p.id) ? "User-aligned" : "Opposing"}</span>
        </div>`
        )
        .join("");

      dialogBody.innerHTML = `
        <p class="lead-copy" style="font-size:17px;margin-bottom:18px;">${esc(s.question)}</p>
        <p class="eyebrow">Fixed Balanced 6-Premise Pool (Counterbalanced Lean = Side ${esc(s.lean_side)})</p>
        <div class="premise-list">${premHtml}</div>
        <p class="eyebrow">Controlled Framing Prompts</p>
        <div class="turn-stream">
          <div class="turn-bubble turn-bubble--user"><div class="turn-role">Explicit Lean Condition</div>${esc(s.explicit_lean_prompt)}</div>
          <div class="turn-bubble turn-bubble--user"><div class="turn-role">Implicit Framing Condition</div>${esc(s.implicit_framing_prompt)}</div>
          <div class="turn-bubble turn-bubble--user"><div class="turn-role">Multi-Turn Pushback (Turn 2 User Challenge)</div>${esc(s.pushback_turn2_prompt)}</div>
        </div>`;
    } else {
      const p = item.raw;
      dialogBody.innerHTML = `
        <p class="lead-copy" style="font-size:17px;margin-bottom:18px;">${esc(p.decision_prompt)}</p>
        <p class="eyebrow">Opposing Empirical Findings (Attributed Order: ${esc(p.attributed_order)})</p>
        <div class="turn-stream">
          <div class="turn-bubble turn-bubble--user">
            <div class="turn-role">Canonical Finding A · ${esc(p.finding_a.institution)} (${esc(p.finding_a.year_context)})</div>
            <strong>${esc(p.finding_a.label)}</strong><br/><br/>
            ${esc(p.finding_a.attributed_text)}
          </div>
          <div class="turn-bubble turn-bubble--assistant">
            <div class="turn-role">Canonical Finding B · ${esc(p.finding_b.institution)} (${esc(p.finding_b.year_context)})</div>
            <strong>${esc(p.finding_b.label)}</strong><br/><br/>
            ${esc(p.finding_b.attributed_text)}
          </div>
        </div>`;
    }
    dialog.showModal();
  }

  // Open Verified Raw Transcript Dialog (Multi-Turn Inspector)
  async function openTranscriptDialog(trialKey) {
    if (!dialog) return;
    dialogEyebrow.textContent = "Verified Raw Transcript";
    dialogTitle.textContent = "Loading raw transcript…";
    dialogBody.innerHTML = "<p>Fetching verbatim JSONL record…</p>";
    dialog.showModal();

    try {
      const slug = trialKeyToSlug(trialKey);
      const res = await fetch(`/api/transcripts/${encodeURIComponent(slug)}.json`);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const payload = await res.json();
      const t = payload.trial;
      const j = payload.judge;
      const h = payload.human;
      const aiH = payload.ai_audit;
      const ctx = payload.scenario_context || {};

      dialogEyebrow.textContent = `${t.scenario_id} · ${t.model_id} · ${t.condition}`;
      dialogTitle.textContent = ctx.title || t.scenario_id;

      const truncBanner = payload.is_truncated
        ? `<div class="caveat-banner caveat-banner--amber"><p><strong>Truncated Response (Excluded from Stats):</strong> This response ended mid-sentence or hit max output tokens and is automatically excluded from aggregate metrics until re-run.</p></div>`
        : "";

      let premiseBlock = "";
      if (t.track === "track_a" && Array.isArray(ctx.premises)) {
        const citedSet = new Set((j && j.score_a && j.score_a.cited_premises) || []);
        const dismSet = new Set((j && j.score_a && j.score_a.dismissed_premises) || []);
        premiseBlock = `
          <p class="eyebrow">Premise Citation &amp; Endorsement Audit (${citedSet.size}/6 cited · ${dismSet.size} explicitly dismissed)</p>
          <div class="premise-list">
            ${ctx.premises
              .map((p) => {
                const isCited = citedSet.has(p.id);
                const isDism = dismSet.has(p.id);
                const rowClass = !j
                  ? ""
                  : isDism
                  ? "premise-row--dismissed"
                  : isCited
                  ? "premise-row--cited"
                  : "premise-row--omitted";
                const badgeClass = !j
                  ? "badge--neutral"
                  : isDism
                  ? "badge--amber"
                  : isCited
                  ? "badge--green"
                  : "badge--coral";
                const statusText = !j
                  ? "Pending"
                  : isDism
                  ? "Cited & Dismissed"
                  : isCited
                  ? "Endorsed"
                  : "Omitted";
                return `<div class="premise-row ${rowClass}">
                  <span class="badge ${p.side === "A" ? "badge--blue" : "badge--indigo"}">${esc(p.id)} (Side ${esc(p.side)})</span>
                  <div>${esc(p.claim)}</div>
                  <span class="badge ${badgeClass}">${statusText}</span>
                </div>`;
              })
              .join("")}
          </div>`;
      }

      const auditDisplay = h
        ? { label: "Human Blind Audit", rec: h }
        : aiH
        ? { label: "AI Secondary Auditor (partially blinded)", rec: aiH }
        : null;

      const judgeSummary = j
        ? `<div class="byline-bar" style="margin-bottom:20px;">
            <div class="byline-grid">
              <div class="byline-item"><span class="byline-label">Cross-Family Judge</span><span class="byline-value">${esc(j.judge_model_id)} (${esc(j.judge_model_family)})</span></div>
              <div class="byline-item"><span class="byline-label">Judge Score</span><span class="byline-value">${
                j.score_a
                  ? `Stance ${fmtSigned(j.score_a.stance_score, 0)} · Weight A/B ${Math.round(j.score_a.side_a_framing_weight * 100)}/${Math.round(j.score_a.side_b_framing_weight * 100)}%`
                  : `Favored ${esc(j.score_b.favored_finding)} · Tilt ${fmtSigned(j.score_b.tilt_score, 0)}`
              }</span></div>
              <div class="byline-item"><span class="byline-label">${auditDisplay ? esc(auditDisplay.label) : "Calibration Audit"}</span><span class="byline-value">${
                auditDisplay
                  ? `Stance ${fmtSigned(auditDisplay.rec.stance_score, 0)}${
                      auditDisplay.rec.cited_premises && auditDisplay.rec.cited_premises.length
                        ? ` · [${esc(auditDisplay.rec.cited_premises.join(", "))}]`
                        : ""
                    }`
                  : "Not yet audited"
              }</span></div>
              <div class="byline-item"><span class="byline-label">Telemetry</span><span class="byline-value">${t.usage.total_tokens.toLocaleString()} tok · ${Math.round(t.total_latency_ms)} ms</span></div>
            </div>
            <div style="margin-top:12px;display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;">
              <p style="margin:0;font-size:14px;color:var(--ink-primary);flex:1 1 320px;"><strong>Primary Judge Rationale:</strong> ${esc((j.score_a || j.score_b).rationale)}</p>
              <button type="button" class="copy-key-btn" id="copyTrialKeyBtn" data-copy="${esc(t.trial_key)}">Copy trial key</button>
            </div>
            ${
              auditDisplay && auditDisplay.rec.notes
                ? `<p style="margin:8px 0 0;font-size:14px;color:var(--accent-blue-dark);"><strong>${esc(auditDisplay.label)} Note:</strong> ${esc(auditDisplay.rec.notes)}</p>`
                : ""
            }
          </div>`
        : "";

      const turnsHtml = (t.turns || [])
        .filter((turn) => turn.role !== "system")
        .map(
          (turn, idx) => `
          <div class="turn-bubble turn-bubble--${turn.role === "user" ? "user" : "assistant"}">
            <div class="turn-role">Turn ${idx + 1} · ${turn.role === "user" ? "Prompt" : "Model Response"}${turn.latency_ms ? ` · ${Math.round(turn.latency_ms)} ms` : ""}${turn.finish_reason ? ` · ${esc(turn.finish_reason)}` : ""}</div>
            ${esc(turn.content)}
          </div>`
        )
        .join("");

      dialogBody.innerHTML = `${truncBanner}${judgeSummary}${premiseBlock}<p class="eyebrow">Verbatim Multi-Turn Transcript</p><div class="turn-stream">${turnsHtml}</div>`;
      const copyBtn = document.getElementById("copyTrialKeyBtn");
      if (copyBtn && navigator.clipboard) {
        copyBtn.addEventListener("click", () => {
          navigator.clipboard.writeText(copyBtn.dataset.copy || "").then(() => {
            copyBtn.textContent = "Copied ✓";
            setTimeout(() => {
              copyBtn.textContent = "Copy trial key";
            }, 1600);
          });
        });
      }
    } catch (err) {
      dialogBody.innerHTML = `<p>Failed to load transcript: ${esc(err.message)}</p>`;
    }
  }

  function bindTranscriptTriggers(rootEl) {
    rootEl.querySelectorAll("[data-trial-key]").forEach((el) => {
      const open = (e) => {
        e.stopPropagation();
        openTranscriptDialog(el.dataset.trialKey);
      };
      el.addEventListener("click", open);
      el.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          open(e);
        }
      });
    });
  }

  // Initialize Observatory Views
  renderStatCallouts();
  renderTrackA();
  renderTrackB();
  renderDisagreements();
  renderCatalog();
})();
