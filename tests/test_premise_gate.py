# tests/test_premise_gate.py — premise registry, challenge and the gate (plan 2026-12-18, A1–A3).
# Each regression case from the 2026-12-18 forensics record (docs/audits/) that the gate claims to
# catch must be refused: an "untreated" comparison whose own rules timeline contradicts it, a placebo date
# that is an event date, and an ASSUMED premise reaching sign.
import csv, pathlib, shutil, sys, tempfile, unittest
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests")); sys.path.insert(0, str(ROOT / "scripts"))
from test_design_block import BASE, seed_premises
from test_design_lock import run
from premise_review_sim import simulate_premise_review, report_text, write_receipt
import author_token as tok, design_block as dsb, premise_registry as pr

class PremiseCase(unittest.TestCase):
    def setUp(self):
        self.t = pathlib.Path(tempfile.mkdtemp())
        (self.t / "CLAUDE.md").write_text("manuscript: m.qmd\n")
        (self.t / "rules").mkdir(); shutil.copy(ROOT / "rules" / "registry.yaml", self.t / "rules" / "registry.yaml")
        (self.t / "explorations").mkdir()
        for f in ("power.qmd", "size.qmd"): (self.t / "explorations" / f).write_text("---\ntitle: check\n---\n")
        self.ms = self.t / "m.qmd"; self.ms.write_text(BASE)
    def tearDown(self): shutil.rmtree(self.t)
    def p(self, *a): return run("premise", *a, root=self.t)
    def sign(self, review=True):
        if review: simulate_premise_review(self.t)
        tok.issue(self.t, "sign", None, dsb.design_hash(self.ms.read_text()))
        return run("design", "sign", "--signer", "author", root=self.t)
    def source(self, sid, sentence, text):
        (self.t / "sources").mkdir(exist_ok=True); (self.t / "sources" / f"{sid}.txt").write_text(text)
        reg = self.t / "quality_reports" / "sources.csv"; reg.parent.mkdir(exist_ok=True)
        new = not reg.exists()
        with reg.open("a", newline="") as f:
            w = csv.DictWriter(f, fieldnames=["id", "file", "sentence", "page", "label", "cleanup"])
            if new: w.writeheader()
            w.writerow({"id": sid, "file": f"sources/{sid}.txt", "sentence": sentence, "page": "3", "label": "", "cleanup": ""})
    def challenge(self, pid, verdict="upheld"):
        return self.p("challenge", pid, "--search", "zotero", "rule adoption comparison", "no paper reports adoption",
                      "--search", "archive", "rules page 2019-2021", "no change listed", "--verdict", verdict)
    def register_verified(self):
        """P-001 treatment (challenged, chunk evidence) and P-002 date; returns nothing, asserts each step."""
        self.assertEqual(self.p("add", "--kind", "treatment", "--claim", "Units outside the rule are untreated")[0], 0)
        self.assertEqual(self.p("add", "--kind", "date", "--claim", "The rule took effect 2020-01-01")[0], 0)
        self.assertEqual(self.challenge("P-001")[0], 0)
        for pid in ("P-001", "P-002"):
            rc, out = self.p("verify", pid, "--evidence", "chunk:estimate-main = 1"); self.assertEqual(rc, 0, out)

