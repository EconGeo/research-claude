# Premise registry

Written only by `pipeline.py premise add|challenge|verify` (plan 2026-12-18, A1–A3). One row per factual
premise the design rests on. `kind`: treatment · date · coverage · rule · other. `status`: UNVERIFIED ·
VERIFIED · CONTRADICTED. `evidence`: `src:<sources.csv id>` (found verbatim by source_check) or
`chunk:<label> = <printed value>`; a plan, memo or earlier prose is never evidence. `challenge`: the
searches run against the premise (place: query → found) and the verdict. The design names the premises
it rests on in `design.premises`; `design sign`, `pre coder` and commit-check refuse while any is not VERIFIED.

| id | added | kind | claim | status | evidence | challenge | checked |
|---|---|---|---|---|---|---|---|
| P-001 | 2026-12-18 | treatment | The twenty comparison units are never treated in 2011–2020 | VERIFIED | chunk:build-panel = 20 units with treated = 0 in every year | data: count of never-treated units in the panel → 20 units with treated = 0 in every year ¦ other: fixture README on the assignment → assignment is synthetic, no other treatment ¦ verdict: upheld | 2026-12-18 |
| P-002 | 2026-12-18 | date | Adoption takes effect 2016-01-01 for the treated units | VERIFIED | chunk:build-panel = first treated year 2016 |  | 2026-12-18 |
