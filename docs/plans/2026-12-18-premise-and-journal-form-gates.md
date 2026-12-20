# Plan: premise and journal-form gates (2026-12-18)

**Status:** Decisions approved (author, 2026-12-18, §5a). A1–A3 built (`223e475`). E1–E5 built, with A6's NOT SCORED refusal (branch `feat/premise-gate`). A4 built (premise-critic + `premise review`, same branch). A5 built (same branch). B1–B4 built (branch `feat/journal-form`, from `feat/premise-gate`). Open: B5–B7, C.
**Evidence:** `docs/audits/2026-12-18_nar-pogm4-forensics.md` (incidents with file:line; ✓ = spot-checked).
**Governing instruction (author):** "structured, precise, and rigorous — even if it takes more time." When
accuracy and speed conflict, the gate wins and the work waits.

## 1. The two problems, stated from the record

1. **Work proceeds on an unchecked premise.** This was the costliest pattern in both papers.
   - NAR: comparison markets assumed untreated (Spokane 07-31, MLS PIN 10-18 → 12-16); a placebo date that was
     the jury verdict; claims copied from plan summaries without reading the referee report.
   - POGM4: a "correction" built on mismatched variables; citation paraphrases from verifier summaries;
     theory with no source.
   - Each premise was found false only after models, prose and letters had been built on it.
   - The pipeline has no gate that requires a premise to be checked. `design sign` checks power, size and the
     `models:` map only. `source_check` only warns. `/strategize` lets ASSUMED placeholders through. The one
     demand for located quotes is a judgment call by a critic that cannot fetch sources.
2. **Drafts do not have the target journal's form.**
   - Neither paper's writer read exemplar papers from the target journal before drafting. JRER norms were
     measured for the first time on 2026-12-18, after the author's comments. REE's model paper (Cheng et al.)
     was named by the author on 10-04, a month after the first draft.
   - Writer-critic scores compliance with fixed global rules. Nothing measures length, section order, intro
     structure, exhibit count or appendix size against the journal.
   - Result: POGM4 scored 96 at 91 pages with a 58-page appendix. NAR took 15+ sequential style passes.

## 2. Design principles

These come from the agent-harness memo (`~/Research/docs/2026-12-18_agent-pipeline-handoff.md`), applied to
what the record shows.

- **Contracts before generation.** "Done" for a design or a draft is written down first and checked by a
  script where possible: the premise registry, the journal norms.
- **Counter-evidence is a required step, not a reviewer's option.** Every "untreated / unaffected /
  unchanged" premise gets a recorded search for evidence against it.
- **A gate fails closed.** A check that only warns, or a critic that "searched, not read", does not count as a
  pass.
- **Every real failure becomes a regression case.** Each incident in the forensics record that a gate below
  should catch becomes a fixture case. The gate is not done until that case fails it.

## 3. Work items

### A. Premise registry and gate (problem 1). First, because it is the costliest.

**A1. Premise registry.** `quality_reports/premises.md`, written only through `pipeline.py premise add|verify|challenge`
(like the findings ledger).
- One row per factual premise the design rests on:
  - each unit's treatment status;
  - each event date;
  - each data-coverage fact (start year, units with data);
  - each institutional rule the identification uses.
- Fields:
  - id and claim;
  - kind (`treatment`, `date`, `coverage`, `rule`, `other`);
  - status: UNVERIFIED, VERIFIED or CONTRADICTED;
  - evidence;
  - challenge;
  - checked date.
- Evidence is one of:
  - a source-registry id whose quote passes `source_check` (verbatim and located), or
  - a manuscript or exploration chunk label plus the value it printed.
- A sentence from a plan, memo, handoff or earlier prose is never evidence. It must be traced back to its
  source.

**A2. Counter-evidence (the challenge field).** For every premise of the form "X is untreated, unaffected,
unchanged or absent", VERIFIED also needs a recorded challenge:
- the searches run (Zotero via ZotPilot, archived rules pages, the data itself), each with its query;
- what was found;
- the verdict.

The MLS PIN case is the test: its rules-page quote was real, but its own compensation timeline contradicted
it.

**A3. The gate.** Each step below refuses while any premise that the design block names (the treatment, the
comparison units, the windows) is not VERIFIED:
- `design sign`;
- `pre coder`;
- `/strategize`'s exit.

ASSUMED placeholders may still appear in a strategy draft, but they block sign.
- `source_check` becomes blocking for premise evidence: at sign and in commit-check. It stays warn-only for
  manuscript prose tags (no change there).
- CONTRADICTED stops all work on the dependent models and is put to the author as a standalone question (as a
  spec finding is).

