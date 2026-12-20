# Five safeguards against model-specification defects

**Date:** 2026-12-11 · **Status:** Decided (author ruling; branch `gate/catch-spec-defects`)

**The failure.** In one paper a model (M9) measured its post-year mean against a single month while
every other model used the main model's comparison periods. The defect sat in the strategy memo.
The strategist-critic passed that memo three times; the coder-critic passed the faithful code
because it only checks code against the memo; when the strategist-critic finally flagged it, the
session put it to the author as a wording question, bundled with three other items, and a model
defect was closed by a disclosure. Later decisions changed models without amending the memo, and
open findings sat in the ledger where nobody showed them to the author. It surfaced two months
later, at submission.

**What changes.**

1. **Model-specification findings go to the author as plain fix-or-keep questions** (core rule 17).
   Ledger rows carry a `kind`: `spec` (what a model estimates: baseline or reference period,
   comparison group, sample, outcome, estimator, inference, seasonality treatment, windows or dates)
   or `text`. `ledger add --kind` is required; `ledger classify ID spec|text` types a legacy row
   (once; a kind is never changed afterwards, so a spec finding cannot be reclassified as text).
   Legacy rows are shown as unclassified and cannot be closed until classified. A spec row closes
   only as fixed (`ledger close ID --sha` of a commit that changes manuscript R-chunk code, or
   `--chunk LABEL` of a chunk that changed since the finding's `base` commit) or kept (`ledger
   keep ID`). `declined`, `--pending` and a wording-only commit are refused for it. "Kept" needs the
   author's own words: the line `approve keep: F-NNN: <words>` in the author's chat message issues a
   one-time token through the same hook that issues the design token (`design-token.py`); a session
   cannot submit it (`design-guard` refuses a nested `claude` carrying it); `ledger keep` spends the
   token and records the words verbatim in the row and in `rulings_log.md`. What is not enforced:
   that the words are the author's *considered* answer, and that the question was asked in the
   template; the rule text and the critics' SPEC/TEXT labels carry those.
2. **The design block lists every model's comparison spec, checked by script.** `headline:` names the
   headline model; `models:` gives each model's outcome, comparison, baseline and post windows,
   seasonality method and chunk labels, and `reference: headline` or `deviation: {decision,
   reason}`. Signing refuses a missing field, a chunk label the manuscript lacks, or a baseline or
   post window that differs from the headline's without a `deviation:`, naming the model and both
   windows. `templates/models-helpers.R.txt` gives `rc_window()` and `rc_assert_windows()`, called
   in each model chunk, so the code cannot drift from the block. **Power and size become
   information only**: they are printed by `design status` and at signing and no longer refuse.
   Kept: both entries must exist and name an existing file under `explorations/`. Removed: the
   MDE-above-target and 0.07–0.13 size refusals, the numeric-value requirements, and the refusal to
   re-sign an amendment that touches inference, sample, treatment or an outcome without re-run
   checks (now a printed note).
3. **The model sweep is a standing gate** (core rule 19). `/review --model-sweep` dispatches the
   read-only `model-auditor` agent per group of models with the C1–C8 checklist, saves the reports
   under `quality_reports/audits/model_sweep_<date>_<group>.md`, adds each defect to the ledger
   with its kind, and `pipeline.py sweep record` stamps the sha256 of the model-chunk code.
   `pre writer` (a `model-sweep` predicate) and `score --gate submission` (which `/submit final`
   runs) fail unless that stamp equals the current model-chunk code and no spec finding is open.
4. **A decision that changes a model updates the strategy memo in the same commit** (core rule 18).
   `commit-check` fails a commit that changes model-chunk code unless a memo under
   `quality_reports/strategy/` or an amendment under `quality_reports/memo_amendments/` is staged.
   Model chunks are the labels with a prefix in the `CLAUDE.md` key `model-chunk-prefixes:`;
   default `estimate-, robustness-, est-, perm-, boot-, size-, spec-` (the shipped chunk-structure
   names plus the prefixes one paper uses). The cold-render receipt uses the same set, so it now also
   binds those chunks; a receipt written before this change is valid again after one `render --cold`.
5. **Open spec findings are shown at session start and block commits after 7 days.** The
   `open-spec-findings.py` SessionStart hook prints each open spec finding (id, age in days, model,
   one line) and lists unclassified rows. `commit-check` fails when one is older than 7 days,
   naming them, except for the commit that itself changes model-chunk code (the fix cannot name its
   own commit; it passes with a warning, then `ledger close --sha`). Unclassified rows are listed
   and never block.

**Consequence.** Every paper must re-run `apply.sh` (or `wire_guard_hooks.py`) to wire the new
SessionStart hook, add `headline:` and `models:` to its design block, paste
`models-helpers.R.txt` once it does, and run `/review --model-sweep` before `pre writer` passes.
Ledger rows already written need `ledger classify`.