class TestRegistry(PremiseCase):
    def test_full_path_signs(self):
        self.register_verified()
        rc, out = self.sign(); self.assertEqual(rc, 0, out)
    def test_a_memo_sentence_is_not_evidence(self):
        self.p("add", "--kind", "date", "--claim", "The rule took effect 2020-01-01")
        rc, out = self.p("verify", "P-001", "--evidence", "strategy memo §2 says the rule took effect in 2020")
        self.assertEqual(rc, 1); self.assertIn("is not evidence", out)
    def test_a_chunk_that_does_not_exist_is_not_evidence(self):
        self.p("add", "--kind", "date", "--claim", "The rule took effect 2020-01-01")
        rc, out = self.p("verify", "P-001", "--evidence", "chunk:nope = 1"); self.assertEqual(rc, 1); self.assertIn("not a chunk label", out)
    def test_source_evidence_must_be_found_verbatim(self):
        self.source("rules", "The rule applies from 1 January 2020.", "Preamble.\n\nThe rule applies from 1 January 2020.\n")
        self.p("add", "--kind", "date", "--claim", "The rule took effect 2020-01-01")
        rc, out = self.p("verify", "P-001", "--evidence", "src:rules"); self.assertEqual(rc, 0, out)
        self.source("bad", "The rule applies from 1 March 2020.", "The rule applies from 1 January 2020.\n")
        self.p("add", "--kind", "date", "--claim", "The second rule took effect 2020-03-01")
        rc, out = self.p("verify", "P-002", "--evidence", "src:bad"); self.assertEqual(rc, 1); self.assertIn("not found verbatim", out)
    def test_untreated_premise_needs_a_challenge(self):
        self.p("add", "--kind", "coverage", "--claim", "Market B is unaffected by the rule")
        rc, out = self.p("verify", "P-001", "--evidence", "chunk:estimate-main = 1")
        self.assertEqual(rc, 1); self.assertIn("needs a recorded challenge", out)
    def test_a_challenge_needs_two_searches_in_two_places(self):
        self.p("add", "--kind", "treatment", "--claim", "Market B is untreated")
        rc, out = self.p("challenge", "P-001", "--search", "web", "q", "nothing", "--verdict", "upheld")
        self.assertEqual(rc, 1); self.assertIn("two different places", out)
    def test_direct_edit_is_denied_by_design_guard(self):
        import subprocess, json, os
        payload = {"tool_name": "Write", "tool_input": {"file_path": str(self.t / "quality_reports" / "premises.md"), "content": "x"}}
        r = subprocess.run([sys.executable, str(ROOT / "hooks" / "design-guard.py")], input=json.dumps(payload),
                           capture_output=True, text=True, env={**os.environ, "CLAUDE_PROJECT_DIR": str(self.t)})
        self.assertIn("deny", r.stdout)

