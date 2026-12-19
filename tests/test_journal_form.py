# tests/test_journal_form.py — journal norms and the form check (plan 2026-12-18, B1–B4).
# The regression case from the 2026-12-18 forensics record: a draft at 91 pages with a 58-page appendix,
# against norms like the target journal's, must FAIL, and results stated in the introduction ahead of a
# hypotheses section must be flagged. The exemplar list and the model paper need the author's approval.
import datetime as dt, json, os, pathlib, shutil, sys, tempfile, unittest
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests")); sys.path.insert(0, str(ROOT / "scripts"))
from test_design_lock import run
from test_guard_hooks import ProjectCase
import author_token as tok, journal_norms as jn, journal_form_check as jfc, pipeline as pl

JOURNAL = "Journal of Test Studies"
KEYS = [f"p{i}" for i in range(1, 9)]
CELLS = {"total_pages": "21 44 34 37 31 n/a 26 40", "appendix_pages": "0 5 2 3 2 3 0 8",
         "abstract_words": "118 160 150 210 160 125 125 200", "intro_words": "1060 900 1900 1050 1130 1150 1600 1200",
         "intro_numbers": "0 2 4 0 3 1 2 0", "body_exhibits": "14 12 15 20 8 8 10 12", "appendix_exhibits": "0 5 2 3 2 3 0 8"}

def norms_text(keys=KEYS, depth="full", measured=None, order="introduction, literature, data, method, results, robustness, conclusion"):
    rows = "\n".join(f"| {k} | Author {k} (2024) | same topic | {depth if k == keys[0] else 'full'} |" for k in keys)
    meas = "\n".join(f"| {m} | " + " | ".join(CELLS[m].split()[:len(keys)]) + " |" for m in jn.MEASURES)
    return (f"# {JOURNAL}: section norms\n\njournal: {JOURNAL}\nmeasured: {measured or dt.date.today().isoformat()}\n\n"
            f"## Exemplars\n| key | citation | why chosen | depth |\n|---|---|---|---|\n{rows}\n\n"
            f"## Measures\n| measure | " + " | ".join(keys) + " |\n|---|" + "---|" * len(keys) + f"\n{meas}\n\n"
            f"## Section order\norder: {order}\n\n## Guidance by section\nShort.\n")

