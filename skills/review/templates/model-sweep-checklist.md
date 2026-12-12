# Model sweep checklist (C1–C8)

One auditor per group of models, read-only. For every model in the group, answer each check
PASS / FAIL / UNCLEAR with a file and line (`manuscript:line`) for every claim. A search hit is a
location, not evidence: read the chunk and the memo section to the end before judging.

**Spec or text.** Label every defect SPEC (what the model estimates: baseline or reference
period, comparison group, sample, outcome, estimator, inference, seasonality treatment, windows or
dates) or TEXT (everything else). A spec defect is never closed by a wording change.

| # | Check | What to read |
|---|---|---|
| C1 | **Windows and baseline match the headline model.** The baseline, reference and post windows, the comparison group, the sample and the seasonality treatment equal the headline model's, or the design block's `models:` map declares a `deviation:` that names an author decision. Name the model's window and the headline's side by side. | the model chunk; the design block; the headline chunk |
| C2 | **Memo and chunk agree.** The newest strategy memo describes what the chunk does: same outcome, windows, estimator, inference, draws and seed. Name every point where the code is faithful to the memo but the memo itself is the defect. | the memo section; the chunk; `quality_reports/strategy/` |
| C3 | **The rule was written before the estimate.** The decision rule, the placebo or size rule and the sample restriction are in the memo or the design block, dated before the chunk that applies them. | memo and design history (`git log`) |
| C4 | **Port and golden check.** A model ported from an earlier manuscript matches the golden reference within the project's tolerances, or the difference is a recorded finding. | the project's golden-reference rule and comparison output |
| C5 | **Critic coverage.** A strategist-critic and a coder-critic report names this model's windows and chunk, and every finding on it is closed in the ledger (and a spec finding is closed by a fix or the author's words). Say which critic never read the model's window chunks. | `quality_reports/reviews/`, `findings_ledger.md` |
| C6 | **Prose is bound and consistent.** Every sentence, table note and caption about the model carries bound result words, and the abstract, introduction, discussion, conclusion, appendix summaries and the response letter say what the model does, not what an earlier version did. | the manuscript prose; the response letter; summaries |
| C7 | **Chunk hygiene.** Window and sample constants are named once and asserted (`rc_assert_windows()`), no typed counts in asserts, seed set once, no leftover chunk from a dropped model. | the chunk and the setup chunk |
| C8 | **Records.** The plan row, the decision log, the model corrections file and the strategy memo all record each decision that changed the model, in the same commit as the change. | plan, decisions, memo, `git log` |

## Report format (returned as text; the session saves it)

```
# Model sweep <date> — <group>

## <model id> — <one line: what it estimates>
C1 PASS|FAIL|UNCLEAR — <window vs headline window, file:line>
C2 …  (C1–C8, one line each)

## Defects
1. <SPEC|TEXT> <model> — <what is wrong, file:line>; consequence: <what changes in the result or text>
```

The session saves each report to `quality_reports/audits/model_sweep_<date>_<group>.md`, writes
the summary beside them, and adds every defect to the ledger with `ledger add --kind spec|text
--model <id>`.

## Procedure (run by the session)

1. List the models from the design block's `models:` map; split into groups of two to five by shared comparison.
2. Dispatch one `model-auditor` per group (`Agent`, `subagent_type=model-auditor`, foreground); each prompt names the
   group, the manuscript, the newest strategy memo, the design block and the ledger path.
3. Save each report the moment it returns; write `quality_reports/audits/model_sweep_<date>_SUMMARY.md` (defects ranked,
   SPEC or TEXT, decisions the author must make).
4. Add every defect: `pipeline.py ledger add --creator <coder|strategist|writer> --report <group report> --location <chunk or line> --kind spec|text --model <id> --finding "<defect and consequence>"`.
5. `pipeline.py sweep record --summary <summary path>` stamps the model chunks as they stand; any later model-chunk
   change makes it stale. `pipeline.py sweep status` says whether the gate passes.
6. Put each open SPEC defect to the author as one standalone fix-or-keep question (core rule 17).
