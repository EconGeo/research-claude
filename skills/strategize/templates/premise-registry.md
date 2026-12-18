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