**A4. Who checks.** Decision D1 in §5 chooses between a new `premise-critic` agent and extending
strategist-critic.
- Either way, the checker needs web and ZotPilot tools; Read/Grep/Glob only is the gap today.
- It does its own searches; it does not judge the memo's account of them.
- Its findings are SPEC.
- **Built (2026-12-18):** `agents/premise-critic.md` (Read/Grep/Glob, WebSearch/WebFetch, ZotPilot; registry
  `role: infrastructure`). `pipeline.py premise review --report quality_reports/reviews/premise-critic_<date>.md`
  records it in `quality_reports/premise_review.json`, refused unless the critic's read receipt covers the whole
  registry and the front matter through the `design:` block, every premise has a `VERDICT` and two `SEARCH`
  lines in two places, and an `UNREGISTERED:` line is present. The record binds the registry's sha256 and the
  block's design hash; the `premises` gate (design sign, pre coder) wants it fresh, every verdict CONFIRMED and
  nothing unregistered. Regression case: the MLS PIN shape (registry challenge upheld, critic finds the
  timeline) is refused at sign. Also closed: `quality_reports/reads/` was writable by a session, so a critic's
  read could be forged; design-guard now refuses Edit/Write there and Bash writes or interpreters naming it.

**A5. Re-derivation rule for summaries.** A claim about what a source, a script or an earlier result says is
stated only after reading that source in this session. This is already core rule 3 and the global rule, but
it is judgment.
- **Mechanical part (writer side):** every paraphrase of a cited work in the literature, hypothesis and theory
  sections carries a `.src` tag or a ZotPilot passage id. `/verify-claims` runs at `post writer`, not only at
  `/submit final`.
- **Mechanical part (prose side):** a prose sentence about one of our own results must be bound to the model
  (core rule 14 already does this).
