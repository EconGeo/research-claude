# Agents: Pairs, Separation of Powers, Escalation, Dispatch Ownership

## 1. Adversarial pairing

**Every creator has a paired critic, declared in `.claude/rules/registry.yaml` and nowhere else.**
The dispatching skill dispatches the critic after the creator, every time, in every mode
(orchestrated or standalone). `python3 .claude/scripts/pipeline.py post <creator>` refuses to
mark a creator complete until the dispatch log shows its critic completing afterwards and the
state file carries the critic's score.

**Enforcement.** These are not three equal gates. Only the first refuses anything.
- **`pipeline.py post` — the gate.** Its `critic-ran` predicate refuses to close a creator's
  stage without a critic completion that postdates the creator AND a component score recorded
  after it, by the critic the registry declares. Nothing else here can stop a session.
- **`.claude/hooks/critic-pairing.py` (Stop) — advisory.** It reads
  `quality_reports/agent_dispatch.jsonl` and surfaces a creator that ran without its critic.
  It blocks **once per creator per session**, then goes advisory, so a session can pass it by
  stopping twice. That is deliberate — a Stop hook that blocks unconditionally can trap a
  session with no way out — but it means the hook makes a session *notice*, it does not make a
  session *comply*.
- **`check_fork.sh registry-complete` — a template check, not a runtime one.** It only asserts
  that no creator with a non-zero weight lacks a declared critic in the registry.

Note that nothing forces `pipeline.py post` to be *called*. A session that never runs it is
never gated; `/pipeline` is what runs it on every stage.

**Peer review** is the one asymmetric structure: the editor dispatches two blind referees and
synthesises a decision. Referees are already reviewers and have no critic (registry `role: referee`).

## 2. Separation of powers

**Creators write the artifact. Critics write the review.** A creator never scores its own work;
a critic never edits the artifact it reviews. A critic scores against a rubric, lists issues with
deductions, and recommends fixes as recommendations — a critic that writes code, rewrites a
section, or produces an alternative implementation has failed its role. The score always comes
from the paired critic, recorded by the dispatching skill with `pipeline.py state record-score`.

**A critic also never saves its own report.** No critic, referee or infrastructure-role reviewer
(`editor`, `domain-referee`, `methods-referee`, `verifier`) declares `Write`, and none should —
`Write` is all-or-nothing in an agent's frontmatter, and a reviewer that could write *anything*
could edit the manuscript it scores. `verifier` carries `Bash` for its render and cold-cache
checks, not for authoring; `writer-critic` carried `Bash` too, but nothing in its file used it for
anything but self-saving the report, so that tool is now removed. The model is
`ai-audit/agents/civilize-auditor.md`'s `## Output` section: *"Structured report — return as your
final response. Do NOT write any files yourself — the skill orchestrates report-saving."*

**Mechanical inputs come from the dispatching skill, not from a tool grant.** Where a critic's
rubric scores something only a command can establish — writer-critic's Render category — the
skill runs `python3 .claude/scripts/pipeline.py critic-inputs` immediately before the dispatch
and names the log path in the prompt; with no log the critic reports the category NOT SCORED
rather than guessing. Giving the critic `Bash` to run the build itself is ruled out: a reviewer
with a shell can write any file through it, which is what withholding `Write` exists to prevent.

**Every returned report is saved the instant it comes back — never batched until a workflow, a
parallel dispatch, or a multi-phase flow finishes.** An agent without `Write` has no other way
onto disk; its report exists only in the conversation until the dispatching skill writes it. A
session that ends between dispatch and save — closed laptop, crash, context limit — loses that
work permanently if it was not written immediately (observed: `/review`'s comprehensive mode once
lost a completed strategist-critic report because the skill waited to save all three critics'
reports together). This does not protect a report still being composed *inside* one long critic
turn — no dispatched agent can stream partial output to the session that called it, so a critic
reviewing an entire manuscript in one turn is exposed for the length of that turn. Splitting a
long review into several smaller dispatches would close that gap too, at the cost of the critic's
cross-category holistic judgment across the whole manuscript; considered and deliberately not done
— clo-author has the identical exposure (checked directly: its `writer-critic` also has no `Write`
and also reviews the whole manuscript in one turn; its only mitigation is a manual `/checkpoint`
before session end, which is weaker than saving on every return).

**Enforcement.** The dispatching skill flags: a critic dispatch that leaves a file under a
creator's `WRITES` prefix; a creator that reports a score.

