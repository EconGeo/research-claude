# Peer review rounds and stress test

### R&R Second Round (`--peer --r2 [journal]`)

Continues the review cycle after the author has revised the paper.

1. **Load prior review state** — read the previous referee reports and editorial decision from
   `quality_reports/peer_review_<manuscript-stem>/`
2. **Dispatch with `--r2`** (or `--r3`). The editor and both referee agents own the rest: skip the
   desk review, reuse the round-1 dispositions and peeves, classify each prior concern as
   Resolved / Partially resolved / Not addressed, and narrow the decision options by round.
   Max 3 rounds — the editor's patience runs out, just like real life.
3. **Append the round prompt** from `.claude/skills/review/templates/peer-review-prompts.md`
4. **Save reports** with an `_r2` or `_r3` suffix to `quality_reports/peer_review_<manuscript-stem>/`
   (e.g. `editorial_decision_r2.md`)

### Hostile Stress Test (`--stress [journal]`)

Phases 1–2 as in `--peer`, dispatched with `--stress`: the editor forces both referees to SKEPTIC
and doubles the critical peeves; append the hostile block from
`.claude/skills/review/templates/peer-review-prompts.md` to each referee prompt. Phase 3 returns a
concern-list gauntlet, **not** an `editorial_decision.md`, so this mode **records no score**
(deliberate, as `--replicate`). Session saves to
`quality_reports/peer_review_<manuscript-stem>/stress_gauntlet.md`. Pre-submission only.

