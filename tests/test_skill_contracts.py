"""Progressive-disclosure and size contracts for skills/.

A bundled file must be named in the step that reads it, or in the agent that reads it. A
`## Bundled Resources` table at the end of a SKILL.md does not count: it tells the model what
exists, never when to read it, so the model either reads nothing (the file rots into an orphan
that contradicts its inline summary) or reads everything defensively. Both were found across
this tree on 2026-09-15.

KNOWN_UNBOUND is a ratchet. Entries come out as each skill is refactored. Nothing goes in.
"""
import pathlib, re, unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]

# Sections that CATALOGUE files rather than USE them. Stripped before the search, so a file
# named only here still counts as unbound.
CATALOGUE = re.compile(r"^## (Bundled [Rr]esources|Resources|Principles|Rules)\b.*?(?=^## |\Z)",
                       re.M | re.S)

# Emptied 2026-09-24: setup.md and talk.md bound in pipeline/SKILL.md; audit-10-checks.md deleted
# (verifier.md is the one definition). Nothing goes in.
KNOWN_UNBOUND: set[str] = set()

# Level-2 budget in characters of SKILL.md body (frontmatter excluded). Ratchet downward only,
# except for a deliberate, documented raise (see 2026-09-24 note below).
#
# Measured 2026-09-16 after the refactor: review 10,878 / strategize 7,967 / write 7,482 /
# discover 5,934 / checkpoint 5,495 — each already within 122 chars of its cap, so rounding the
# achieved size up to the next 500 reproduces these numbers exactly and there is nothing left to
# ratchet this round. Headroom is deliberately thin: pasting a table back into any of these files
# turns this test red, which is the point.
#
# 2026-09-24: review's cap raised 11,000 -> 11,500. The 2026-09-16 pass had cut a scannable
# "Save Reports" outputs list from --peer (and an unrelated re-run-logging instruction) purely to
# fit the inherited 11,000 cap, which was never a reasoned token-economics ceiling — it was just
# the as-measured size rounded up. SKILL.md bodies load in full only when the skill is dispatched
# (see the assertion message below), not as standing context in every session, so the exactness
# this section restores costs nothing except in a /review session, where it's exactly what earns
# its keep. Restored; new measured size 11,296.
#
# 2026-09-24: write's cap raised 7,500 -> 7,600. Phase 3.5 pointed Paper Type Detection at
# `.claude/references/narrative-arcs.md` (the same file `/talk` reads) so the file actually
# delivers what its spec asked for — "independent of `/talk`", usable from `/write` too. One
# sentence, not a table; new measured size 7,589.
# 2026-09-24 (09-16 closeout, Task 1): review's cap raised 11,500 -> 12,500. `--theory` was
# advertised in the flag list with no mode section — a weight-20 component whose critic-only
# route dispatched nothing — and `--stress` reused --peer's Phase 3 recording from a file stress
# mode never writes. The new mode section, the `--variance` refusal line (D-19) and the stress
# fix cost +861 net after moving two incident paragraphs to gotchas.md. Measured size 12,157.
# 2026-09-24 (09-16 closeout, Task 3): discover's cap raised 6,000 -> 6,200. `/discover data`
# had no `state strike explorer` line, so the data stage could never escalate (the driver's
# generic strike, now removed, was the only thing that ever counted a round there). The strike
# line is a dispatch instruction, not prose; measured size 6,141.
# 2026-09-24 (option gates, Task A2): strategize's cap raised 8,000 -> 8,500. The design gate
# (audit §3 P4 row 1) is a wait instruction, plus the theorist's questions moved to the main
# session; measured size 8,464.
# 2026-09-24 (option gates, Task A6): review 12,500 -> 12,700. Two gate lines in --peer
# (journal candidates when none is given; alternative venues on desk reject); measured 12,521.
# 2026-09-25 (timestamped strategy memos): strategize 8,500 -> 8,700. Step 4 names the memo the
# critic scored in its report; Step 5's revision writes a new memo; Step 6's filename is
# timestamped and never overwritten (the full rule lives in agents/strategist.md); measured 8,662.
# 2026-09-27 (conceptual-review paper type, Task 8 fix round 1): strategize 8,700 -> 8,800. The
# design-checklist list gained `conceptual-review` and the option gate gained a one-line
# conceptual-review variant (no variation/estimand columns); measured 8,790.
# 2026-09-29 (L-005, writer-critic render inputs): review 12,700 -> 13,100. One paragraph under
# `## Mode Details` and a clause in Comprehensive item 2: every route that dispatches
# writer-critic runs `pipeline.py critic-inputs` first and names the log (the critic has no
# Bash); measured 13,054.
# 2026-09-29 (rule load exclusions): strategize 8,800 -> 8,850. `option-gates.md` no longer loads
# at startup (`claudeMdExcludes`), so the design gate's rule citation became an explicit read
# ("read ... first"); +11 chars, measured 8,801.
# 2026-09-29 (rule load exclusions, final-review fix): review 13,100 -> 13,200. The desk-reject
# venue gate gained its own read of option-gates.md (it runs when a journal was given, so the
# Phase 1 read never ran); measured 13,110.
# 2026-10-14 (author ruling): review 13,200 -> 13,500. `572cbeb` added the critic-inputs step
# before coder-critic on `--code <manuscript>`; measured 13,414.
# 2026-10-18 (design lock, Task 13): review 13,500 -> 14,450. The design-lock `pre writer` gate,
# dispatch-ok / critic-context / ledger add before and after each critic, and referee requests as
# ledger proposals; measured 14,413.
BUDGET = {
    "review": 14450,
    # 2026-10-17 (rule diet tier 2): strategize 8,850 -> 8,900, write 9,050 -> 9,100, discover
    # 7,500 -> 7,550. agents.md left startup loading, so each dispatching skill reads it before its
    # first dispatch (one line); measured 8,860 / 9,073 / 7,532.
    # 2026-12-18 (premise gate, plan A1-A3): strategize 8,900 -> 8,950. Step 3b points to
    # templates/premise-registry.md, where the premise add/challenge/verify procedure lives;
    # measured 8,942.
    "strategize": 8950,
    # 2026-09-24 (option gates, Task A9): write 7,600 -> 8,100. The GATE 1 / abstract hook
    # gate and the ambiguous-paper-type confirmation; measured 8,033.
    # 2026-09-24 (routing, Task B6): write 8,100 -> 8,200. Step 1 lists the manuscript
    # instead of reading it in full — a longer sentence for a much smaller context; measured 8,123.
    # 2026-09-25 (timestamped strategy memos): write 8,200 -> 8,250. Step 3 reads the newest
    # timestamped memo, not a fixed name; measured 8,217.
    # 2026-09-29 (L-005, writer-critic render inputs): write 8,250 -> 8,850. Step 5 gains the
    # `critic-inputs` run and its log path in the dispatch, and the humanize route does the same;
    # a dispatch instruction at each of the two writer-critic sites; measured 8,828.
    # 2026-09-29 (rule load exclusions, minor fix): write 8,850 -> 9,050. GATE 1's option gate moved
    # from Step 6 into Step 4, before the writer is dispatched: its pick is the intro's first
    # paragraph, and `intro`/`abstract` reached it only after drafting. Measured 9,014.
    # 2026-10-18 (design lock, Task 13): write 9,100 -> 9,600. Step 0 runs `pre writer` as a
    # blocking step; Step 5 adds dispatch-ok / critic-context and a ledger row per finding;
    # measured 9,584.
    # 2026-12-18 (plan A5, sourced paraphrases): write 9,600 -> 9,750. Step 4 points to
    # templates/source-paraphrases.md (the `.src` / ZotPilot passage-id rule and the /verify-claims run
    # `post writer` now needs); measured 9,730.
    # 2026-12-19 (plan B2, journal norms): write 9,750 -> 10,100. The `/write norms` mode: what it
    # produces, the template it follows and its done test; measured 10,089.
    "write": 10100,
    # 2026-09-24 (option gates, Task A3): discover 6,200 -> 7,300. Four gates (question
    # framings, journal tiers, data shortlist, ideas), each a wait instruction; measured 7,195.
    # 2026-09-24 (routing, Task B5): discover 7,300 -> 7,500. Ideate's novelty check now
    # names lit-scout and the local-first rule; measured 7,429.
    "discover": 7550,
    # 2026-09-25 (improvement loop, Task 4): checkpoint 5,500 -> 5,900. 4a appends the
    # correction to the shared ledger (one command, one id on the report line); measured 5611.
    "checkpoint": 5900,
}