## 3. Three-strikes escalation

Round 1: critic reviews → creator fixes. Round 2. Round 3. Still below threshold → escalate to
the `ESCALATION_TARGET` declared for the creator in the registry. `pipeline.py state strike
<creator>` counts rounds and prints the target at three.

- **The stage skill owns `state strike` for its own creator** — the same convention as
  `record-score`. `/pipeline` reads the count (`state show`) and escalates on it; it never adds
  to it. `pipeline.py state strike` is an unconditional increment with no round key, so a second
  call in the same failing round is a second strike, and a stage with no call site at all never
  escalates. Exceptions, stated in their reference files: `/review --all` re-scores existing
  work and sends it back to its creator's stage; `/submit` has no creator.
- Max 3 rounds per pair per invocation; 5 rounds overall (summed across creators); never loop
  indefinitely. `pipeline.py state strike` refuses, and records nothing, past either limit.
- **Each round's critic report is its own file.** Round 1 saves to
  `quality_reports/reviews/explorer-critic_<date>.md` (each critic under its own name); rounds 2 and 3 the same day save to
  `explorer-critic_<date>_r2.md` and `_r3.md`, and `record-score --report` names that file. A report is
  never overwritten: `.claude/hooks/protect-files.sh` lets a session create a report and blocks
  every rewrite of one, so a second round saved to the first round's name stalls the loop.
- **Each round is a fresh foreground `Agent` dispatch** (§4), never `SendMessage` to the
  earlier agent — the round's result is what the critic re-scores.
- Round 1 is a cold read. From round 2, the dispatching skill runs `pipeline.py critic-context
  <critic>` and names the file in the prompt: the critic verifies each ledger row's closure,
  flags regressions, reviews changed text and every summary sentence, and labels any other new
  finding `[missed-earlier]`. Before any dispatch the skill runs `pipeline.py dispatch-ok
  <critic>`; `PASSED-UNCHANGED` means no dispatch unless the author asked.
- Escalation is logged in the research journal with the strike count.
- Escalating to the user requires a specific question: "strategist-critic requires X, which
  contradicts Y — which takes priority?", never "they disagree".
- After escalation the creator starts from the target's decision, not from its last attempt.

## 4. Dispatch ownership

The dependency graph lives in the registry (`REQUIRES` / `PRODUCES`), the loop lives in
`/pipeline`, and every stage skill owns its pair. Phases activate by `REQUIRES`, never by
sequence; re-entry is permitted everywhere except Submission. The coder↔writer cycle is normal
research, and the registry supports it: a referee comment routes back through the code stage and
then the writing stage, each with its paired critic per the registry, without restarting the
pipeline.

| Skill | Dispatches | Then |
|---|---|---|
| `/lit-position` | (skill is the creator) | lit-critic |
| `/discover data` | explorer | explorer-critic |
| `/strategize` | strategist | strategist-critic |
| `/strategize theory` | theorist | theorist-critic |
| `/analyze` | data-engineer, coder | coder-critic (after each) |
| `/write` | writer | writer-critic (every mode that touches prose; `style-guide` exempt) |
| `/review` | critics only, by route | — |
| `/review --peer` | editor → domain-referee ∥ methods-referee → editor | — |
| `/revise` | writer or coder per comment | its critic |
| `/submit package` | coder | coder-critic |
| `/submit audit`, `/submit final` | verifier | — |
| `/talk` | storyteller | storyteller-critic |
| `/pipeline` | the skills above, in `REQUIRES` order, with `pipeline.py pre`/`post` around each | — |

The table above is **dispatch ownership** — which skill dispatches what, keyed by skill.
It is deliberately not a pairing table: a creator's bound critic, its escalation target and its
component weight are declared once, in `.claude/rules/registry.yaml`, and rendered to
`.claude/rules/permissions.md`. Where the two could ever disagree, the registry is right and this
table is stale. Read `permissions.md` before relying on a pairing.

**Every creator and critic dispatch runs in the foreground and the session waits for it** —
`Agent` with `run_in_background: false`, whatever the harness default is. Independent
dispatches run in parallel as several foreground `Agent` calls in one message, not as
background runs. A stage skill's next step always needs the agent's result (the critic needs
the artifact, `record-score` needs the report); a session that ends its turn while an agent
is still running leaves the stage unfinished, and headless `claude -p` exits right there
(observed twice on 2026-09-25 in `/strategize` live evals: a background strategist in round 1,
and a round 2 sent by `SendMessage` — both runs ended with no critic score and no decision
record).

