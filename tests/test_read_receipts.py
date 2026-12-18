# tests/test_read_receipts.py — critics read the whole paper (plan 2026-12-18, item E).
# The read is recorded by hooks/read-gate.py from the PostToolUse payload (shape tested live on
# 2026-12-18: agent_id, agent_type, tool_input.pages, tool_response.file.count/startLine/numLines)
# and checked by `pipeline.py state record-score`.
import json, os, pathlib, shutil, subprocess, sys, tempfile, time, unittest
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests")); sys.path.insert(0, str(ROOT / "scripts"))
from test_pipeline import run
import read_receipts as rr

MS = """---
title: "T"
format: pdf
---

# Introduction

Intro text.

```{r}
# not a heading
x <- 1
```

# Data

Data text.

# Results

Results text.

# References
"""

def make_pdf(path, pages):
    objs = ["<< /Type /Catalog /Pages 2 0 R >>",
            "<< /Type /Pages /Kids [" + " ".join(f"{3 + i * 2} 0 R" for i in range(pages)) + f"] /Count {pages} >>"]
    for i in range(pages):
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 200] /Contents {4 + i * 2} 0 R "
                    f"/Resources << /Font << /F1 {3 + pages * 2} 0 R >> >> >>")
        st = f"BT /F1 24 Tf 40 100 Td (Page {i + 1}) Tj ET"
        objs.append(f"<< /Length {len(st)} >>\nstream\n{st}\nendstream")
    objs.append("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    out = "%PDF-1.4\n"; offs = []
    for n, o in enumerate(objs, 1):
        offs.append(len(out)); out += f"{n} 0 obj\n{o}\nendobj\n"
    x = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n" + "".join(f"{o:010d} 00000 n \n" for o in offs)
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{x}\n%%EOF\n"
    pathlib.Path(path).write_text(out)

RECORD = "# writer-critic report\n\n## Reading record\n\n" + "".join(
    f"### {h}\n\n" + ("The section argues a point and rests on numbers; " * 6) + "\n\n" for h in ("Introduction", "Data", "Results")) \
    + "## Findings\n\nNone.\n"

@unittest.skipUnless(shutil.which("pdfinfo"), "pdfinfo (poppler) not installed")
class ReadCase(unittest.TestCase):
    def setUp(self):
        self.t = pathlib.Path(tempfile.mkdtemp()).resolve()
        (self.t / "CLAUDE.md").write_text("manuscript: m.qmd\n")
        (self.t / "rules").mkdir(); shutil.copy(ROOT / "rules" / "registry.yaml", self.t / "rules" / "registry.yaml")
        self.ms = self.t / "m.qmd"; self.ms.write_text(MS)
        self.pdf = self.t / "m.pdf"; make_pdf(self.pdf, 60); later = time.time() + 5; os.utime(self.pdf, (later, later))
        (self.t / "r.md").write_text(RECORD)
        self.assertEqual(run("state", "init", root=self.t, seed_read=False)[0], 0)
    def tearDown(self): shutil.rmtree(self.t)
    def hook(self, file, agent_type="writer-critic", agent_id="a1", pages=None, offset=None, limit=None, count=None, resp=None):
        ti = {"file_path": str(file)}
        if pages: ti["pages"] = pages
        if offset: ti["offset"] = offset
        if limit: ti["limit"] = limit
        payload = {"hook_event_name": "PostToolUse", "tool_name": "Read", "session_id": "s", "cwd": str(self.t),
                   "tool_input": ti, "tool_response": resp or {"type": "parts", "file": {"filePath": str(file), "count": count or 0}}}
        if agent_type: payload.update(agent_type=agent_type, agent_id=agent_id)
        p = subprocess.run([sys.executable, str(ROOT / "hooks" / "read-gate.py")], input=json.dumps(payload),
                           capture_output=True, text=True, env={**os.environ, "CLAUDE_PROJECT_DIR": str(self.t)})
        self.assertEqual(p.returncode, 0, p.stderr)
    def read_all(self, agent_id="a1", upto=60, start=1):
        for lo in range(start, upto + 1, 20):
            self.hook(self.pdf, agent_id=agent_id, pages=f"{lo}-{min(lo + 19, upto)}")
    def score(self, comp="manuscript", critic="writer-critic", report="r.md", *extra):
        return run("state", "record-score", comp, "90", "--critic", critic, "--report", report, *extra, root=self.t, seed_read=False)

class TestRecording(ReadCase):
    def test_a_critics_pdf_read_is_recorded_with_its_pages(self):
        self.hook(self.pdf, pages="1-20")
        rec = json.loads((self.t / "quality_reports/reads/writer-critic/a1.json").read_text())
        ev = next(iter(rec["files"]["m.pdf"].values()))["events"][0]
        self.assertEqual(ev["pages"], list(range(1, 21)))
    def test_main_session_and_non_reader_reads_are_not_recorded(self):
        self.hook(self.pdf, agent_type=None, pages="1-20"); self.hook(self.pdf, agent_type="writer", pages="1-20")
        self.assertFalse((self.t / "quality_reports" / "reads").exists())
    def test_text_read_records_its_line_range(self):
        self.hook(self.ms, resp={"type": "text", "file": {"startLine": 5, "numLines": 10, "totalLines": 30}})
        rec = json.loads((self.t / "quality_reports/reads/writer-critic/a1.json").read_text())
        self.assertEqual(next(iter(rec["files"]["m.qmd"].values()))["events"][0]["lines"], [5, 14])

class TestRecordScore(ReadCase):
    def test_full_read_in_order_with_a_reading_record_is_recorded(self):
        self.read_all()
        rc, out = self.score(); self.assertEqual(rc, 0, out)
        receipt = json.loads((self.t / "quality_reports/receipts.jsonl").read_text().splitlines()[-1])
        self.assertEqual(receipt["read"][0]["read"], 60)
    def test_reading_pages_1_to_20_of_60_is_refused(self):
        self.hook(self.pdf, pages="1-20")
        rc, out = self.score(); self.assertEqual(rc, 1); self.assertIn("has not read pages 21–60 of m.pdf", out)
    def test_a_continuation_run_completes_the_read(self):
        self.hook(self.pdf, agent_id="a1", pages="1-20")
        self.read_all(agent_id="a2", start=21)
        rc, out = self.score(); self.assertEqual(rc, 0, out)
    def test_another_agents_read_does_not_count(self):
        for lo in range(1, 61, 20): self.hook(self.pdf, agent_type="methods-referee", pages=f"{lo}-{lo + 19}")
        rc, out = self.score(); self.assertEqual(rc, 1); self.assertIn("writer-critic has not read pages 1–60", out)
    def test_a_read_of_an_earlier_render_is_refused(self):
        self.read_all(); make_pdf(self.pdf, 60)
        self.pdf.write_text(self.pdf.read_text().replace("(Page 7)", "(Page 7 changed)"))
        later = time.time() + 10; os.utime(self.pdf, (later, later))
        rc, out = self.score(); self.assertEqual(rc, 1); self.assertIn("current version", out)
    def test_a_stale_render_is_refused(self):
        self.read_all(); later = time.time() + 20; os.utime(self.ms, (later, later))
        rc, out = self.score(); self.assertEqual(rc, 1); self.assertIn("render first", out)
    def test_reading_out_of_order_is_refused(self):
        self.hook(self.pdf, pages="41-60")
        rec_path = self.t / "quality_reports/reads/writer-critic/a1.json"
        rec = json.loads(rec_path.read_text()); evs = next(iter(rec["files"]["m.pdf"].values()))["events"]
        evs[0]["at"] = "2000-01-01T00:00:00.000+00:00"; rec_path.write_text(json.dumps(rec))   # read well before the rest
        self.read_all(upto=40)
        rc, out = self.score(); self.assertEqual(rc, 1); self.assertIn("out of order", out)
    def test_a_report_without_a_reading_record_is_refused(self):
        self.read_all(); (self.t / "r.md").write_text("# report\n\n## Findings\n\nAll fine.\n")
        rc, out = self.score(); self.assertEqual(rc, 1); self.assertIn("no `Reading record` section", out)
    def test_a_reading_record_that_skips_a_section_is_refused(self):
        self.read_all(); (self.t / "r.md").write_text(RECORD.replace("### Data", "### Other"))
        rc, out = self.score(); self.assertEqual(rc, 1); self.assertIn("no entry for section “Data”", out)
    def test_a_one_line_reading_record_entry_is_refused(self):
        self.read_all()
        (self.t / "r.md").write_text("## Reading record\n\n### Introduction\n\nFine.\n\n### Data\n\nFine.\n\n### Results\n\nFine.\n")
        rc, out = self.score(); self.assertEqual(rc, 1); self.assertIn("at least 25 words", out)
    def test_not_scored_or_searched_not_read_is_refused(self):
        self.read_all()
        for words in ("Render: NOT SCORED (no log)", "The appendix was searched, not read."):
            with self.subTest(words=words):
                (self.t / "r.md").write_text(RECORD + words + "\n")
                rc, out = self.score(); self.assertEqual(rc, 1); self.assertIn("plan A6", out)
    def test_each_score_needs_a_new_read(self):
        self.read_all(); self.assertEqual(self.score()[0], 0)
        rc, out = self.score(); self.assertEqual(rc, 1); self.assertIn("since the previous score", out)
    def test_without_a_pdf_the_source_is_read_line_by_line(self):
        self.pdf.unlink(); n = rr.text_line_count(self.ms)
        self.hook(self.ms, resp={"type": "text", "file": {"startLine": 1, "numLines": n - 3, "totalLines": n}})
        rc, out = self.score(); self.assertEqual(rc, 1); self.assertIn(f"lines {n - 2}–{n} of m.qmd", out)
        self.hook(self.ms, resp={"type": "text", "file": {"startLine": n - 2, "numLines": 3, "totalLines": n}})
        rc, out = self.score(); self.assertEqual(rc, 0, out)
    def test_components_without_a_reader_are_not_gated(self):
        rc, out = self.score("literature", "lit-critic"); self.assertEqual(rc, 0, out)

if __name__ == "__main__":
    unittest.main()
