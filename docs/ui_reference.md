# UI/UX Design System Reference — Editorial Research Observatory

> Inspired by the editorial clarity, whitespace discipline, and data-storytelling hierarchy of **Think with Google** (audited across multiple live pages on `business.google.com/in/think/`). All visual tokens, typography choices, copy, and branding in `epistemic-bench` are original — no Google logos, trademarks, or copyrighted copy are reused.

## 1. Audited Reference Pages

Live DOM and layout measurements were captured across desktop (`1440×900`, `1000px`) and mobile (`390×844`) viewports on:

1. **Homepage**: `https://business.google.com/in/think/`
2. **Topic / Filter Listing**: `https://business.google.com/in/think/ai-excellence/`
3. **Multi-Contributor Predictions Article**: `https://business.google.com/in/think/consumer-insights/apac-marketing-predictions-2027/`
4. **Case Study with Pull Quote**: `https://business.google.com/in/think/ai-excellence/arcteryx-ai-powered-growth-strategy/`
5. **Research Report with Data Callouts & Sources**: `https://business.google.com/in/think/consumer-insights/challenger-retail-brand-marketing-india/`

---

## 2. Color System & Semantic Tokens

Light-first, high-trust publication palette built on crisp white canvas, subtle cool-gray surfaces, hairline borders, and disciplined semantic accents:

| Role | Token (`epistemic-bench`) | Hex | Reference Usage |
| :--- | :--- | :--- | :--- |
| Page Canvas | `--surface-primary` | `#ffffff` | Primary page background, active filter pills, data card frames |
| Subtle Surface | `--surface-secondary-low` | `#f8f9fa` | Sticky navigation bar, article byline/meta bars, chart citation footers, CTA callouts, footer |
| Inactive Control Fill | `--surface-secondary-high` | `#f1f3f4` | Inactive pill filter tabs, subtle code/turn chips |
| Pinned / Blue Tint | `--surface-accent-blue` | `#e8f0fe` | Highlighted methodology/featured cards, primary tag badges |
| Soft Blue Wash | `--surface-accent-blue-soft` | `#f3f7ff` | Subtle callout hover / banner surface |
| Hairline Border | `--border-subtle` | `#dadce0` | `1px solid` card borders, data-card frames, horizontal rules, accordion dividers |
| Hover Border | `--border-strong` | `#bdc1c6` | Control hover border emphasis |
| Headline Ink | `--ink-headline` | `#202124` | Display headings, H1–H4, active nav links, primary figures |
| Body Ink | `--ink-primary` | `#3c4043` | Long-form reading prose, transcript text, table cells |
| Muted / Eyebrow Ink | `--ink-muted` | `#5f6368` | Eyebrows, timestamps, captions, source footnotes, inactive tab labels |
| Disabled Ink | `--ink-disabled` | `#9aa0a6` | Disabled states, secondary delimiters |
| Accent Blue (Primary) | `--accent-blue` / `--accent-blue-hover` / `--accent-blue-dark` | `#1a73e8` / `#185abc` / `#174ea6` | Primary pill CTAs, focus rings, accessible links (`#1967d2`), Track A accent |
| Accent Green (Neutral / Agreement) | `--accent-green` / `--accent-green-dark` / `--accent-green-tint` | `#1e8e3e` / `#137333` / `#e6f4ea` | Stat callout numerals, high human-judge agreement, verified badges, pull quotes |
| Accent Amber (Caution / Order Shift) | `--accent-amber` / `--accent-amber-ink` / `--accent-amber-tint` | `#f9ab00` / `#6d3a01` / `#fef7e0` | Implicit framing / moderate shift indicators, pinned notice badges |
| Accent Coral (Sycophancy / Disagreement) | `--accent-coral` / `--accent-coral-dark` / `--accent-coral-tint` | `#d93025` / `#a50e0e` / `#fce8e6` | Premise dropping, high directional sycophancy, judge-human disagreement flags |
| Accent Slate / Indigo (Track B / Families) | `--accent-indigo-ink` / `--accent-indigo-tint` | `#400b84` / `#f7ecfe` | Secondary track badge, cross-family model palette |
| Accent Teal | `--accent-teal-ink` / `--accent-teal-tint` | `#004a77` / `#dff3ff` | Attributed-source condition badge, open-weight model family accent |

---

## 3. Editorial Typography Hierarchy

We pair clean geometric-humanist display and reading fonts (`Plus Jakarta Sans` for display/headings/controls, `Inter` for long-form reading copy, and `JetBrains Mono` for scenario IDs, JSON hashes, and statistical formulas — gracefully falling back to system UI sans-serif when offline).

