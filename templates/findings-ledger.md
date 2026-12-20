# Finding ledger

Written only by `pipeline.py ledger` (spec §6). One row per critic or referee finding. Status:
`open` · `closed <sha>` · `closed pending` (fixed while review was stale; settled to the commit
that ends the stale window) · `declined: <reason>` · `proposal: pending|accepted|rejected`.
A finding labelled `[missed-earlier]` was raised in a later round on text an earlier round passed.
`guard` names the `stopifnot()` guard that now checks a closed finding, when one does.
`kind` is `spec` (what a model estimates: baseline or reference period, comparison group, sample,
outcome, estimator, inference, seasonality treatment, windows or dates) or `text` (everything
else); a row with no kind is legacy and shown as unclassified (`ledger classify ID spec|text`).
A `spec` row closes only as `closed <sha>` or `fixed chunk <label>` (the model was changed) or
`kept: <the author's own words>` (`Keep F-NNN` in a question dialog, or `approve keep: F-NNN: <words>` in chat); never by a wording
change or `declined`. `model` names the model id the finding is about, when it has one; `base` is
the commit the finding was raised against (a spec row closed by `--chunk` must change that chunk since).

| id | created | creator | report | location | finding | status | guard | kind | model | base |
|---|---|---|---|---|---|---|---|---|---|---|
