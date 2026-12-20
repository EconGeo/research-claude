# tests/test_citation_sources.py — plan 2026-12-18, A5: paraphrases of cited work name the passage read,
# and `/verify-claims` runs at `post writer` on the manuscript as it stands.
# Regression shape from the 2026-12-18 forensics record (docs/audits/): citation
# paraphrases written from verifier summaries, with no passage behind them, reached a scored draft.
import json, os, pathlib, sys, time, unittest
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests")); sys.path.insert(0, str(ROOT / "scripts"))
import citation_source_check as csc
from test_pipeline import FixtureCase, run

DOC = """---
title: x
---

# Introduction

Prior work finds big effects [@smith2019]. See @tbl-main.

# Literature

{lit}

```{{r}}
# @notacite in a chunk
```

## Hypotheses

{hyp}

# Results

Effects are large (@tbl-main; @smith2019).
"""
default = csc.section_matcher(None)
probs = lambda lit, hyp="We expect H1.": csc.problems(DOC.format(lit=lit, hyp=hyp), default)

class TestCheck(unittest.TestCase):
    def test_unsourced_paraphrase_from_a_summary_is_flagged(self):
        p = probs("Smith et al. (2019) show that commissions fell [@smith2019, p. 4].")
        self.assertEqual(len(p), 1); self.assertIn("commissions fell", p[0][1]); self.assertEqual(p[0][0], 11)
    def test_src_span_and_zotpilot_id_are_sources(self):
        self.assertEqual(probs('[Jones finds a drop [@jones2020]]{.src ref="jones" id="c1"}. '
                               "Lee shows stickiness [@lee2021] <!-- zp:ABCD1234:12 -->."), [])
    def test_each_sentence_needs_its_own_source(self):
        p = probs("Lee shows stickiness [@lee2021] <!-- zp:ABCD1234:12 -->. Kim finds the opposite [@kim2022].")
        self.assertEqual(len(p), 1); self.assertIn("Kim", p[0][1])
    def test_a_partly_tagged_sentence_is_flagged(self):
        p = probs('[Jones finds a drop [@jones2020]]{.src ref="j" id="c1"} and @kim2022 agrees.')
        self.assertEqual(len(p), 1)
    def test_subsections_of_a_checked_section_are_checked(self):
        p = probs("No citations here.", hyp="We expect H1 following @park2018.")
        self.assertEqual(len(p), 1); self.assertIn("park2018", p[0][1])
    def test_other_sections_crossrefs_code_and_abbreviations(self):
        self.assertEqual(probs("A claim with e.g. an abbreviation and a figure (@fig-x) but no citation."), [])
        p = probs("A claim with e.g. an abbreviation cites @kim2022 and continues. Then a plain sentence.")
        self.assertEqual(len(p), 1); self.assertIn("e.g. an abbreviation", p[0][1])
    def test_an_ordinary_html_comment_is_not_a_source(self):
        self.assertEqual(len(probs("Kim finds a drop [@kim2022] <!-- TODO check -->.")), 1)
    def test_project_section_list_replaces_the_default(self):
        import tempfile
        d = pathlib.Path(tempfile.mkdtemp()); (d / "CLAUDE.md").write_text("manuscript: m.qmd\nparaphrase-sections: Introduction\n")
        p = csc.problems(DOC.format(lit="Kim [@kim2022] finds X.", hyp="H1."), csc.section_matcher(d))
        self.assertEqual([l for l, _ in p], [7])
    def test_cli_exit_codes(self):
        import subprocess, tempfile
        d = pathlib.Path(tempfile.mkdtemp()); ms = d / "m.qmd"
        ms.write_text(DOC.format(lit="Kim finds a drop [@kim2022].", hyp="H1."))
        r = subprocess.run([sys.executable, str(ROOT / "scripts" / "citation_source_check.py"), "m.qmd", "--root", str(d)],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 1, r.stdout); self.assertIn("UNSOURCED m.qmd:11", r.stdout)
        ms.write_text(DOC.format(lit="Kim finds a drop [@kim2022] <!-- zp:K1:3 -->.", hyp="H1."))
        r = subprocess.run([sys.executable, str(ROOT / "scripts" / "citation_source_check.py"), "m.qmd", "--root", str(d)],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout)

