# Lifecycle: Handoff Validation

Validation between agents is **executable**, not prose. `python3 .claude/scripts/pipeline.py`
reads `.claude/rules/registry.yaml` and evaluates it; the `/pipeline` skill calls the script and
never evaluates a predicate itself. This file says what the script does so a reader of a linked
project can understand a refusal.

## PRE-dispatch — `pipeline.py pre <agent>`

Evaluates every `REQUIRES` predicate of the agent — all of them, not just up to the first
failure — printing each one's verdict, and for each failure the missing artifact **and the skill
that produces it** (the predicate's `producer`). It exits 1 if any predicate failed, so one run
reports the full list of what is missing. The driver does not dispatch. Standalone skills skip
this step (spec §4, two modes) but nothing else.

## POST-completion — `pipeline.py post <agent>`

Evaluates every `PRODUCES` predicate, then `critic-ran` for any agent whose `CRITIC` is not
`none`. On failure it exits 1 and the driver does not advance or mark the agent complete.
**A creator cannot be marked complete without its critic's completion in the dispatch log and
its critic's score in the state file.** That is the structural fix for the defect that opened
this work.

**Both halves are one predicate.** `critic-ran` checks the dispatch log *and* the state file, and
it passes only when all three of these hold: the creator has a completion in the log; the paired
critic has a completion strictly after it; and the creator's `COMPONENT` carries a score in
`quality_reports/pipeline_state.json` whose `at` is strictly after that same creator completion.
A score recorded *before* the creator ran reviewed earlier work, so it does not close the round.

The score half deliberately checks only that a fresh score exists, never how high it is. The
quality bar is enforced elsewhere — by the `score` predicates in the *next* agent's `REQUIRES`
and by `score --gate`. A legitimate 0.0 therefore closes the round and then blocks everything
downstream, which is the intended division of labour.

The two halves live in one predicate on purpose. `pipeline.py post` **auto-appends** `critic-ran`
for every agent whose `CRITIC` is not `none`, so no agent can be missing it. The same contract
expressed as a per-agent entry in `PRODUCES` would be hand-maintained and could be omitted for
one agent — which is the shape of the defect that opened this work. The score half is skipped
for any agent whose `COMPONENT` is `none` (there is nothing to score); that skip is keyed on the
component, never on an agent's name, so a new creator without a component inherits it correctly.

**A limitation this does not close.** Two creators may share a `COMPONENT` — as the analysis and
data-engineering creators both do under `code`. A single critic score timestamped after both of
them satisfies `critic-ran` for both, even though it reviewed only one creator's work. A score
entry records who scored, when, and against which report, but never *which creator's output* was
scored, so no timestamp comparison can recover the difference. Closing it properly needs either a
`for:` field naming the creator on the score entry, or a component of its own for the second
creator. Until then: when two creators share a component, treat a passing `post` on the second as
evidence that a critic ran recently, not as evidence that this creator's work was reviewed.

One further consequence is intended, not a limitation. A section-scoped score is recorded under
`sections`, never as the manuscript component, so `post` for the manuscript's creator fails after
a section-only draft — `post` asserts the whole stage is complete and a section draft is
mid-stage. The refusal says so explicitly rather than reporting it as a missing critic.

## Where to start — `pipeline.py next`

`pre` and `post` judge one agent. `next` judges the project: one line per component, in the
registry's component order, ending in `next: <component>`. A stage is **CLOSED** when its
component score postdates every completion its creators have in the dispatch log — **or when it
has a score and its creators have no completion at all.** That second case is deliberate. It is
what adopting an in-progress paper produces (`.claude/skills/pipeline/references/adopt.md`), and
what a coauthor's clone produces, since the dispatch log is gitignored and the state file is
not. `record-score` only accepts the registry's own critic for a component, so a score with no
logged creator still says that the declared critic reviewed the work against a named report.
It says nothing about the round, which is why `post` — the in-run gate — is unchanged: a
creator completion after the score reopens the stage (**OPEN**), and `next` suggests an open
round ahead of anything else.

The frontier is the furthest CLOSED or OPEN stage. An unscored stage behind it is **SKIPPED**:
reported, excluded from `overall` by renormalisation, never suggested and never back-filled. A
conditional component is **OPTIONAL** and never suggested. Past the frontier, `pre` is evaluated
in order until one passes (**READY**); the rest are **PENDING**, because `pre` can render the
manuscript and a stage after the one about to be suggested has no claim on that cost. Exit 0
when a stage is suggested or every stage is closed; exit 1 when nothing is ready (**BLOCKED**,
each with what is missing and the skill that produces it).

## Critic inputs — `pipeline.py critic-inputs`

Renders the declared manuscript, runs `prose_number_check.py` and `check_render.py`, and writes
`quality_reports/critic_inputs/writer-critic_<stamp>.log` for the writer-critic dispatch (always
renders; exit 0 once the log is written).

## Predicate types

| Type | Passes when |
|---|---|
| `path` | the glob (relative to the project root) matches at least `min` files (default 1) |
| `section` | a Markdown heading naming that section exists in the file (`file: manuscript` = the declared manuscript). A `#` line inside fenced code (a chunk, a pseudo-code block) is not a heading. A leading number (`1.`, `2.3`, `Section 1:`), trailing parenthetical qualifiers and case are ignored; the rest must equal the name, so `## 1. Estimand (ITT)` is the Estimand section and `## Key Assumptions and Threats` is neither. `select: newest` checks only the matching file whose name sorts last |
| `score` | the latest score for the component in `quality_reports/pipeline_state.json` is ≥ `min`; `component: overall` uses the weighted aggregate |
| `score-if-scored` | the component has **not** been scored yet, **or** its latest score is ≥ `min`. A missing state file fails (absent is not "unscored"). `component: overall` is rejected — the aggregate is derived, so "has been scored" is undefined for it |
| `fresh` | the rendered output is newer than the manuscript and every file under `data/raw/` |
| `render` | `quarto render <file>` exits 0 (the declared manuscript unless `file` is given); **the manuscript is rendered only when stale** |
| `critic-ran` | `quality_reports/agent_dispatch.jsonl` shows the paired critic completing after the creator's last completion, **and** `pipeline_state.json` carries a score for the creator's `COMPONENT` recorded after that same completion. An agent whose `COMPONENT` is `none` is held to the log half only. The three failures — critic never ran, critic ran but scored nothing, score predates the creator — are reported distinctly |
| `prose-check` | `python3 .claude/scripts/prose_number_check.py <manuscript>` exits 0 |
| `chunk` | at least `min` chunks in the declared manuscript have a `#| label:` matching `label_glob` |
| `no-source` | no `source()` call inside any chunk (INV-19b) |
| `design-lock` | the `design:` block is signed and unchanged, or the manuscript has no `design:` block and no lock exists |
| `model-sweep` | a sweep recorded with `pipeline.py sweep record` covers the model chunks as they stand (its stored sha256 of the model-chunk code equals the current one) and the ledger holds no open spec finding; a manuscript with no model chunk passes. On the registry only for `writer`; `score --gate submission` applies it too |
| `ledger-closed` | no row in `quality_reports/findings_ledger.md` for the creator is `open`, `proposal: pending` or `proposal: accepted`; appended automatically to `post` for every agent with a critic, like `critic-ran`. No ledger file passes |
| `premises` | every premise the `design:` block names in `design.premises` is VERIFIED in `quality_reports/premises.md` with evidence that still checks (a `src:` quote found verbatim by source_check, or `chunk:<label> = <value>`), every treatment/untreated/absent premise carries an upheld challenge, a treatment and a date premise are named, the block holds no `ASSUMED`, no placebo model sits on a verified event date, and a premise-critic review recorded with `pipeline.py premise review` covers the registry and the `design:` block as they stand (sha256 of each), with every premise CONFIRMED and none unregistered — the record is refused unless the critic's read receipt shows it read the whole registry and the front matter through the block. A design-exempt paper needs every registered premise VERIFIED and the same review. With `stage: strategy` and no block yet: a treatment and a date premise are registered and none is CONTRADICTED. On `pre coder` and `post strategist`; `design sign` applies the full gate |
| `citation-sources` | `.claude/scripts/citation_source_check.py` exits 0 on the manuscript: every sentence citing a work (`@key`) in a literature, related/prior work, hypothesis, theory, conceptual-framework or framework section (or the project's `paraphrase-sections:` list) sits in a `.src` span or carries `<!-- zp:<doc_id>:<chunk> -->` (plan 2026-12-18, A5). On `post writer` |
| `verify-claims` | `state.verify_claims` recorded `pass`, its report exists, it was recorded over the manuscript's current bytes (`ms_sha256`), and claim-verifier completed (dispatch log) after the writer's last completion and before the record. On `post writer`; `/submit final` keeps its own check |
| `any_of` | at least one of the listed predicates passes |

## State — `pipeline.py state <op>`

`init` creates `quality_reports/pipeline_state.json` (schema in `.claude/templates/pipeline-state.json`);
`validate` checks it; `record-score <component> <score> --critic <name> --report <path> [--scope section:<name>]`
records a critic score (latest per component counts; a section-scoped `writer-critic` score is
recorded under `sections`, never as the manuscript component). `--deductions <total>` records the
critic's unfloored deduction total beside the score and must agree with it (score =
max(0, 100 − total)); pass it for every rubric that deducts, because a score floored at 0 ranks
nothing — `score` and `next` print the total, and flag a 0 recorded without one; `strike <creator>` takes one agent
name and increments that creator's strike count, printing the escalation target at three;
`show` prints it. The state file is
committed — it is replication provenance. The dispatch log is gitignored — it is session mechanics.
Because `critic-ran` compares an `at` from the committed file against one from the local log,
every timestamp either writes is UTC with an explicit `+00:00` offset and fixed width, so string
order is chronological order across machines and across a daylight-saving change. **Anything else
that appends to the dispatch log must use that same format**, or its entries will compare wrong
against the state file.

## Score — `pipeline.py score [--gate commit|pr|submission]`

Weighted aggregate over scored components per `.claude/rules/quality.md`. Unscored components
are excluded and the remaining weights renormalised; `theory` counts only when scored
(`CONDITIONAL`). `--gate submission` exits 1 unless overall ≥ 95 and every scored component ≥ 80.

## Concurrency — `pipeline.py conflicts <agent> <agent> ...`

Exits 1 when two named agents' `WRITES` intersect. `coder`, `data-engineer`, `theorist` and
`writer` all write the manuscript, so they are never dispatched concurrently.

## Fail-fast

A refusal is a report, not a suggestion: the missing artifact, the producing skill, the exit code.
Never dispatch with missing inputs and hope; never advance past missing outputs.