**Chat output while dispatching.** Background dispatch has a second cost: every completion,
notification and `SendMessage` reply re-invokes the session and ends another turn, and each of
those turns tends to end with a paragraph of interim results. While any part of the requested
work is outstanding, a turn ends with at most one line naming what just started ("Starting
strategist-critic.") — no scores, findings or rationale. Critic scores, re-runs and fixes are
reported once, when the whole task is done. Saving each report on return (§2) is unaffected: it
goes to disk, not to chat.

A skill that offers the user a ranked choice before dispatching does so as an **Option gate**
under `.claude/rules/option-gates.md` — one mechanism, `--yes` takes rank 1, the pick lands
in the artifact the step already writes.

## 5. Mechanical failures are not quality rounds

A render error, a script traceback, or a chunk that will not run is not a strike (§3) —
it happens before a critic ever sees the work. `.claude/rules/systematic-debugging.md`
governs it: capture the exact error, one hypothesis at a time, stop and report after two
falsified hypotheses rather than guessing a third time.

## 6. A model change reopens the whole-manuscript review

Any change to a model, sample, label, inference rule or headline result reopens the
full-manuscript review: writer-critic and strategist-critic on the **whole** manuscript, never
a section-scoped pass, and the live plan's finding ledger. Every summary sentence (abstract,
Introduction, Conclusions, implications) is re-checked against the body result it summarises.
An earlier audit or review scored on the previous version does not carry over.

Why: inline guards check that a stated claim has the right sign and significance; nothing
checks for a qualifier that was left out. Observed: after a redesign, a set of section-scoped
passes each scored the section they touched, while the abstract and conclusions kept dropping
qualifiers a full review had already flagged — and a model audit of the pre-redesign version
was taken as covering the new one.

**The finding ledger** is `quality_reports/findings_ledger.md`, written only through
`pipeline.py ledger`; `post <creator>` refuses while a row for that creator is open or a
proposal is undecided. The whole-manuscript re-review is enforced by the fingerprint:
`record-score` stores the results fingerprint, and a strategy, manuscript or referee score
earned under another one is STALE (`pipeline.py score`, `next`, `post`, `stale`, the pre-commit
check, and `pre` for the manuscript component only — a stale strategy or referee score is noted
there, never blocking). A fix made while review is stale is closed with `ledger close ID --pending`
and settles to the commit that ends the stale window. A decline or a proposal decision is a
ruling and is logged (core rule 16).

**Spec or text (core rule 17).** Every critic finding carries a label, SPEC or TEXT, and the
session passes it to `ledger add --kind spec|text`. strategist-critic, coder-critic, writer-critic
and the referees label each finding; when unsure it is SPEC. For each open spec finding the
session asks the author one standalone question in this form, and only this form: "Model X does Y;
the main model does Z; consequence: …; fix or keep?" Ask it as a question dialog (AskUserQuestion),
one single-select question per finding, options `Fix F-NNN` and `Keep F-NNN`, answers never filled
in by the session. Bundling it with other items, or asking whether the text may say something, is
the failure this rule exists for. A spec finding is closed by a fix or by the author's keep — the
dialog's `Keep F-NNN`, or the typed line `approve keep: F-NNN: <words>` — never by a disclosure.

## 7. Critics read the whole paper (plan 2026-12-18, item E)

A critic or referee scores only what it read, start to finish, in order — not what it searched.
`record-score` enforces it for manuscript (writer-critic), code (coder-critic), strategy
(strategist-critic, the newest memo) and referees (domain- and methods-referee): read-gate records
every page or line a reader reads, and the score is refused unless the reader read every page of
the rendered PDF (the manuscript source when the paper is not rendered to PDF; the source for
coder-critic) **of the current bytes, since that component's previous score, in order**, and its
report opens with a `## Reading record` — one entry per section, in order, saying what it argues.
A report that marks a category NOT SCORED or says it searched instead of reading is refused too.

The dispatching session:
- renders first (`pipeline.py critic-inputs`) and names the PDF in the dispatch;
- dispatches the reader in the foreground and gives it nothing that replaces reading (no summary
  of the paper, no list of places to look);
- when `record-score` refuses for unread pages, re-dispatches the same critic on the unread pages
  with its reading record so far, then records the score once the read is complete — never a
  partial read, never a score typed in without one;
- reports the cost: a full read of a long paper per critic per round is large, and accuracy wins.
