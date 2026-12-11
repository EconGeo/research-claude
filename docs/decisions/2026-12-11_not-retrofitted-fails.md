# A manuscript with no `design:` block fails the gates

**Date:** 2026-12-11 · **Status:** Decided (author ruling)

**Supersedes** the 2026-09-28 author ruling ("papers fix gate findings on their own schedule")
**for the design block only.** That ruling still governs other gate findings.

**The defect.** `pipeline.py` treated the state NOT-RETROFITTED (no `design:` block, no lock) as
passing or warning-only. One paper went two months through every gate with no design block.

**What changes.** NOT-RETROFITTED now fails everywhere it was tolerated, and each message names the
fix (add a `design:` block to the manuscript front matter and have the author sign it in chat,
`approve design sign`, core rule 13):

- `pipeline.py design status` exits 1.
- The `design-lock` predicate (`pre coder`, `pre writer`) fails.
- `pipeline.py commit-check` fails on the missing block, and the prose check and the cold-render
  receipt apply in full (no WARN downgrade).
- `check_install`: `claude-md-size` and `claude-md-design-facts` FAIL for any paper whose
  manuscript exists. A paper with no manuscript yet still WARNs.

**Left alone.** `prose_number_check.py` keeps keying its strict mode (ceiling 0, widened lexicon,
jargon list) on block presence: a missing block is now a failure at commit-check and the design
predicate, so a second failure there would only duplicate the message.

**Consequence.** Every paper without a `design:` block now fails these gates until its block is
written and signed.