class TestPostWriter(FixtureCase):
    """The two predicates on the writer's `post`."""
    def setUp(self):
        super().setUp()
        os.symlink(ROOT / "scripts" / "citation_source_check.py", self.t / ".claude" / "scripts" / "citation_source_check.py")
        import pipeline as pl; self.pl = pl
        self.ms = pl.declared_manuscript(self.t)
        if not (self.t / "quality_reports" / "pipeline_state.json").exists(): run("state", "init", root=self.t)
    def pred(self, t):
        return self.pl.evaluate({"type": t}, self.pl.Ctx(self.t, self.pl.load_reg(self.t), "writer"), post=True)
    def add_lit(self, sentence):
        self.ms.write_text(self.ms.read_text() + f"\n\n# Related Literature\n\n{sentence}\n")
    def test_citation_sources_predicate(self):
        self.add_lit("Kim finds a drop [@kim2022].")
        ok, desc = self.pred("citation-sources"); self.assertFalse(ok); self.assertIn("1 unsourced", desc)
        self.ms.write_text(self.ms.read_text().replace("[@kim2022].", "[@kim2022] <!-- zp:K1:3 -->."))
        ok, desc = self.pred("citation-sources"); self.assertTrue(ok, desc)
    def verified(self, result="pass"):
        rep = self.t / "quality_reports" / "verify_claims_2026-12-18.md"; rep.parent.mkdir(exist_ok=True); rep.write_text("CoVe report\n")
        rc, out = run("state", "record-verify-claims", "--report", "quality_reports/verify_claims_2026-12-18.md", "--result", result, root=self.t)
        self.assertEqual(rc, 0, out); return rc, out
    def log(self, agent):
        time.sleep(0.01); run("log", agent, root=self.t); time.sleep(0.01)
    def test_verify_claims_never_recorded(self):
        ok, desc = self.pred("verify-claims"); self.assertFalse(ok); self.assertIn("never recorded", desc)
    def test_verify_claims_full_path(self):
        self.log("writer"); self.log("claim-verifier"); self.assertEqual(self.verified()[0], 0)
        ok, desc = self.pred("verify-claims"); self.assertTrue(ok, desc)
        self.assertIn("verify-claims: passed", run("post", "writer", root=self.t)[1])
    def test_a_failed_run_blocks(self):
        self.log("writer"); self.log("claim-verifier"); self.verified("fail")
        ok, desc = self.pred("verify-claims"); self.assertFalse(ok); self.assertIn("'fail'", desc)
    def test_a_manuscript_change_after_the_run_makes_it_stale(self):
        self.log("writer"); self.log("claim-verifier"); self.verified()
        self.ms.write_text(self.ms.read_text() + "\nOne more sentence.\n")
        ok, desc = self.pred("verify-claims"); self.assertFalse(ok); self.assertIn("manuscript changed", desc)
    def test_a_run_before_the_writer_does_not_count(self):
        self.log("claim-verifier"); self.log("writer"); self.verified()
        ok, desc = self.pred("verify-claims"); self.assertFalse(ok); self.assertIn("before the writer", desc)
    def test_no_claim_verifier_dispatch(self):
        self.log("writer"); self.verified()
        ok, desc = self.pred("verify-claims"); self.assertFalse(ok); self.assertIn("no claim-verifier completion", desc)
    def test_both_are_on_post_writer(self):
        out = run("post", "writer", root=self.t)[1]
        self.assertIn("citation-sources", out); self.assertIn("verify-claims", out)

if __name__ == "__main__":
    unittest.main()