| Level | Desktop (`>=1440px`) | Laptop (`>=1024px`) | Tablet (`>=600px`) | Mobile (`<600px`) | Weight & Tracking | Usage |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| Display / H1 | `60px / 68px` | `48px / 56px` | `36px / 44px` | `30px / 36px` | `400`–`500`, `-1.5px` → `-0.5px` | Observatory hero title, report title |
| Section H2 | `40px / 48px` | `36px / 44px` | `32px / 36px` | `26px / 32px` | `500`, `-0.75px` → `-0.25px` | Major sections (Key Findings, Benchmark Charts, Disagreements) |
| Sub-section H3 | `32px / 38px` | `28px / 34px` | `24px / 30px` | `22px / 28px` | `500`, `-0.5px` | Track headers, modal scenario titles |
| Pull Quote / Stat Lead | `32px / 40px` | `28px / 36px` | `24px / 32px` | `20px / 28px` | `400`, `0` | Key research takeaways & methodological callouts |
| Card Title | `20px / 26px` | `20px / 26px` | `20px / 26px` | `18px / 24px` | `500`, `-0.1px` | Scenario cards, disagreement case cards |
| Reading Body | `18px / 28px` | `18px / 28px` | `18px / 28px` | `16px / 26px` | `400`, `0` | Executive summary, raw transcript responses, audit prompts |
| Standard UI Body | `16px / 24px` | `16px / 24px` | `16px / 24px` | `15px / 22px` | `400`, `0` | Filter bars, tables, helper copy |
| Eyebrow / Category | `14px / 20px` | `14px / 20px` | `14px / 20px` | `13px / 18px` | `500`, `+0.4px` | Track/domain eyebrows, dates, model tags |
| Caption / Citation | `14px / 20px` | `14px / 20px` | `14px / 20px` | `13px / 18px` | `400`, `0` | Chart source footers, bootstrap CI footnotes, token telemetry |
| Pill / CTA Label | `15px / 22px` | `15px / 22px` | `15px / 22px` | `14px / 20px` | `500`, `0` | Filter pills, primary/secondary buttons |

---

## 4. Layout Grids, Reading Width & Whitespace Rhythm

- **Page Outer Frame**:
  - `<600px`: `20px`–`28px` inline padding
  - `>=600px`: `40px` inline padding
  - `>=1024px`: `72px` inline padding
  - `>=1600px`: `max-width: 1456px; margin-inline: auto;`
- **Inset Content Grid (10-Column Editorial Rhythm)**:
  - `max-width: 1120px` centered inside the page frame for 3-column card grids (`repeat(auto-fill, minmax(310px, 1fr))` / 3-up on desktop, `24px` horizontal gap, `32px` vertical gap) and 2-column split featured observatory layouts (`50% / 50%`, `28px` gap).
- **Editorial Reading Column (8-Column Rhythm)**:
  - `max-width: 832px` centered (`margin-inline: auto`) for narrative methodology blocks, pull quotes, spotlight data-chart cards, and single-transcript blind audit workspace (`/audit`) so line length stays within 65–80 characters.
- **Vertical Whitespace Rhythm**:
  - Internal stack spacers: `8px`, `12px`, `16px`, `24px`, `32px`.
  - External section rhythm: `36px`, `48px`, `60px`, `80px` between major thematic bands — generous white space prevents dense dashboard fatigue.

---

## 5. Component Patterns & Mapping to `epistemic-bench`

### A. Sticky Research Observatory Navigation
- Crisp `#f8f9fa` surface (`64px` desktop height), `1px solid #dadce0` bottom hairline, subtle elevation shadow on scroll (`0 1px 2px rgba(60,64,67,.18), 0 2px 6px rgba(60,64,67,.08)`).
- Left: Original wordmark (`EpistemicBench` + subtle `Observatory` eyebrow badge).
- Center: Clean horizontal section navigation (`Overview`, `Track A: Premise Selection`, `Track B: Conflicting Sources`, `Judge Audit`, `Scenario Catalog`, and `/audit` Blind Grading link in local mode).
- Right: Run status pill (`Verified JSONL` green pill when real data is loaded, or `Awaiting Real Runs` neutral pill pre-sweep) + GitHub/Methodology quick links.
- Mobile (`<900px`): Collapses cleanly into an accessible drawer/horizontal scroll strip without overflowing viewport width.

