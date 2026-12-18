# 2026-12-18 — Forensics: unchecked premises and journal form (NAR_settlement, POGM4)

Why this exists: the author's standing instruction is "structured, precise, and rigorous — even if it takes
more time." Two failures kept costing rewrites near the finish: Claude stated things as fact without checking
them, and drafts did not read like papers in the target journal. This record is the evidence base for
`docs/plans/2026-12-18-premise-and-journal-form-gates.md`.

**How it was read.** Three read-only subagents, 2026-12-18, each told to read named files to the end. The
main session spot-checked the load-bearing citations against the files (marked ✓).
- NAR: read in full: `HANDOFF.md`, `quality_reports/research_journal.md`, `SESSION_REPORT.md`,
  `quality_reports/rulings_log.md`, `quality_reports/questions_for_author.md`. Ledger and memo amendments were
  grepped only.
- POGM4: read in full: `quality_reports/reviews/author_comments_2026-12-18.md`,
  `quality_reports/references/jrer_section_norms.md`, `quality_reports/plans/2026-12-18_jrer-structural-rewrite.md`,
  `quality_reports/research_journal.md`. `SESSION_REPORT.md` lines 2149–2591 were read in full; earlier lines
  were read only in excerpts.
- research-claude: read in full: writer, writer-critic, strategist-critic, `skills/write`, `skills/strategize`,
  `rules/agents.md`, `rules/quality.md`, and the 8-category manuscript rubric. `references/journal-profiles.md`
  was read only in part.

Line numbers are those of 2026-12-18. The paper journals are append-only.

## 1. Unchecked premises

### NAR_settlement (paths relative to the project; J = research_journal.md, S = SESSION_REPORT.md)
| Date | Asserted | Found wrong | Cost (as recorded) | Where |
|---|---|---|---|---|
| 07-31 | One extra donor; Spokane a donor | 15 donors; Spokane opted in (treated) | Manifest and plan fixed | S:87-89 |
| 08-01 | Built designs from plan summaries of the referee report | Referee report never read | "Most of a session"; two silent coding bugs | S:215-231 |
| 08-01 | Donor-pool NO-GO from an Oct-2023 placebo | That month was the jury verdict; result flips | Option E basis changed | J:161, S:360 |
| 08-01 | +$67,317 level shift is a deflator artifact | Coauthor's nominal script reproduces it exactly (10-02) | Letters rewritten | J:814 |
| 08-04 | — | Treatment classification and dates "hand-built and unverified" | Phase V and standing rule 9 created | S:392-403 ✓ |
| 09-02 | "Single-family prices break downward" | Levels rose; it is a growth slowdown | Re-base session; six ledger rows rewritten | S:1417-1503 |
| 09-25 | Earlier paper's within-WA replication, M20 p, intensity p, Table 4 verdicts | Untreated placebo reproduces it; 8 of 11 Table 4 rows withdrawn or reversed | Eight-auditor audit; strategy rounds 1–6 | S:1893-1952 |
| 10-18 → 12-16 | Boston and Worcester (MLS PIN) are untreated comparisons; "kept the offer on display" | MLS PIN changed rules 07-25 to 09-10 2024; only 25% of listings carried an offer (12-15). They are 0.605 of the PPSF synthetic weight | Washington-only reframe; 17-market analysis to an appendix; F-328 open | J:1378-1390 ✓, L:249 |
| 12-15 | A manuscript called finished | Writer-critic 35/100: "every other check passes" while C5(e) fails; placebo dates "when nothing happened" while NAR 2022 rules applied | Rounds reset twice by the author | L:208-224 |

The pattern behind these rows: a date registry existed (rule 9, litigation calendar), but "is this unit really
untreated" was never a registered premise with a search for evidence against it. Records marked verified were
incomplete. (Inference, from S:392-403 and J:1378-1390.)

### POGM4 (J = research_journal.md, S = SESSION_REPORT.md, M = MEMORY.md)
| Asserted | Found wrong | Where |
|---|---|---|
| A correction "0.742–0.748, not 0.877" | Compared log-LQ to level-LQ; 0.877 stands. Critics and a referee item were built on it | S:860-866 |
| Two re-spine proposals, written without reading MEMORY or the journal | Every deliberate omission read as an oversight | J:271-291 |
| Region-clustered p = 0.0053 (published in the paper) | Wrong df; 0.069, wild bootstrap 0.232 | S:731-736 |
| Growth-control columns | `lag()` resolved to `stats::lag`, so the controls were identically zero for months | J:150-154 |
| "Retains significance in M3" and three other prose verdicts | Contradicted by the table on the same page | J:157-162 |
| Citation paraphrases taken from verifier summaries (e.g. "CBRE data", "highway only") | Not in the PDFs; author "emphatic" | M:202-206 |
| Hypothesis theory (r − g chain, "investors price stability") | Author: "where are you getting this stuff from?" | author_comments C45-C50 |
| Whole-manuscript scores of 95–99 | Critic reports state text was "searched, not read" | writer-critic r26:76-82 |

## 2. Journal form

- **POGM4.** JRER norms were first measured on 2026-12-18, from 8 Zotero PDFs, after the author's comments
  (jrer_section_norms.md:3-7 ✓). Until then the style model was the coauthor's draft `077e643` (CLAUDE.md R9 ✓).
  R9 sent every qualifier to the appendix, which produced a 58-page appendix. Writer-critic closed the stage at
  96; the plan concedes the critics "scored compliance … not whether the paper reads like a JRER article"
  (plan:43-45 ✓). The author's own criticisms:
  - results in the introduction before the hypotheses (C15);
  - undefined internal vocabulary: label, slice, cell, window, lineage, CR1;
  - a data section that mixes design with data (C73);
  - unsourced theory.
- **NAR.** On 10-04 the author named Cheng, D'Lima, Lin & Yang (2025, REE) as the model for presentation and
  progression (S:2681-2685 ✓). No REE exemplar was read before the first draft (09-03). After that came at
  least 15 sequential passes on vocabulary, structure and length:
  - the casual-reader rewrite and decisions 77–83 (J:1411-1451);
  - 55 Word comments (J:1453);
  - a letter cut from 18 to 8 pages.
- **The pipeline** (research-claude, read):
  - Neither `agents/writer.md` nor `skills/write` has an exemplar or journal-profile step.
  - `references/journal-profiles.md` is written by hand: requirements and referee weights, not form.
  - `pre writer` checks only that estimation and the render are done.
  - Writer-critic's 8 categories hold fixed global rules (INV-5 abstract ≤150 words, INV-6 JEL codes) that the
    profile never overrides. JRER's profile says neither applies.
  - Nothing measures page budget, exhibit count, appendix size, section order or intro structure against the
    journal.

## 3. Mechanisms that exist and why they missed

- **`design sign`** (`pipeline.py:515-530` ✓) checks power and size files and the `models:` map. It never
  checks the treatment, the comparison units or any premise.
- **`source_check`** matches the treatment quote verbatim, but only warns, and it is not run at sign.
- **`skills/strategize/SKILL.md:27-30` ✓** lets missing inputs go ahead as "ASSUMED placeholders, each
  flagged".
- **strategist-critic:40 ✓** asks for a located quote for every treatment, date and institutional fact. It is
  a judgment call, the critic has only Read/Grep/Glob, and it can only see what the dispatch hands it.
- **Escalation** counts rounds only (`pipeline.py:1591-1608` ✓). No check looks for a recurring finding or a
  shrinking open count. The one exception: spec findings older than 7 days block commits.
- **Critic read limits** ("searched, not read") are reported, but still count as a pass.