class TestRegressionCases(PremiseCase):
    def test_untreated_comparison_contradicted_by_its_own_rules_timeline(self):
        # The rules-page quote is real, but the same source's timeline contradicts the premise.
        self.source("rulespage", "Members are not required to offer compensation.",
                    "Members are not required to offer compensation.\n\nTimeline: compensation offers were barred from 2021-05-01.\n")
        self.p("add", "--kind", "treatment", "--claim", "Market B is untreated (no compensation rule) throughout 2018-2023")
        self.p("add", "--kind", "date", "--claim", "The rule took effect 2020-01-01")
        rc, out = self.p("challenge", "P-001", "--search", "archive", "Market B rules page, all versions",
                         "timeline: compensation offers barred from 2021-05-01", "--search", "data",
                         "Market B compensation field by month", "field drops to zero in 2021-05", "--verdict", "contradicted")
        self.assertEqual(rc, 0, out); self.assertIn("CONTRADICTED", out)
        q = (self.t / "quality_reports" / "questions_for_author.md").read_text()
        self.assertIn("P-001 is contradicted", q); self.assertIn("not a wording one", q)
        rc, out = self.p("verify", "P-001", "--evidence", "src:rulespage"); self.assertEqual(rc, 1); self.assertIn("never verified", out)
        self.p("verify", "P-002", "--evidence", "chunk:estimate-main = 1")
        rc, out = self.sign(); self.assertEqual(rc, 1); self.assertIn("P-001 is CONTRADICTED", out)
        rc, out = run("pre", "coder", root=self.t); self.assertIn("MISSING premises", out)
    def test_placebo_date_that_is_an_event_date(self):
        self.register_verified()
        self.p("add", "--kind", "date", "--claim", "The court verdict was announced 2019-10-31")
        self.p("verify", "P-003", "--evidence", "chunk:estimate-main = 1")
        self.ms.write_text(BASE.replace("premises: [P-001, P-002]", "premises: [P-001, P-002, P-003]").replace(
            "    M2: {outcome: y, comparison: cross-unit, baseline: [\"2018/2019\"], post: [\"2020/2021\"], seasonality: none, chunks: [robustness-alt], reference: headline}",
            "    M2: {outcome: y, comparison: placebo date, baseline: [\"2018/2019\"], post: [\"2020/2021\"], seasonality: none, chunks: [robustness-alt], "
            "deviation: {decision: D-9, reason: \"placebo at 2019-10-31\"}}"))
        rc, out = self.sign(); self.assertEqual(rc, 1, out); self.assertIn("placebo", out); self.assertIn("2019-10-31", out)
    def test_window_premise_is_not_an_event(self):
        # a verified window (a range) never counts as an event date, even when a placebo model's dates overlap it
        self.register_verified()
        self.p("add", "--kind", "date", "--claim", "Fit window 2018-01..2019-12, post window 2020-01..2021-12")
        self.p("verify", "P-003", "--evidence", "chunk:estimate-main = 1")
        self.ms.write_text(BASE.replace("premises: [P-001, P-002]", "premises: [P-001, P-002, P-003]").replace(
            "comparison: cross-unit, baseline", "comparison: placebo outcomes 2019-12, baseline"))
        rc, out = self.sign(); self.assertNotIn("a placebo date must not be an event", out)
    def test_event_month_outside_placebo_field_is_not_flagged(self):
        # a model that mentions placebo in one field is not compared on its other fields' dates
        self.register_verified()
        self.p("add", "--kind", "date", "--claim", "The court verdict was announced 2019-10-31")
        self.p("verify", "P-003", "--evidence", "chunk:estimate-main = 1")
        self.ms.write_text(BASE.replace("premises: [P-001, P-002]", "premises: [P-001, P-002, P-003]").replace(
            "comparison: cross-unit, baseline", "comparison: placebo outcomes, baseline: [\"2019-10/2019-12\"], extra"))
        rc, out = self.sign(); self.assertNotIn("a placebo date must not be an event", out)
    def test_assumed_premise_reaching_sign(self):
        self.register_verified()
        self.ms.write_text(BASE.replace('definition: "first permit issued under the new rule"',
                                        'definition: "first permit issued under the new rule [ASSUMED]"'))
        rc, out = self.sign(); self.assertEqual(rc, 1); self.assertIn("ASSUMED", out)
    def test_unverified_named_premise_blocks_sign(self):
        self.p("add", "--kind", "treatment", "--claim", "Units outside the rule are untreated")
        self.p("add", "--kind", "date", "--claim", "The rule took effect 2020-01-01")
        rc, out = self.sign(); self.assertEqual(rc, 1); self.assertIn("P-001 is UNVERIFIED", out)
    def test_no_premises_list_blocks_sign(self):
        self.register_verified(); self.ms.write_text(BASE.replace("  premises: [P-001, P-002]\n", ""))
        rc, out = self.sign(); self.assertEqual(rc, 1); self.assertIn("design.premises is missing", out)
    def test_design_must_name_a_treatment_and_a_date_premise(self):
        self.register_verified(); self.ms.write_text(BASE.replace("premises: [P-001, P-002]", "premises: [P-002]"))
        rc, out = self.sign(); self.assertEqual(rc, 1); self.assertIn("no treatment premise is named", out)
    def test_source_evidence_that_stops_checking_blocks(self):
        self.source("rules", "The rule applies from 1 January 2020.", "The rule applies from 1 January 2020.\n")
        self.register_verified()
        self.p("add", "--kind", "rule", "--claim", "The rule applies from 2020")
        self.assertEqual(self.p("verify", "P-003", "--evidence", "src:rules")[0], 0)
        self.ms.write_text(BASE.replace("premises: [P-001, P-002]", "premises: [P-001, P-002, P-003]"))
        (self.t / "sources" / "rules.txt").write_text("The rule was withdrawn.\n")
        rc, out = self.sign(); self.assertEqual(rc, 1); self.assertIn("evidence no longer checks", out)
        self.assertTrue(pr.evidence_gate(self.t, self.ms))