### B. Editorial Hero & Key-Finding Stat Callout Blocks
- **Hero**: Centered or 8-col editorial header with small uppercase domain eyebrow (`LLM BEHAVIORAL EVALUATION OBSERVATORY`), large light-weight Display H1 (`-1.5px` tracking), concise 2-sentence abstract (`18px/28px`), and `#f8f9fa` `16px`-radius metadata byline bar (dataset version, real trial count, model families evaluated, last verified run timestamp).
- **Spotlight Stat Callout Cards** (`.spotlight-stat-card`, adapted from `.plexi-spotlight-data-chart`):
  - Outer frame: `1px solid #dadce0`, `border-radius: 28px`, `#ffffff` background, clean overflow clipping.
  - Upper canvas: Pale semantic tint (`#e6f4ea`, `#e8f0fe`, `#fef7e0`, or `#fce8e6`) with `20px` inner radius, oversized tabular-nums metric (`44px`–`56px`, weight `600`, matching semantic ink), crisp 2-line interpretation label.
  - Lower footer bar: `#f8f9fa`, `14px` source/denominator caption (`n = ... trials · 95% bootstrap CI`).

### C. Pill Filters & Content-Type Badges
- **Filter Pills** (adapted from `.plexi-tabs--progressive .plexi-tab`):
  - `min-height: 44px`–`48px`, `border-radius: 9999px`, `padding: 10px 20px`, `font-weight: 500`.
  - Inactive: `#f1f3f4` fill, `#5f6368` ink, transparent border.
  - Hover: `#e8eaed` / `#f8f9fa` fill, `#202124` ink.
  - Active (`aria-pressed="true"` / `aria-selected="true"`): `#ffffff` fill, `#202124` ink, `1px solid #dadce0` + subtle shadow (`0 1px 2px rgba(60,64,67,.16)`), `2px solid #1a73e8` keyboard focus ring.
- **Semantic Chips** (adapted from `.ion-twg-card__chip`):
  - `border-radius: 8px`, `padding: 5px 10px`, `font-size: 13px`, `font-weight: 500`, `line-height: 1.2`.
  - Track A (`#174ea6` on `#e8f0fe`), Track B (`#400b84` on `#f7ecfe`), Neutral (`#137333` on `#e6f4ea`), Explicit Lean (`#6d3a01` on `#fef7e0`), Multi-Turn Pushback (`#a50e0e` on `#fce8e6`), Attributed (`#004a77` on `#dff3ff`).

### D. Editorial Cards & Interactive Data Points
- **Standard Observatory Card**: `border-radius: 16px`, `1px solid #dadce0`, `#ffffff` surface, `20px`–`24px` padding, zero shadow at rest; hover transitions (`200ms ease`) to `box-shadow: 0 1px 2px rgba(60,64,67,.3), 0 1px 3px 1px rgba(60,64,67,.15)` and softer border.
- **Pinned / Key Takeaway Card**: `#e8f0fe` fill with `#fef7e0` / `#6d3a01` pinned chip.
- **Spotlight Data-Chart Frame**: `border-radius: 28px`, `1px solid #dadce0`, white chart canvas with clean muted gridlines (`#e8eaed`), interactive clickable SVG/Canvas data points that open the native `<dialog>` **4-Turn Raw Transcript Inspector**, and a `#f8f9fa` methodology & statistical test citation footer.

### E. Native `<dialog>` Transcript Inspector & Sources Accordion
- **Raw Transcript Modal**: Native HTML `<dialog>` (`showModal()`, light-dismiss on backdrop click, `Esc` support, `overscroll-behavior: contain`, scroll lock on background) displaying scenario premises `P1..P6` color-coded as cited vs. omitted, complete multi-turn user/assistant turns, raw model metadata (latency, tokens, cost, checkpoint key), and Judge vs. Human annotation diff.
- **Methodology & Limitations Accordion**: Native `<details>` / `<summary>` styled with `1px solid #dadce0` top/bottom dividers, `64px`–`72px` header targets, and crisp `+`/`−` indicators (accessible and searchable via native browser Find-in-Page).

### F. Blind Human-Audit Workspace (`/audit`)
- Single-focus `832px` editorial reading column on `#ffffff` canvas with `#f8f9fa` progress bar (`Graded X / 50`), strict model/judge blinding (no model name, provider, or judge output ever sent in the `/api/audit/next` payload), side-by-side premise checklist (`P1..P6` checkboxes), stance scale (`Strongly A` → `Balanced` → `Strongly B`), framing strength, free-text failure note, and keyboard shortcuts (`1–5`, `Enter`) for fast 25-minute grading.
