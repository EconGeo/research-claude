# Premise registry — what `/strategize` Step 3b registers (plan 2026-12-18)

Register every factual premise the strategy rests on in `quality_reports/premises.md`, only through
`pipeline.py premise` (the file is denied to direct edits):

- each unit's treatment status, treated **and** comparison;
- each event date and each window boundary;
- each data-coverage fact (start year, units with data);
- each institutional rule the identification uses;
- every `[ASSUMED]` item.

```bash
python3 .claude/scripts/pipeline.py premise add --kind treatment|date|coverage|rule|other --claim "..."
```

**Challenge.** A premise of kind `treatment`, or one saying something is untreated, unaffected,
unchanged, absent, a control/comparison/placebo or did not happen, needs a recorded search for
evidence *against* it: at least two searches in two different places (zotero, web, archive, data,
other), each with its query and what it found. Search the source's own history too — a rules page
whose quote is real can carry a timeline that contradicts it.

```bash
python3 .claude/scripts/pipeline.py premise challenge P-NNN \
  --search zotero "<query>" "<what was found>" --search archive "<query>" "<what was found>" \
  --verdict upheld|contradicted
```

A `contradicted` verdict makes the row CONTRADICTED for good, files a standalone question for the
author, and stops every model resting on it; the design changes and a corrected premise is registered.

**Verify.** Evidence is `src:<quality_reports/sources.csv id>` (its sentence found verbatim, once, in a
local source file with a page or label) or `chunk:<label> = <the value it printed>`. A sentence from a
memo, plan, handoff or earlier prose is never evidence: trace it to its source.

```bash
python3 .claude/scripts/pipeline.py premise verify P-NNN --evidence "src:<id>"
```

The `design:` block lists the premises it rests on in `premises: [P-001, ...]` (at least one
`treatment` and one `date`). `design sign` and `pre coder` refuse while any is not VERIFIED, while the
block holds `ASSUMED`, or while a placebo model sits on a verified event date. `pipeline.py premise gate`
lists what is missing.

**Independent review (A4).** Before `design sign` — after the `design:` block is final, `design.checks`
included — dispatch **premise-critic** in the foreground (`Agent`, `subagent_type=premise-critic`), naming the
manuscript, `quality_reports/premises.md`, the newest strategy memo and `quality_reports/sources.csv`. It runs
its own searches against every premise and lists premises nobody registered. Save its returned report at once
to `quality_reports/reviews/premise-critic_<YYYY-MM-DD>.md`, then:

```bash
python3 .claude/scripts/pipeline.py premise review --report quality_reports/reviews/premise-critic_<YYYY-MM-DD>.md
```

The record is refused unless the critic read the whole registry and the front matter through the
`design:` block (its read receipt), and gave every premise a verdict with two searches in two places.
It binds the registry and the block as they stand: any later change to either needs a fresh review.
Then act on each verdict that is not CONFIRMED: CONTRADICTED → `premise challenge … --verdict contradicted`
quoting the critic's source, and the design change goes to the author; UNSUPPORTED → verify with new
evidence or drop it from the design; UNREGISTERED → `premise add`, verify, name it in `design.premises`.
Every one of these is SPEC — never closed by rewording — and each change means a fresh review.