- **Built (2026-12-18):** `scripts/citation_source_check.py` flags every sentence citing a work (`@key`) in a
  literature, related/prior work, hypothesis, theory, conceptual-framework or framework section (and its
  subsections; a project may set `paraphrase-sections:`) that is neither in a `.src` span nor carries
  `<!-- zp:<doc_id>:<chunk> -->`. `post writer` gains two predicates: `citation-sources` (that script) and
  `verify-claims` (a passing `/verify-claims` recorded over the manuscript's current bytes, claim-verifier
  completed after the writer's last completion). The writer agent gains ZotPilot so it can read the passage
  it tags. Theory sections written by the theorist are checked at `post writer`, not `post theorist`.

**A6. Critic read limits fail the category.** A critic report that says it "searched, not read" any part of
its target scores that category NOT SCORED. `record-score` refuses a pass while any category is NOT SCORED
(the same mechanism as L-005's Render).

### B. Journal form (problem 2)

**B1. Target journal declared.** The project `CLAUDE.md` gains `target-journal: <name>`.
- Today it is free text (POGM4 line 8) or absent (NAR).
- check_install warns when it is absent.

**B2. Journal norms from exemplars (new step, `/write norms`).** Before the first draft:
- Pick N recent research articles from the target journal in the Zotero library (ZotPilot `advanced_search`
  by publication). **The author approves the list** and may name a model paper (as with Cheng et al.).
- Read each one to the end, and record the depth honestly per paper. POGM4's file claimed "nothing was
  skipped" and then listed what was skipped.
- Measure what POGM4's file measured:
  - pages, body/appendix split, prose words;
  - abstract words and numbers;
  - intro words, paragraph count, move order (where results first appear relative to the hypotheses);
  - section order and headings;
  - data-section words;
  - exhibits in body and appendix;
  - equations;
  - voice;
  - citation style (pinpoint pages or not).
- Output: `quality_reports/references/<journal>_section_norms.md`, with a table of each measure across papers
  (range and median) plus per-section guidance.
- POGM4's `jrer_section_norms.md` is the prototype. Its gaps (partial reads, ranges labelled as medians) are
  what the template fixes.

**B3. Gate.** `pre writer` refuses without a norms file for the declared target journal. A norms file over
12 months old warns.

**B4. Mechanical form check.** `scripts/journal_form_check.py` reads the rendered output and the norms and
prints PASS/WARN/FAIL per measure:
- total and appendix pages;
- abstract words;
- intro words;
- whether a result number appears in the intro before the hypotheses section;
- body and appendix exhibit counts;
- section order.

Its log goes to writer-critic the way the render log does (L-005). Outside the norms range is a deduction;
far outside it fails the stage. D4 sets "far".

**B5. Writer-critic gains a "Journal form" category.** It scores against the norms file and B4's log.
- The profile overrides the fixed global rules where the journal differs (INV-5's 150-word abstract, INV-6's
  JEL codes).
- Without a norms file the category is NOT SCORED, which fails the stage (A6).

**B6. Undefined internal vocabulary.** The project `CLAUDE.md` lists internal working terms (`internal-terms:`,
e.g. slice, cell, label, window). `prose_number_check` (or a sibling script) flags each one used in body prose
before a defining sentence. NAR had 38 such uses; POGM4 had eight terms the author flagged.

**B7. Length and exhibit budget.** The norms set a page and exhibit budget.
- A critic or referee request that would push the paper past it becomes an author decision, not an automatic
  new check.
- Rulings that send qualifiers to the appendix (POGM4 R9) count against the appendix budget.

### E. Critics read the whole paper, in order, like a human reader (author, 2026-12-18)

**The problem (author's words, 2026-12-18):** "the critics don't read the paper … what i expect to happen is that
the reader actually reads the paper, not just grep words and spot check things."
- Today every critic has `Read, Grep, Glob` and no rule or check that it read anything end to end. A critic
  can score a 91-page paper from grep hits and a few sampled passages, and nothing records that it did.
- `read-gate.py` already records, per agent (session + agent id), which manuscript lines each agent has read
  — but only to gate *edits*. Nothing reads that record when a critic's *score* is recorded.
- A6 above only catches a critic that admits it "searched, not read". E makes the read itself checkable.

**E1. A read receipt per critic run.** A PostToolUse hook (read-gate's record, extended) writes
`quality_reports/reads/<critic>_<agent-id>.json`: the manuscript hash and which lines were read, and for the
rendered PDF which pages were read, in what order. Critics read the rendered PDF (what a reader and a referee
see: tables, figures, page flow) page by page from page 1 to the last, and the `.qmd` source only where they
check a chunk or a number.
- per docs (Read tool): a PDF is read at most 20 pages per call, so a 91-page paper is five sequential reads.
- tested 2026-12-18 (headless run, subagent reading a PDF): the PostToolUse payload carries `agent_id` and
  `agent_type`; a PDF read carries `tool_input.pages` and `tool_response.file.count`.
- Built as: `scripts/read_receipts.py`, called from `hooks/read-gate.py` (already wired on Read in every
  paper); receipts in `quality_reports/reads/` (gitignored); checked in `record-score`. Reads since the
  component's previous score count, so every round is a fresh read; continuation runs of the same critic
  add up. A section-scoped score is gated only when its scope names a manuscript section.

**E2. `record-score` refuses without a complete receipt.** For a whole-manuscript score: every page of the
rendered output as it stood when scored (its hash matches), read by that critic run, after the creator's last
completion. Section-scoped scores need every page of that section. Missing pages → the score is refused, the
same way a missing report path is refused today. This is the mechanical backstop to A6.

**E3. Reading notes before scoring.** The critic writes a per-section reading record first — for each section,
in order: what it argues, the numbers it rests on, where it lost the thread or had to re-read — and only then
the findings and score. Findings cite page and paragraph. A report with no reading record, or one that skips a
section, scores NOT SCORED (A6). This is what makes the read a human-style read: it forces the critic to follow
the argument, not search for rule violations.

**E4. Grep is for checking, not reading.** Critic agent files say so: Grep/Glob locate a passage the critic has
already read to cross-check it (a number, a repeated term); they never replace the read. A critic that runs out
of context mid-read reports the page it stopped at and the score is NOT SCORED — the session re-dispatches it on
the remaining pages with its notes so far, never accepts a partial read.

**E5. Fixture cases.** A critic run that reads only pages 1–20 of a 60-page fixture is refused at
`record-score`; a report with no reading record is NOT SCORED; a receipt for an earlier render (hash mismatch)
is refused.

**Cost:** a full read of a 90-page PDF per critic per round is large (not measured; measure on POGM4 in E1).
Per the governing instruction, accuracy wins: the cost is reported, not cut.

**B1–B4 built (2026-12-19).** `target-journal:` in CLAUDE.md (check_install WARNs when absent).
`scripts/journal_norms.py` reads `quality_reports/references/<slug>_section_norms.md`, written by `/write norms`
from `skills/write/templates/journal-norms.md`: an Exemplars table (8 keys, `depth` must be `full`), a Measures
table with one column per exemplar (seven measures, a number or n/a per cell, six numbers per measure at least;
ranges are computed, never typed) and an `order:` line of section types. The author approves the list
(`Approve exemplars`, bound to the sorted keys) and picks a model paper among them (`Model paper: <key>`); both
are recorded by `pipeline.py norms approve-exemplars|approve-model` in `quality_reports/journal_norms_approval.json`
(design-guard refuses any other write). `pre writer` gains `journal-norms`; a list changed after approval fails it.
`scripts/journal_form_check.py` measures pages and appendix pages (PDF, poppler), abstract words (YAML, else a
`**Abstract**` paragraph), intro words and numbers, body/appendix exhibits and section order; PASS inside the
range, WARN outside (deduction), FAIL beyond 1.5× (D4). It runs in `critic-inputs` and as `post writer`'s
`journal-form` predicate. Rulings made while building, for the author to overrule:
- "Results before hypotheses" is measured as `intro_numbers` against the exemplars' range, plus a WARN flag when a
  hypotheses section follows an introduction that states numbers. Which inline numbers are *results* is not
  decidable mechanically; a `stopifnot` guard expression counts as nothing.
- Exemplar depth is self-declared (`full` / `partial: …`); unlike item E there is no read receipt for exemplar PDFs.
- With no PDF the page measures FAIL, unless the YAML declares no PDF output (then WARN, not measured).
- Section order is WARN only; back-matter headings (acknowledgements, data availability, references…) and the
  appendix are not classified.
Regression case: 91 pages with a 58-page appendix and 40 appendix exhibits FAILs against JRER-like norms, and
numbers in an introduction ahead of a hypotheses section are flagged (`tests/test_journal_form.py`; shipped
fixture runs the approval and `pre writer`).

### C. Loop stop (from the memo; lower cost in the record)

**C1.** Record the open-finding count per round. If the count does not fall across two rounds, or a closed
finding comes back (same location and category), stop and put it to the author. Do not spend another round.

## 4. Order, tests, and what done means

1. A1–A3 with fixture cases:
   - an "untreated" comparison whose own rules timeline contradicts it (MLS PIN-shaped);
   - a placebo date that is an event date (NAR 08-01);
   - an ASSUMED premise reaching sign.
   Each must be refused.
2. B1–B3 and B4, with a fixture case: a draft at 91 pages with a 58-page appendix against JRER-like norms must
   FAIL; results before hypotheses in the intro must be flagged.
3. A4 (after D1), A5, A6 together with E (critics read the whole paper), B5.
4. B6, B7, C1.

Each item is its own branch and local commit, and passes `check_fork` and the full test suite. Live evals run
with no timeout (repo rule).

**Done:**
- Every incident in the forensics record that an item claims to catch is a fixture case, and it fails.
- Papers re-link with `check_install --all` PASS.
- Each paper's new gate failures are listed for the author, not fixed silently.

## 5. Decisions for the author

- **D1.** Premise checking: (a) a new `premise-critic` agent with web and ZotPilot tools, run before
  `design sign`, or (b) give strategist-critic those tools and make premises a scored category. (a) keeps the
  counter-evidence search separate from scoring the memo, as the memo recommends. It adds one agent to the
  registry.
- **D2.** Retroactive scope.
  - NAR's design is unlocked now, so the premise gate would apply at its next `design sign`. That means
    registering MLS PIN and every Washington market's status first.
  - POGM4 is in a structural rewrite: build the premise gate in now, or exempt it as design-exempt?
- **D3.** Exemplar count. 8 (as POGM4) or another number? Should the author always name one model paper?
- **D4.** Form check strictness: outside the range deducts and "far" (e.g. beyond 1.5× the maximum) fails the
  stage? Or does any measure outside the range fail?
- **D5.** Order. Premise gate first (largest recorded cost), or journal form first (POGM4's rewrite is under
  way now and could use B2/B4 immediately)?

## 5a. Author decisions (2026-12-18, answered in dialogs)

- **D1:** a new `premise-critic` agent with web and ZotPilot tools, run before `design sign`; strategist-critic
  keeps scoring the memo.
- **D2:** the gates apply to all six papers — NAR_settlement and POGM4 now, the other four at their next
  design sign or writer stage. No exemptions.
- **D3:** 8 exemplar papers. Chosen same journal, topic first: same-topic papers from the paper's citation list
  and the Zotero library, then recent papers from the journal; the author approves the list.
- **D3b:** a model paper is required — same topic, same journal, likely from the paper's own citation list.
  Claude proposes 1–3 with reasons, the author picks one in a dialog; `pre writer` refuses until one is
  approved. (Author's words: "a paper that deals with the same topic and is in the same journal, likely coming
  from the paper's own citation list".)
- **D4:** outside the exemplars' range is a critic deduction; beyond 1.5× the exemplars' maximum (or below
  their minimum ÷ 1.5) fails the writer stage.
- **D5:** build A (premise registry, challenge, gate) first.

## 6. What this plan does not claim

- The NAR count of "seven structures" and the POGM4 cost estimates are subagent inference from the records,
  not measured.
- POGM4's `SESSION_REPORT.md` before line 2149 and its `ai_use_log.md` were not read in full. NAR's ledger
  body, critic reports and `model_corrections.md` were not read in full. There may be more incidents.
- No gate can make Claude check what it does not know it assumed. A1 only works if the strategist registers
  premises. A4's challenger is the backstop for premises nobody wrote down.