def make_pdf(path, pages):
    """A minimal PDF, one text line per entry of each page (pdftotext reads it)."""
    esc = lambda s: s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    objs = ["<< /Type /Catalog /Pages 2 0 R >>",
            "<< /Type /Pages /Kids [" + " ".join(f"{4 + 2 * i} 0 R" for i in range(len(pages))) + f"] /Count {len(pages)} >>",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    for i, lines in enumerate(pages):
        stream = "BT /F1 12 Tf 14 TL 72 720 Td " + " ".join(f"({esc(l)}) Tj T*" for l in lines) + " ET"
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {5 + 2 * i} 0 R /Resources << /Font << /F1 3 0 R >> >> >>")
        objs.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream")
    out = b"%PDF-1.4\n"; offs = []
    for n, o in enumerate(objs, 1):
        offs.append(len(out)); out += f"{n} 0 obj\n{o}\nendobj\n".encode("latin-1")
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode() + b"".join(f"{o:010d} 00000 n \n".encode() for o in offs)
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    pathlib.Path(path).write_bytes(out)

def manuscript(abstract_words=150, intro_words=1100, intro_r=2, hypotheses=False, body_tbls=12, apx_tbls=3, order=None):
    intro = " ".join(["word"] * intro_words) + "".join(f" `r rc_num(est_{i})`" for i in range(intro_r))
    chunks = lambda prefix, n: "".join(f"\n```{{r}}\n#| label: tbl-{prefix}{i}\nx\n```\n" for i in range(n))
    secs = order or ["Introduction", "Literature Review", "Data", "Results", "Conclusion"]
    body = ""
    for s in secs:
        body += f"\n# {s}\n\n" + (intro if s == "Introduction" else "Some text.") + "\n"
        if s == "Introduction" and hypotheses: body += "\n# Hypotheses\n\nH1 text.\n"
        if s == "Results": body += chunks("b", body_tbls)
    body += "\n# Appendix A: Robustness {.appendix}\n\nAppendix text.\n" + chunks("a", apx_tbls)
    return ("---\ntitle: T\nformat:\n  pdf: default\nabstract: |\n  " + " ".join(["w"] * abstract_words) + "\n---\n" + body)

class NormsCase(unittest.TestCase):
    def setUp(self):
        self.t = pathlib.Path(tempfile.mkdtemp())
        (self.t / "CLAUDE.md").write_text(f"manuscript: m.qmd\ntarget-journal: {JOURNAL}\n")
        (self.t / "rules").mkdir(); shutil.copy(ROOT / "rules" / "registry.yaml", self.t / "rules" / "registry.yaml")
        (self.t / ".claude" / "scripts").mkdir(parents=True)
        for f in ("journal_form_check.py", "journal_norms.py"):
            os.symlink(ROOT / "scripts" / f, self.t / ".claude" / "scripts" / f)
        self.ms = self.t / "m.qmd"; self.ms.write_text(manuscript())
        self.norms = jn.norms_path(self.t, JOURNAL); self.norms.parent.mkdir(parents=True); self.norms.write_text(norms_text())
    def tearDown(self): shutil.rmtree(self.t)
    def approve(self, model="p1"):
        tok.issue(self.t, "exemplars", None, jn.exemplars_hash(KEYS))
        rc, out = run("norms", "approve-exemplars", root=self.t); self.assertEqual(rc, 0, out)
        if model:
            tok.issue(self.t, "model", model, None)
            rc, out = run("norms", "approve-model", model, root=self.t); self.assertEqual(rc, 0, out)
    def gate(self): return jn.gate(self.t)[0]
    def pred(self, t):
        return pl.evaluate({"type": t}, pl.Ctx(self.t, pl.load_reg(self.t), "writer"))

class TestGate(NormsCase):
    def test_approved_norms_pass(self):
        self.approve(); self.assertEqual(self.gate(), [])
        ok, desc = self.pred("journal-norms"); self.assertTrue(ok, desc)
    def test_no_target_journal(self):
        (self.t / "CLAUDE.md").write_text("manuscript: m.qmd\n")
        self.assertIn("target-journal", self.gate()[0]); self.assertFalse(self.pred("journal-norms")[0])
    def test_no_norms_file(self):
        self.norms.unlink(); self.assertIn("/write norms", self.gate()[0])
    def test_unapproved_list_fails(self):
        self.assertTrue(any("has not approved the exemplar list" in p for p in self.gate()))
    def test_seven_exemplars_fail(self):
        self.norms.write_text(norms_text(KEYS[:7]))
        tok.issue(self.t, "exemplars", None, jn.exemplars_hash(KEYS[:7]))
        rc, out = run("norms", "approve-exemplars", root=self.t); self.assertEqual(rc, 1); self.assertIn("8 are required", out)
        self.assertTrue(any("7 paper(s); 8 are required" in p for p in self.gate()))
    def test_partial_read_fails(self):
        self.norms.write_text(norms_text(depth="partial: literature review skimmed")); self.approve()
        self.assertTrue(any("not read to the end" in p and "p1" in p for p in self.gate()))
    def test_list_changed_after_approval_fails(self):
        self.approve()
        self.norms.write_text(norms_text().replace("| p8 |", "| q8 |").replace(" p8 |", " q8 |"))
        self.assertTrue(any("changed after the author approved" in p for p in self.gate()))
    def test_model_paper_required_and_in_list(self):
        self.approve(model=None); self.assertTrue(any("no model paper approved" in p for p in self.gate()))
        tok.issue(self.t, "model", "zz", None)
        rc, out = run("norms", "approve-model", "zz", root=self.t); self.assertEqual(rc, 1); self.assertIn("not in the Exemplars table", out)
    def test_approval_needs_the_authors_token(self):
        rc, out = run("norms", "approve-exemplars", root=self.t); self.assertEqual(rc, 1); self.assertIn("no author token", out)
        tok.issue(self.t, "exemplars", None, jn.exemplars_hash(KEYS[:7]))
        rc, out = run("norms", "approve-exemplars", root=self.t); self.assertEqual(rc, 1); self.assertIn("different exemplar list", out)
        tok.issue(self.t, "model", "p2", None)
        rc, out = run("norms", "approve-model", "p3", root=self.t); self.assertEqual(rc, 1)
    def test_typed_ranges_are_not_measures(self):
        self.approve(); self.norms.write_text(norms_text().replace("| 21 | 44 |", "| 21-44 | 44 |"))
        self.assertTrue(any("neither a number nor n/a" in p for p in self.gate()))
    def test_old_norms_warn_only(self):
        self.norms.write_text(norms_text(measured="2024-01-01")); self.approve()
        probs, warns = jn.gate(self.t); self.assertEqual(probs, []); self.assertIn("over 12 months", warns[0])
    def test_ranges_are_computed_from_cells(self):
        r = jn.ranges(jn.parse(norms_text()))
        self.assertEqual(r["total_pages"], (21.0, 34.0, 44.0, 7)); self.assertEqual(r["appendix_pages"][2], 8.0)

class TestFormCheck(NormsCase):
    def form(self):
        lines, rc = jfc.check(self.t, self.ms); return rc, "\n".join(lines)
    def test_regression_91_pages_58_appendix_fails(self):
        self.ms.write_text(manuscript(hypotheses=True, apx_tbls=40, intro_r=6))
        pages = [[f"Body page {i}"] for i in range(1, 34)]
        pages[20] = ["5 Robustness", "text"]                                      # a body section of the same name
        pages += [["Appendix A: Robustness", "text"]] + [[f"Appendix page {i}"] for i in range(57)]
        make_pdf(self.t / "m.pdf", pages)
        rc, out = self.form(); self.assertEqual(rc, 1, out)
        self.assertIn("FAIL total_pages: 91", out); self.assertIn("FAIL appendix_pages: 58", out)
        self.assertIn("FAIL appendix_exhibits: 40", out)
        self.assertIn("WARN results-before-hypotheses: the introduction states 6 number(s)", out)
        ok, desc = self.pred("journal-form"); self.assertFalse(ok); self.assertIn("FAIL", desc)
    def test_a_draft_inside_the_norms_passes(self):
        make_pdf(self.t / "m.pdf", [[f"p {i}"] for i in range(1, 28)] + [["Appendix A: Robustness"], ["x"], ["y"]])
        rc, out = self.form(); self.assertEqual(rc, 0, out)
        for m in jn.MEASURES: self.assertIn(f"PASS {m}", out)
        self.assertIn("PASS section-order", out); self.assertTrue(self.pred("journal-form")[0])
    def test_outside_the_range_warns_and_far_outside_fails(self):
        self.ms.write_text(manuscript(abstract_words=250)); make_pdf(self.t / "m.pdf", [["x"]] * 30)
        self.assertIn("WARN abstract_words: 250", self.form()[1])
        self.ms.write_text(manuscript(abstract_words=400)); self.assertIn("FAIL abstract_words: 400", self.form()[1])
    def test_section_order_against_the_journal(self):
        self.ms.write_text(manuscript(order=["Introduction", "Data", "Literature Review", "Results", "Conclusion"]))
        self.assertIn("WARN section-order: data before literature", self.form()[1])
    def test_no_pdf_fails_when_the_yaml_declares_pdf(self):
        rc, out = self.form(); self.assertEqual(rc, 1); self.assertIn("FAIL total_pages: not measured — no m.pdf", out)
        self.ms.write_text(manuscript().replace("  pdf: default", "  docx: default"))
        rc, out = self.form(); self.assertIn("WARN total_pages: not measured", out)
    def test_numbers_and_words(self):
        self.assertEqual(jfc.numbers("In 2019 prices rose 4.5% (`r rc_pct(x)`) see @tbl-a and [@smith2020]."), 2)
        self.assertEqual(jfc.words("We find `r rc_num(b)` more -- <x>."), 5)
    def test_guards_back_matter_and_a_body_abstract(self):
        self.assertEqual(jfc.numbers('Up `r rc_num(b)`.`r local({stopifnot(b > 0); ""})`'), 1)
        self.assertEqual(jfc.words('Up `r local({stopifnot(b > 0); ""})` now.'), 2)
        text = "---\ntitle: T\n---\n\n**Abstract**\n\nOne two three.\n\n# Introduction\n\nx\n\n# Data Availability Statement\n\ny\n"
        self.assertEqual(jfc.words(jfc.body_abstract(text)), 3)
        self.assertEqual([s[0] for s in jfc.sections(text)[0]], ["introduction", None])
    def test_no_norms_fails(self):
        self.norms.unlink(); rc, out = self.form(); self.assertEqual(rc, 1); self.assertIn("FAIL norms", out)

class TestApprovalGrammar(unittest.TestCase):
    def test_chat_lines(self):
        self.assertEqual(tok.approval("approve exemplars"), ("exemplars", None))
        self.assertEqual(tok.approval("Approve model paper: bian2023."), ("model", "bian2023"))
        self.assertIsNone(tok.approval("approve exemplars\napprove model paper: x"))
        self.assertIsNone(tok.approval("approve model paper:"))
    def test_dialog_answers(self):
        self.assertEqual(tok.dialog_approval("Approve exemplars"), ("exemplars", None))
        self.assertEqual(tok.dialog_approval("Model paper: bian2023"), ("model", "bian2023"))
        self.assertIsNone(tok.dialog_approval("Change the list"))

class TestHooks(ProjectCase):
    HOOK = ROOT / "hooks" / "design-token.py"; GUARD = ROOT / "hooks" / "design-guard.py"
    def setUp(self):
        super().setUp()
        (self.proj / "CLAUDE.md").write_text(f"# P\n\nmanuscript: manuscript_p.qmd\ntarget-journal: {JOURNAL}\n")
        p = jn.norms_path(self.proj, JOURNAL); p.parent.mkdir(parents=True); p.write_text(norms_text())
    def token(self):
        f = self.proj / tok.TOKEN_REL; return json.loads(f.read_text()) if f.exists() else None
    def test_approve_exemplars_binds_the_list(self):
        out = self.run_hook(self.HOOK, {"hook_event_name": "UserPromptSubmit", "prompt": "approve exemplars"})
        t = self.token(); self.assertEqual((t["op"], t["design_hash"]), ("exemplars", jn.exemplars_hash(KEYS)))
        self.assertIn("norms approve-exemplars", out)
    def test_exemplars_with_a_bad_list_issue_nothing(self):
        jn.norms_path(self.proj, JOURNAL).write_text(norms_text(KEYS[:5]))
        out = self.run_hook(self.HOOK, {"hook_event_name": "UserPromptSubmit", "prompt": "approve exemplars"})
        self.assertIsNone(self.token()); self.assertIn("issued no token", out)
    def test_model_paper_line(self):
        self.run_hook(self.HOOK, {"hook_event_name": "UserPromptSubmit", "prompt": "approve model paper: p3"})
        self.assertEqual((self.token()["op"], self.token()["reason"]), ("model", "p3"))
    def test_guard_protects_the_approval_record(self):
        f = str(self.proj / "quality_reports" / "journal_norms_approval.json")
        self.assertTrue(self.denied(self.run_hook(self.GUARD, {"hook_event_name": "PreToolUse", "tool_name": "Write",
                                                                "tool_input": {"file_path": f, "content": "{}"}})))
        self.assertTrue(self.denied(self.run_hook(self.GUARD, {"hook_event_name": "PreToolUse", "tool_name": "Bash",
                                                                "tool_input": {"command": f"echo '{{}}' > {f}"}})))
        self.assertFalse(self.denied(self.run_hook(self.GUARD, {"hook_event_name": "PreToolUse", "tool_name": "Bash",
                                                                 "tool_input": {"command": f"cat {f}"}})))

if __name__ == "__main__":
    unittest.main()