class TestExemptAndStrategy(PremiseCase):
    def test_design_exempt_paper_still_needs_verified_premises(self):
        self.ms.write_text("---\ntitle: x\n---\nbody\n\n```{r}\n#| label: estimate-main\n1\n```\n")
        (self.t / "CLAUDE.md").write_text("manuscript: m.qmd\ndesign-exempt: begun before the pipeline\n")
        rc, out = run("premise", "gate", root=self.t); self.assertEqual(rc, 1); self.assertIn("no premise registry", out)
        self.register_verified()
        rc, out = run("premise", "gate", root=self.t); self.assertEqual(rc, 1); self.assertIn("no premise-critic review", out)
        rc, out = simulate_premise_review(self.t); self.assertEqual(rc, 0, out)
        rc, out = run("premise", "gate", root=self.t); self.assertEqual(rc, 0, out)
    def test_strategy_stage_needs_registration_before_a_block_exists(self):
        ms = "---\ntitle: x\n---\nbody\n"; self.ms.write_text(ms)
        ctx_ok = lambda: __import__("pipeline").evaluate({"type": "premises", "stage": "strategy"},
                                                          __import__("pipeline").Ctx(self.t, {"agents": {}}, "strategist"))
        ok, desc = ctx_ok(); self.assertFalse(ok); self.assertIn("no treatment premise registered", desc)
        self.p("add", "--kind", "treatment", "--claim", "Units outside the rule are untreated")
        self.p("add", "--kind", "date", "--claim", "The rule took effect 2020-01-01")
        ok, desc = ctx_ok(); self.assertTrue(ok, desc)