def agent_text():
    return "\n".join(p.read_text() for p in (ROOT / "agents").glob("*.md"))


def body_of(skill_md):
    return re.sub(r"^---\n.*?\n---\n", "", skill_md.read_text(), count=1, flags=re.S)


class TestStepBinding(unittest.TestCase):
    def test_every_bundled_file_is_bound_to_a_step_or_an_agent(self):
        agents = agent_text()
        unbound = []
        for skill_dir in sorted((ROOT / "skills").iterdir()):
            skill_md = skill_dir / "SKILL.md"
            if not skill_md.exists():
                continue
            steps = CATALOGUE.sub("", skill_md.read_text())
            for f in sorted(skill_dir.rglob("*.md")):
                if f.name == "SKILL.md":
                    continue
                rel = f.relative_to(ROOT).as_posix()
                named = rel in steps or f.name in steps or rel in agents or f.name in agents
                if not named and rel not in KNOWN_UNBOUND:
                    unbound.append(rel)
        self.assertEqual([], unbound,
                         "bundled files named in no step and no agent (bind them, or delete them)")

    def test_the_allowlist_has_no_stale_entries(self):
        """An entry that is now bound must come out, or the ratchet stops ratcheting."""
        agents = agent_text()
        stale = []
        for rel in sorted(KNOWN_UNBOUND):
            f = ROOT / rel
            if not f.exists():
                stale.append(f"{rel} (file is gone)")
                continue
            skill_md = ROOT / "skills" / rel.split("/")[1] / "SKILL.md"
            steps = CATALOGUE.sub("", skill_md.read_text())
            if rel in steps or f.name in steps or rel in agents or f.name in agents:
                stale.append(f"{rel} (now bound)")
        self.assertEqual([], stale, "remove these from KNOWN_UNBOUND")


class TestLevelTwoBudget(unittest.TestCase):
    def test_refactored_skills_stay_under_budget(self):
        over = []
        for name, cap in sorted(BUDGET.items()):
            n = len(body_of(ROOT / "skills" / name / "SKILL.md"))
            if n > cap:
                over.append(f"{name}: {n} chars > {cap}")
        self.assertEqual([], over, "SKILL.md bodies load in full on every invocation")


if __name__ == "__main__":
    unittest.main()
