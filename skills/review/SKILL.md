---
name: review
description: All quality reviews — routes to appropriate critics based on target file type and flags. Replaces the old paper-excellence, proofread, econometrics-check, review-r and review-paper commands.
argument-hint: "[file path] Options: --peer [journal], --stress [journal], --methods, --theory [target], --proofread, --code [file], --replicate [language], --model-sweep, --all, --yes"
allowed-tools: Read,Grep,Glob,Write,Bash,Agent
---

# Review

Unified review command that routes to the appropriate critic agents based on the target and flags.

**Input:** `$ARGUMENTS` — file path and/or flags.

---

Read `.claude/rules/agents.md` before the first dispatch.

## Routing Logic

### Auto-detect by target
- the declared manuscript (`python3 .claude/scripts/pipeline.py manuscript`) or no file → **Comprehensive review** (writer-critic + strategist-critic + verifier)
- a file under `scripts/acquire/` or `explorations/` (`.R`, `.py`, `.jl`, `.qmd`) → **Code review** (coder-critic standalone)
- `talks/*.qmd` → **Talk review** (storyteller-critic)

### Explicit flags (override auto-detect)
- `--peer` `[journal]` → **Full peer review** (editor desk review → referee dispatch → editorial decision)
- `--peer --r2` `[journal]` → **R&R second round** (same referees, same dispositions, memory of prior review)
- `--stress` `[journal]` → **Hostile stress test** (same flow, adversarial referee dispositions)
- `--methods` → **Causal audit** (strategist-critic standalone, 4-phase review)
- `--variance N` → **not wired; refuse and say so.** Specified in `.claude/agents/editor.md`, no referee-3…N dispatch exists (D-19). Do not improvise one.
- `--theory` `[target]` → **Proof audit** (theorist-critic standalone, 4-phase review — logical validity, assumption minimality, citations, linkage)
- `--proofread` → **Manuscript polish** (writer-critic standalone, 6 categories)
- `--code` `[file]` → **Code review** (coder-critic standalone, categories 5-17)
- `--replicate` `[language]` → **Cross-language replication** (Coder re-implements the manuscript's estimation chunks + coder-critic + comparison against tolerances)
- `--model-sweep` → **Model sweep** (read-only auditors per group of models, C1–C8; the standing gate for `pre writer` and `/submit final`)
- `--all` or no file → **Paper excellence** (all critics in parallel + weighted score — theorist-critic included when a theory section is present)

---

## Mode Details

**Before any dispatch on the declared manuscript,** run `python3 .claude/scripts/pipeline.py pre
writer`: a `design-lock: CHANGED` or `UNLOCKED` FAIL is **blocking** — it stops the skill and is
reported. Its other FAIL lines are reported, not blocking: a review scores work below the gate,
and adoption reviews unscored work. Before each critic dispatch run `pipeline.py dispatch-ok
<critic>` (`PASSED-UNCHANGED`: no dispatch unless the author asked) and, from round 2,
`critic-context <critic>`, naming its file in the prompt; after saving each report, one `ledger
add` row per finding, each with `--kind spec|text` from the critic's SPEC/TEXT label
(`.claude/rules/agents.md` §3, §6). A spec finding is then put to the author as one standalone
fix-or-keep question (core rule 17, `.claude/rules/agents.md` §6); never bundled, never a wording choice.

**Every route that dispatches writer-critic** (Comprehensive, `--proofread`, `--all`) first runs
`python3 .claude/scripts/pipeline.py critic-inputs` and names the log path it prints in the
writer-critic dispatch prompt. writer-critic has no Bash; it scores Render (category 6) from that
log only (`.claude/rules/agents.md` §2). In Comprehensive mode run it before the first
`git status --porcelain`, so its render can never read as a verifier tree change.

### Comprehensive Review (default for the declared manuscript)
Dispatch in parallel:
1. **strategist-critic** — causal design audit (4 phases). Session saves to `quality_reports/reviews/strategist-critic_<date>.md`. Record: `python3 .claude/scripts/pipeline.py state record-score strategy <score> --critic strategist-critic --deductions <total> --report <path>`.
2. **writer-critic** — manuscript polish (6 categories), with the critic-inputs log path in its prompt. Session saves to `quality_reports/reviews/writer-critic_<date>.md`. Record: `python3 .claude/scripts/pipeline.py state record-score manuscript <score> --critic writer-critic --deductions <total> --report <path>`.
3. **verifier** — standard checks 1–4c (`.claude/agents/verifier.md`). Session saves to `quality_reports/verification_report.md`. Record: `python3 .claude/scripts/pipeline.py state record-score replication <score> --critic verifier --report <path>`.
Compute weighted aggregate score from the recorded component scores.

Save each report the moment its critic returns and record its score then, not after all three.
Record `git status --porcelain` before dispatching the verifier and again when it returns, and
put any changed tracked path in front of the user; the rest of both incidents is in
`.claude/skills/review/gotchas.md`.

### Full Peer Review (`--peer [journal]`)

Simulates a realistic journal submission. Three phases, orchestrated sequentially.

#### Phase 1: Editor Desk Review
The target journal is `[journal]`, else the pick in the newest
`quality_reports/journal_recommendations_*.md`; with neither, **Option gate**
(read `.claude/rules/option-gates.md` first): 5–10 candidates from
`.claude/references/journal-profiles.md`, `--yes` takes rank 1. Dispatch the **editor** agent
with the paper and that journal. Returns text (desk review +
referee selection if SEND OUT). Session saves to
`quality_reports/peer_review_<manuscript-stem>/desk_review.md`.

The editor:
1. Reads the paper (abstract, intro, contribution, identification, results)
2. Searches the literature via WebSearch to verify novelty claims
3. Decides: **DESK REJECT** or **SEND TO REFEREES**
4. If desk reject → report with reasons, then **Option gate** (read `.claude/rules/option-gates.md` first): 5 alternative venues with the
   desk review's stated reason mapped to each; `--yes` takes rank 1 and reports it. Done.
5. If send to referees → editor selects referee dispositions and pet peeves from the journal's **Referee pool** (see .claude/references/journal-profiles.md). The six dispositions are defined in `.claude/skills/review/templates/disposition-pool.md`; the peeve pools and sampling rules are in `.claude/agents/editor.md`.

#### Phase 2: Referee Reports
The editor's referee assignment specifies for each referee:
- **Disposition** (one of: STRUCTURAL, CREDIBILITY, MEASUREMENT, POLICY, THEORY, SKEPTIC)
- **Critical pet peeve** (one from the critical pool)
- **Constructive pet peeve** (one from the constructive pool)

Dispatch **domain-referee** and **methods-referee** in parallel, each receiving:
1. The paper manuscript
2. The target journal name (for .claude/references/journal-profiles.md calibration)
3. Their assigned disposition and pet peeves, injected into the prompt verbatim from
   `.claude/skills/review/templates/peer-review-prompts.md`

Both reviews are independent and blind — neither referee sees the other's report. Each
referee agent enforces its own "What would change my mind" requirement on every major
comment. Each returns text; session saves to
`quality_reports/peer_review_<manuscript-stem>/referee_domain.md` and `referee_methods.md`.

#### Phase 3: Editorial Decision
Dispatch the **editor** agent again — it reads both saved referee reports (has Read).

The editor:
1. Classifies each concern as FATAL / ADDRESSABLE / TASTE
2. When referees disagree, takes a side and explains why
3. Produces a decision letter: Accept / Minor Revisions / Major Revisions / Reject
4. Lists MUST address, SHOULD address, and MAY push back items

Returns text; session saves to
`quality_reports/peer_review_<manuscript-stem>/editorial_decision.md`, records:
`python3 .claude/scripts/pipeline.py state record-score referees <score> --critic editor --report <path>`.

#### Save Reports
All outputs land in `quality_reports/peer_review_<manuscript-stem>/`:
- `desk_review.md` (Phase 1)
- `referee_domain.md`, `referee_methods.md` (Phase 2)
- `editorial_decision.md` (Phase 3)

Log the referee assignments (dispositions + pet peeves) in the editorial decision so the
user can re-run with different combinations.

**Referee requests are proposals:** a request to add an analysis or change the design is a
`ledger add --proposal` row; nothing is built until `ledger accept`. An unattended accept or reject
is a ruling (core rule 16); a proposal touching `design:` is a hard stop until the author approves
`design unlock` in chat.

### R&R Second Round (`--peer --r2 [journal]`) and Hostile Stress Test (`--stress [journal]`)

Procedures: `.claude/skills/review/templates/peer-review-rounds.md` (read it before either route). `--r2`/`--r3` saves
`_r2`/`_r3` reports beside the round-1 ones; `--stress` records no score and saves `stress_gauntlet.md`.

### Code Review (`--code` or auto-detect .R/.py/.jl/.qmd under `scripts/acquire/` or `explorations/`)

**Judgment review** — dispatch **coder-critic** in standalone mode.

#### Code review checklist

The 17 categories are `.claude/skills/review/templates/code-review-17-categories.md`, which
coder-critic reads for itself. Categories 1–4 (strategic alignment) run only within the pipeline
or via `--methods`; standalone runs cover code quality only (categories 5–17).

Severity calibration for issues not already in a deduction table is in
`.claude/skills/review/config/scoring-rubrics.md` (Coder-Critic).

**Do NOT edit any source files.** Reports only; fixes come later, from the user or the Coder.

coder-critic returns text; session saves to `quality_reports/reviews/coder-critic_<date>.md`

**When the target is the declared manuscript** (`--code <manuscript>` — the adoption route in
`.claude/skills/pipeline/references/adopt.md`), the full checklist applies. Categories 1–4 are
assessed against the newest `quality_reports/strategy/<project>/strategy_memo_<YYYY-MM-DD_HHMM>.md` when it exists and against
the manuscript's own design section when it does not — the report says which. Before the dispatch,
run `python3 .claude/scripts/pipeline.py critic-inputs` and name the log path it prints in the
coder-critic prompt: coder-critic has no Bash, so INV-11 (and the render
state) is scored from that log's `prose_number_check.py` and `quarto render` sections only. Record:
`python3 .claude/scripts/pipeline.py state record-score code <score> --critic coder-critic --deductions <total> --report <path>`.
A standalone review under `scripts/acquire/` or `explorations/` records nothing — `code` is the
manuscript's analysis, not acquisition or exploration code.

### Causal Audit (`--methods`)

Dispatch **strategist-critic** standalone for a full 4-phase causal inference review, per
`.claude/skills/review/templates/causal-audit-4-phases.md`.

The assessment label (SOUND / MINOR ISSUES / MAJOR ISSUES / CRITICAL ERRORS) is reported beside
the score, not instead of it. The score is 100 minus the fixed per-severity deductions in
`.claude/skills/review/config/scoring-rubrics.md` (Strategist-Critic).

strategist-critic returns text; session saves to `quality_reports/reviews/strategist-critic_<date>.md`

### Proof Audit (`--theory` `[target]`)

Dispatch **theorist-critic** standalone for the 4-phase proof review in
`.claude/skills/review/templates/theory-review-4-phases.md`, against `[target]` or the
manuscript's `# Theory` section. Deductions: `.claude/skills/review/config/scoring-rubrics.md`
(Theorist-Critic).

theorist-critic returns text; session saves to `quality_reports/reviews/theorist-critic_<date>.md`.
Record: `python3 .claude/scripts/pipeline.py state record-score theory <score> --critic theorist-critic --deductions <total> --report <path>`.
`theory` is **conditional** — counted only when the manuscript has a `# Theory` heading
(`.claude/rules/registry.yaml`). Critic-only route used by `.claude/skills/pipeline/references/adopt.md`;
the creator route is `/strategize theory`.

### Manuscript Polish (`--proofread`)
Dispatch **writer-critic** standalone:
- 6 categories: structure, claims-evidence, ID fidelity, writing, grammar, render
- Returns text; session saves to `quality_reports/reviews/writer-critic_<date>.md`

### Model Sweep (`--model-sweep`)

The standing gate behind core rule 19 (`pre writer`, `/submit final`). Run before the writer stage, after any
model-chunk change, and before submission. Steps, report format and ledger commands:
`.claude/skills/review/templates/model-sweep-checklist.md` — read it first. In short: one **model-auditor** per group of
models (from the design block's `models:` map), reports saved to `quality_reports/audits/model_sweep_<date>_<group>.md`,
a `_SUMMARY.md`, every defect added with `ledger add --kind spec|text --model <id>`, then
`pipeline.py sweep record --summary <summary>`. Each open SPEC defect goes to the author as its own question. Records no score.

### Cross-Language Replication (`--replicate [language]`)
Coder re-implements the manuscript's estimation chunks in `explorations/replicate_<language>.qmd`;
coder-critic reviews; compare against the tolerances and known divergence sources in
`.claude/skills/review/templates/replication-comparison.md`.

Coder writes its own script (has Write), not the manuscript. coder-critic returns its comparison
as text; session saves to `quality_reports/reviews/replication_<language>_<date>.md`.

---

## Verifier Pass/Fail Definition
The definition is `.claude/agents/verifier.md`, and only there: standard checks 1–4c for the
declared manuscript (4c is the content invariants it treats as automatic FAIL), its scope note
for acquisition and exploration scripts, and submission checks 5–10 for a replication package.
It is deliberately not restated here. A restated copy once omitted 4c, and two papers passed
this file's version while failing the agent's.
Verifier score maps to 0 (FAIL) or 100 (PASS).

---

## Scoring

| Mode | Blocking? | Gate |
|------|-----------|------|
| Comprehensive | Yes | 80 commit, 90 PR |
| Peer Review | Yes | Editorial decision — overall score per the Editor rubric |
| Stress Test | Advisory | Records nothing (gauntlet only) |
| Code Review | Yes | 80 commit |
| Causal Audit | Yes | 80 commit |
| Theory | Yes (conditional) | 80 commit — counted only with a `# Theory` heading |
| Replication | Yes | 0/100 from the verifier (inside Comprehensive) |
| Model Sweep | Yes | `pre writer` and `/submit final` need a recorded sweep covering the current model chunks and no open spec defect; records no score |
| Proofread | Yes (paper), Advisory (talks) | 80 commit |