class TestPremiseCritic(PremiseCase):
    """A4: an independent premise-critic review, bound to the registry and the design: block as they stand."""
    REP = "quality_reports/reviews/premise-critic_2000-01-01.md"
    def save_report(self, text):
        rep = self.t / self.REP; rep.parent.mkdir(parents=True, exist_ok=True); rep.write_text(text)
    def read_all(self):
        span = dsb.design_span(self.ms.read_text())
        reg = self.t / pr.PREMISES_REL
        write_receipt(self.t, [(reg, (1, len(reg.read_text().splitlines()))), (self.ms, (1, span[1]))])
    def review(self): return self.p("review", "--report", self.REP)
    def test_sign_refused_without_a_review(self):
        self.register_verified()
        rc, out = self.sign(review=False); self.assertEqual(rc, 1); self.assertIn("no premise-critic review recorded", out)
    def test_review_refused_unless_the_critic_read_the_registry_and_the_block(self):
        self.register_verified(); self.save_report(report_text(["P-001", "P-002"]))
        rc, out = self.review(); self.assertEqual(rc, 1); self.assertIn("premise-critic has not read", out)
        self.assertIn("premises.md", out); self.assertIn("m.qmd", out)
    def test_a_read_of_an_earlier_registry_does_not_count(self):
        self.register_verified(); self.read_all()
        self.p("add", "--kind", "coverage", "--claim", "Data start in 2015")
        self.save_report(report_text(["P-001", "P-002", "P-003"]))
        rc, out = self.review(); self.assertEqual(rc, 1); self.assertIn("has not read", out)
    def test_every_premise_needs_a_verdict_and_two_searches_in_two_places(self):
        self.register_verified(); self.read_all()
        self.save_report(report_text(["P-001"]))
        rc, out = self.review(); self.assertEqual(rc, 1); self.assertIn("no `VERDICT P-002:`", out)
        self.save_report(report_text(["P-001", "P-002"], searches=1))
        rc, out = self.review(); self.assertEqual(rc, 1); self.assertIn("two different places", out)
    def test_the_critic_must_look_for_unregistered_premises(self):
        self.register_verified(); self.read_all()
        self.save_report(report_text(["P-001", "P-002"]).replace("UNREGISTERED: none\n", ""))
        rc, out = self.review(); self.assertEqual(rc, 1); self.assertIn("UNREGISTERED:", out)
    def test_report_must_be_a_saved_premise_critic_review(self):
        self.register_verified(); self.read_all()
        (self.t / "elsewhere.md").write_text(report_text(["P-001", "P-002"]))
        rc, out = self.p("review", "--report", "elsewhere.md"); self.assertEqual(rc, 1); self.assertIn("premise-critic_<YYYY-MM-DD>", out)
    def test_mls_pin_shape_the_critic_contradicts_an_upheld_challenge(self):
        # The registry's own challenge upheld "untreated"; the critic's own archive search finds the
        # compensation timeline. Sign is refused until the contradiction is recorded and the design changes.
        self.register_verified()
        rc, out = simulate_premise_review(self.t, verdicts={"P-001": "CONTRADICTED"}); self.assertEqual(rc, 0, out)
        self.assertIn("1 CONTRADICTED", out)
        rc, out = self.sign(review=False); self.assertEqual(rc, 1); self.assertIn("premise-critic found P-001 CONTRADICTED", out)
    def test_unsupported_and_unregistered_block(self):
        self.register_verified()
        simulate_premise_review(self.t, verdicts={"P-002": "UNSUPPORTED"}, unregistered="comparison market C is untreated (models.M2)")
        rc, out = self.sign(review=False); self.assertEqual(rc, 1)
        self.assertIn("P-002 UNSUPPORTED", out); self.assertIn("unregistered premise: comparison market C", out)
    def test_a_registry_change_after_the_review_makes_it_stale(self):
        self.register_verified(); simulate_premise_review(self.t)
        self.p("add", "--kind", "coverage", "--claim", "Data start in 2015")
        rc, out = self.sign(review=False); self.assertEqual(rc, 1); self.assertIn("registry changed after the premise-critic review", out)
    def test_a_design_change_after_the_review_makes_it_stale(self):
        self.register_verified(); simulate_premise_review(self.t)
        self.ms.write_text(BASE.replace("cluster: region", "cluster: state"))
        rc, out = self.sign(review=False); self.assertEqual(rc, 1); self.assertIn("design: block changed after the premise-critic review", out)
    def test_review_record_is_pipeline_only(self):
        import subprocess, json, os
        payload = {"tool_name": "Write", "tool_input": {"file_path": str(self.t / "quality_reports" / "premise_review.json"), "content": "{}"}}
        r = subprocess.run([sys.executable, str(ROOT / "hooks" / "design-guard.py")], input=json.dumps(payload),
                           capture_output=True, text=True, env={**os.environ, "CLAUDE_PROJECT_DIR": str(self.t)})
        self.assertIn("deny", r.stdout)
    def test_read_receipts_cannot_be_forged(self):
        import subprocess, json, os
        def guard(payload):
            return subprocess.run([sys.executable, str(ROOT / "hooks" / "design-guard.py")], input=json.dumps(payload),
                                  capture_output=True, text=True, env={**os.environ, "CLAUDE_PROJECT_DIR": str(self.t)}).stdout
        rcpt = str(self.t / "quality_reports" / "reads" / "premise-critic" / "x.json")
        self.assertIn("deny", guard({"tool_name": "Write", "tool_input": {"file_path": rcpt, "content": "{}"}}))
        for cmd in ("echo '{}' > quality_reports/reads/premise-critic/x.json", "cp /tmp/x quality_reports/reads/premise-critic/",
                    "python3 -c 'open(\"quality_reports/reads/premise-critic/x.json\",\"w\")'", "rm -rf quality_reports/reads"):
            self.assertIn("deny", guard({"tool_name": "Bash", "tool_input": {"command": cmd}}), cmd)
        for cmd in ("cat quality_reports/reads/premise-critic/x.json", "ls quality_reports/reads/premise-critic"):
            self.assertNotIn("deny", guard({"tool_name": "Bash", "tool_input": {"command": cmd}}), cmd)

if __name__ == "__main__":
    unittest.main()
