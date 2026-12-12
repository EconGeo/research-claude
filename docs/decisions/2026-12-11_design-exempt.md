# A pre-pipeline paper may be exempt from the design block

**Date:** 2026-12-11 · **Status:** Decided (author ruling)

**Amends** `2026-12-11_not-retrofitted-fails.md` the same day.

**The case.** POGM4 was written before the pipeline existed. Its author exempted it from core rule 13
on 2026-11-10: the design is the rulings in its `CLAUDE.md`. The NOT-RETROFITTED ruling made every
commit of its manuscript fail, with no way to record that exemption. The author kept the exemption
and asked that every other check still run.

**What changes.** A project `CLAUDE.md` line `design-exempt: <the author's reason>` (non-empty)
makes a manuscript with no `design:` block and no lock report state EXEMPT:

- `pipeline.py design status` exits 0 and prints the reason.
- The `design-lock` predicate (`pre coder`, `pre writer`) passes.
- `commit-check` raises no design problem. The prose check, the cold-render receipt, structure,
  staging, staleness, the spec-finding ledger and the model sweep apply in full.
- `check_install`: `claude-md-size` and `claude-md-design-facts` WARN, since `CLAUDE.md` is that
  paper's design record.

**Left alone.** A paper that has a `design:` block or a lock is never exempt; the line is ignored.
Papers without the line behave exactly as under the NOT-RETROFITTED ruling.
