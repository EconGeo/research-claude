import csv, json, pathlib, shutil, subprocess, sys, tempfile, unittest
ROOT = pathlib.Path(__file__).resolve().parents[1]
PIPE = ROOT / "scripts" / "pipeline.py"
sys.path.insert(0, str(ROOT / "tests")); sys.path.insert(0, str(ROOT / "scripts"))
from test_design_block import BASE, seed_premises
from premise_review_sim import simulate_premise_review
import author_token as tok, design_block as dsb

def run(*a, root):
    p = subprocess.run([sys.executable, str(PIPE), "--root", str(root), *a], capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr

class DesignCase(unittest.TestCase):
    def setUp(self):
        self.t = pathlib.Path(tempfile.mkdtemp())
        (self.t / "CLAUDE.md").write_text("manuscript: m.qmd\n")
        (self.t / "rules").mkdir(); shutil.copy(ROOT / "rules" / "registry.yaml", self.t / "rules" / "registry.yaml")
        (self.t / "explorations").mkdir()
        for f in ("power.qmd", "size.qmd"): (self.t / "explorations" / f).write_text("---\ntitle: check\n---\n")
        self.ms = self.t / "m.qmd"; self.ms.write_text(BASE); seed_premises(self.t)
    def tearDown(self): shutil.rmtree(self.t)
    def approve(self, op, reason=None):        # stands in for hooks/design-token.py
        if op == "sign": simulate_premise_review(self.t)   # stands in for the premise-critic dispatch (A4)
        tok.issue(self.t, op, reason, dsb.design_hash(self.ms.read_text()))
    def sign(self):
        self.approve("sign"); return run("design", "sign", "--signer", "author", root=self.t)
    def unlock(self, reason):
        self.approve("unlock", reason); return run("design", "unlock", "--reason", reason, root=self.t)
    def edit(self, old, new):
        self.ms.write_text(self.ms.read_text().replace(old, new))
    def status(self):
        return run("design", "status", root=self.t)

    def test_not_retrofitted_fails_and_names_the_fix(self):
        # Author ruling 2026-12-11: no design: block fails (supersedes the 2026-09-28 ruling).
        self.ms.write_text("---\ntitle: x\n---\nbody\n")
        rc, out = self.status(); self.assertEqual(rc, 1); self.assertIn("NOT-RETROFITTED", out)
        self.assertIn("add a design: block", out); self.assertIn("approve design sign", out)
    def test_pre_coder_and_writer_block_not_retrofitted(self):
        self.ms.write_text("---\ntitle: x\n---\nbody\n")
        for agent in ("coder", "writer"):
            rc, out = run("pre", agent, root=self.t)
            self.assertEqual(rc, 1, out); self.assertIn("design-lock: NOT-RETROFITTED", out)
            self.assertIn("approve design sign", out)
    def test_design_exempt_passes_status_and_predicates(self):
        # Author ruling 2026-12-11: a pre-pipeline paper may carry `design-exempt: <reason>`.
        self.ms.write_text("---\ntitle: x\n---\nbody\n")
        (self.t / "CLAUDE.md").write_text("manuscript: m.qmd\ndesign-exempt: begun before the pipeline\n")
        rc, out = self.status(); self.assertEqual(rc, 0, out)
        self.assertIn("EXEMPT", out); self.assertIn("begun before the pipeline", out)
        for agent in ("coder", "writer"):
            out = run("pre", agent, root=self.t)[1]
            self.assertIn("design-lock: EXEMPT", out); self.assertNotIn("MISSING design-lock", out)
    def test_design_exempt_ignored_when_a_block_exists(self):
        (self.t / "CLAUDE.md").write_text("manuscript: m.qmd\ndesign-exempt: begun before the pipeline\n")
        rc, out = self.status(); self.assertEqual(rc, 1); self.assertIn("UNSIGNED", out)
    def test_empty_design_exempt_does_not_exempt(self):
        self.ms.write_text("---\ntitle: x\n---\nbody\n")
        (self.t / "CLAUDE.md").write_text("manuscript: m.qmd\ndesign-exempt:\n")
        rc, out = self.status(); self.assertEqual(rc, 1); self.assertIn("NOT-RETROFITTED", out)
    def test_unsigned_fails(self):
        rc, out = self.status(); self.assertEqual(rc, 1); self.assertIn("UNSIGNED", out)
    def test_sign_refused_without_token(self):
        simulate_premise_review(self.t)   # the premise gate passes, so the refusal is the token's
        rc, out = run("design", "sign", "--signer", "author", root=self.t)
        self.assertEqual(rc, 1); self.assertIn("no author token", out)
    def test_sign_then_signed_and_token_spent(self):
        rc, out = self.sign(); self.assertEqual(rc, 0, out)
        self.assertIn("SIGNED", self.status()[1])
        self.assertIsNotNone(json.loads((self.t / tok.TOKEN_REL).read_text())["used_at"])
    def test_token_for_another_block_refused(self):
        self.approve("sign"); self.edit("cluster: region", "cluster: state")
        simulate_premise_review(self.t)   # a fresh premise review of the edited block, so the refusal is the token's
        rc, out = run("design", "sign", "--signer", "author", root=self.t)
        self.assertEqual(rc, 1); self.assertIn("different design block", out)
    def test_sign_requires_checks_to_be_recorded_with_a_file(self):
        # What is kept of the power/size gate (author ruling 2026-12-11): the entry and its file.
        for old, new, msg in (("    size:", "    sizz:", "checks.size missing"),
                              ("explorations/size.qmd", "explorations/nope.qmd", "does not exist"),
                              ("explorations/size.qmd", "elsewhere/size.qmd", "not under explorations/")):
            with self.subTest(msg=msg):
                self.ms.write_text(BASE.replace(old, new)); self.approve("sign")
                rc, out = run("design", "sign", "--signer", "a", root=self.t)
                self.assertEqual(rc, 1); self.assertIn(msg, out)
    def test_power_and_size_results_are_information_only(self):
        # MDE above the target, a size outside 0.07-0.13 and non-numbers no longer refuse; they print.
        for old, new, note in (("mde: 0.02", "mde: 0.05", "underpowered for its own target"),
                               ("rejection_at_0.10: 0.104", "rejection_at_0.10: 0.164", "outside 0.07"),
                               ("mde: 0.02", "mde: nan", None),
                               ("target_effect: 0.03", "target_effect: inf", None)):
            with self.subTest(new=new):
                (self.t / dsb.LOCK_REL).unlink(missing_ok=True)
                self.ms.write_text(BASE.replace(old, new)); self.approve("sign")
                rc, out = run("design", "sign", "--signer", "a", root=self.t)
                self.assertEqual(rc, 0, out); self.assertIn("design: SIGNED", out)
                if note: self.assertIn(note, out); self.assertIn("information only", out)
    def test_status_prints_power_and_size(self):
        self.ms.write_text(BASE.replace("mde: 0.02", "mde: 0.05"))
        rc, out = self.status(); self.assertIn("power: MDE 0.05 vs target effect 0.03", out); self.assertIn("size: rejection 0.104", out)
    # ── the models: map (author ruling 2026-12-11) ──
    def sign_refused(self, old, new, *msgs):
        (self.t / dsb.LOCK_REL).unlink(missing_ok=True)
        self.ms.write_text(BASE.replace(old, new)); self.approve("sign")
        rc, out = run("design", "sign", "--signer", "a", root=self.t)
        self.assertEqual(rc, 1, out)
        for m in msgs: self.assertIn(m, out)
    def test_sign_refuses_without_models_map(self):
        lines = BASE.split("\n"); a = next(i for i, l in enumerate(lines) if l.startswith("  headline:"))
        b = next(i for i, l in enumerate(lines) if l.startswith("  checks:"))
        self.ms.write_text("\n".join(lines[:a] + lines[b:])); self.approve("sign")
        rc, out = run("design", "sign", "--signer", "a", root=self.t)
        self.assertEqual(rc, 1, out); self.assertIn("design.models missing", out)
    def test_sign_refuses_without_a_headline(self):
        self.sign_refused("  headline: M1\n", "", "design.headline None is not one of the models")
    def test_sign_refuses_a_model_missing_a_field(self):
        self.sign_refused("seasonality: none, chunks: [robustness-alt]", "chunks: [robustness-alt]", "model M2: missing seasonality")
    def test_sign_refuses_a_window_that_differs_without_a_deviation(self):
        # the M9 failure: a baseline that is not the headline's, passed through as if it were
        self.sign_refused('M2: {outcome: y, comparison: cross-unit, baseline: ["2018/2019"]',
                          'M2: {outcome: y, comparison: cross-unit, baseline: ["2019-07"]',
                          "model M2", "reference: headline", "[2019-07]", "[2018/2019]", "headline M1")
    def test_sign_refuses_a_deviation_without_decision_and_reason(self):
        self.sign_refused('chunks: [robustness-alt], reference: headline}', 'chunks: [robustness-alt], baseline: x, deviation: {decision: D-1}}',
                          "deviation needs both")
    def test_sign_accepts_a_differing_window_with_a_deviation_naming_a_decision(self):
        (self.t / dsb.LOCK_REL).unlink(missing_ok=True)
        self.ms.write_text(BASE.replace('baseline: ["2018/2019"], post: ["2020/2021"], seasonality: none, chunks: [robustness-alt], reference: headline}',
                           'baseline: ["2019-07"], post: ["2020/2021"], seasonality: none, chunks: [robustness-alt], deviation: {decision: D-63, reason: "reference month chosen by the author"}}'))
        self.approve("sign"); rc, out = run("design", "sign", "--signer", "a", root=self.t); self.assertEqual(rc, 0, out)
    def test_sign_refuses_a_chunk_the_manuscript_lacks(self):
        self.sign_refused("chunks: [robustness-alt]", "chunks: [robustness-gone]", "model M2: chunk robustness-gone is not a chunk label")
    def test_sign_refuses_an_unknown_headline(self):
        self.sign_refused("headline: M1", "headline: M7", "design.headline 'M7'")
    def test_changed_after_sign_fails(self):
        self.sign(); self.edit("cluster: region", "cluster: state")
        rc, out = self.status(); self.assertEqual(rc, 1); self.assertIn("CHANGED", out)
    def test_unlock_needs_token_with_the_authors_reason(self):
        self.sign()
        rc, out = run("design", "unlock", "--reason", "cluster at state level", root=self.t)
        self.assertEqual(rc, 1); self.assertIn("already used", out)       # the sign token is spent
        self.approve("unlock", "cluster at state level")
        rc, out = run("design", "unlock", "--reason", "something else", root=self.t)
        self.assertEqual(rc, 1); self.assertIn("reason", out)
    def test_amendment_writes_csv_and_md(self):
        self.sign(); self.assertEqual(self.unlock("cluster at state level")[0], 0)
        self.assertIn("UNLOCKED", self.status()[1])
        self.edit("cluster: region", "cluster: state")
        self.edit("rejection_at_0.10: 0.104", "rejection_at_0.10: 0.098")   # inference changed: checks re-run
        rc, out = self.sign(); self.assertEqual(rc, 0, out)
        rows = list(csv.DictReader((self.t / dsb.AMEND_CSV_REL).open()))
        self.assertEqual(list(rows[0].keys()), ["date", "field", "old", "new", "reason"])
        self.assertEqual([r["field"] for r in rows], ["inference", "checks.size"])
        self.assertIn("cluster: region", rows[0]["old"]); self.assertIn("cluster: state", rows[0]["new"])
        self.assertEqual(rows[0]["reason"], "cluster at state level")
        md = (self.t / dsb.AMEND_MD_REL).read_text()
        self.assertIn("cluster at state level", md); self.assertIn("+  inference:", md)
    def test_amendment_touching_sample_needs_new_checks(self):
        self.sign(); self.unlock("drop units with gaps")
        self.edit('"units observed', '"units always observed')
        rc, out = self.sign(); self.assertEqual(rc, 0, out); self.assertIn("re-run the power and size", out)   # a note, not a refusal
    def test_seed_amendment_only_before_first_signing(self):
        args = ("design", "seed-amendment", "--date", "2025-03-01", "--field", "treatment.date",
                "--old", "2019-06-01", "--new", "2020-01-01", "--reason", "statute effective date")
        self.assertEqual(run(*args, root=self.t)[0], 0)
        self.assertEqual(dsb.amendment_count(self.t), 1)
        self.sign(); rc, out = run(*args, root=self.t); self.assertEqual(rc, 1); self.assertIn("first signing", out)
    def test_corrupt_lock_fails_closed(self):
        for bad in ("", "[]", "{not json", "null", '{"status": "unlocked"}', '{"status": "signed", "hash": "x"}'):
            with self.subTest(bad=bad):
                (self.t / dsb.LOCK_REL).parent.mkdir(exist_ok=True)
                (self.t / dsb.LOCK_REL).write_text(bad)
                rc, out = self.status(); self.assertEqual(rc, 1); self.assertIn("CHANGED", out); self.assertIn("unreadable", out)
                rc, out = run("pre", "coder", root=self.t); self.assertEqual(rc, 1); self.assertIn("design-lock", out)
                self.approve("sign"); rc, out = run("design", "sign", "--signer", "a", root=self.t)
                self.assertEqual(rc, 1); self.assertNotIn("Traceback", out); self.assertIn("unreadable", out)
                self.approve("unlock", "r"); rc, out = run("design", "unlock", "--reason", "r", root=self.t)
                self.assertEqual(rc, 1); self.assertNotIn("Traceback", out)
    def test_pre_coder_blocks_unsigned(self):
        rc, out = run("pre", "coder", root=self.t); self.assertIn("design-lock", out); self.assertEqual(rc, 1)

if __name__ == "__main__": unittest.main()
