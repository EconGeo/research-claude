"""Author ruling 2026-12-11: model-specification findings are fixed or kept by the author, never
disclosed away; open ones are shown at session start and block commits after 7 days; a decision that
changes a model updates the strategy memo in the same commit (core rules 17 and 18)."""
import datetime as dt, json, os, pathlib, subprocess, sys, unittest
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests")); sys.path.insert(0, str(ROOT / "scripts"))
from test_pipeline import run
from test_commit_check import CommitCase, MS, CHUNK_OLD, CHUNK_NEW, git
import author_token as tok
import findings_ledger as fl
import pipeline

HOOK = ROOT / "hooks" / "open-spec-findings.py"
TOKEN_HOOK = ROOT / "hooks" / "design-token.py"
WORDS = "keep it: the July month is the author's chosen reference"


class SpecCase(CommitCase):
    def add(self, kind="spec", model="M9", creator="coder", finding="M9 measures its post mean against July 2024 alone"):
        rc, out = run("ledger", "add", "--creator", creator, "--report", "r.md", "--location", "estimate-main",
                      "--kind", kind, "--model", model, "--finding", finding, root=self.t)
        self.assertEqual(rc, 0, out); return out.strip().split()[-1]
    def ledger(self, *a): return run("ledger", *a, root=self.t)
    def rows(self): return {r["id"]: r for r in fl.rows(self.t / fl.LEDGER_REL)}
    def keep_token(self, fid, words=WORDS):   # stands in for hooks/design-token.py on `approve keep: F-001: <words>`
        tok.issue(self.t, "keep", f"{fid}: {words}", None)
    def age(self, fid, days):
        p = self.t / fl.LEDGER_REL
        old = (dt.date.today() - dt.timedelta(days=days)).isoformat()
        lines = p.read_text().split("\n")
        p.write_text("\n".join(l.replace(f"| {fid} | {dt.date.today().isoformat()} |", f"| {fid} | {old} |") for l in lines))
    def model_commit(self, msg="fix the model"):
        self.edit(CHUNK_OLD, CHUNK_NEW); self.stage(MS); self.receipt()
        git(self.t, "commit", "-qm", msg, "--no-verify"); return git(self.t, "rev-parse", "HEAD").stdout.strip()
    def prose_commit(self):
        self.prose("A sentence that discloses the choice."); self.stage(MS)
        git(self.t, "commit", "-qm", "disclose", "--no-verify"); return git(self.t, "rev-parse", "HEAD").stdout.strip()


class TestKinds(SpecCase):
    def test_add_requires_a_kind(self):
        rc, out = self.ledger("add", "--creator", "coder", "--report", "r.md", "--location", "x", "--finding", "y")
        self.assertEqual(rc, 2, out); self.assertIn("requires --kind spec|text", out)
        rc, out = self.ledger("add", "--creator", "coder", "--report", "r.md", "--location", "x", "--kind", "wording", "--finding", "y")
        self.assertEqual(rc, 2, out)

    def test_kind_and_model_are_recorded(self):
        fid = self.add(); r = self.rows()[fid]
        self.assertEqual((r["kind"], r["model"]), ("spec", "M9"))
        self.assertIn("| kind | model |", (self.t / fl.LEDGER_REL).read_text())

    def test_legacy_rows_are_unclassified_not_text(self):
        p = self.t / fl.LEDGER_REL; p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("# Finding ledger\n\n| id | created | creator | report | location | finding | status | guard |\n"
                     "|---|---|---|---|---|---|---|---|\n"
                     f"| F-001 | {dt.date.today().isoformat()} | coder | r.md | est | legacy finding | open |  |\n")
        self.assertEqual(self.rows()["F-001"]["kind"], "")
        rc, out = self.ledger("show", "--open"); self.assertIn("UNCLASSIFIED", out)
        rc, out = self.ledger("close", "F-001", "--sha", "deadbeef")
        self.assertEqual(rc, 1, out); self.assertIn("unclassified", out)
        rc, out = self.ledger("decline", "F-001", "--by", "session", "--reason", "x")
        self.assertEqual(rc, 1, out); self.assertIn("unclassified", out)
        self.assertEqual(self.ledger("classify", "F-001", "spec")[0], 0)
        r = self.rows()["F-001"]; self.assertEqual(r["kind"], "spec")
        self.assertIn("kind | model", p.read_text())          # header upgraded on first write

    def test_a_kind_is_not_changed_once_set(self):
        fid = self.add()
        rc, out = self.ledger("classify", fid, "text"); self.assertEqual(rc, 1, out); self.assertIn("already spec", out)


class TestSpecClosure(SpecCase):
    def test_spec_row_is_never_declined(self):
        fid = self.add()
        rc, out = self.ledger("decline", fid, "--by", "session", "--reason", "disclosed in the note")
        self.assertEqual(rc, 1, out); self.assertIn("never declined", out); self.assertEqual(self.rows()[fid]["status"], "open")

    def test_spec_row_is_never_closed_pending(self):
        fid = self.add()
        rc, out = self.ledger("close", fid, "--pending"); self.assertEqual(rc, 2, out); self.assertIn("spec finding", out)

    def test_a_wording_commit_does_not_close_a_spec_row(self):
        fid = self.add(); sha = self.prose_commit()
        rc, out = self.ledger("close", fid, "--sha", sha)
        self.assertEqual(rc, 1, out); self.assertIn("changes no R-chunk code", out); self.assertEqual(self.rows()[fid]["status"], "open")

    def test_a_commit_that_changes_the_model_closes_it(self):
        fid = self.add(); sha = self.model_commit()
        rc, out = self.ledger("close", fid, "--sha", sha, "--guard", "rc_assert_windows in estimate-main")
        self.assertEqual(rc, 0, out); self.assertEqual(self.rows()[fid]["status"], "closed " + sha[:7])

    def test_an_exploration_finding_closes_by_a_commit_to_that_explorations_code(self):
        d = self.t / "explorations" / "m10"; d.mkdir(parents=True); (d / "03.R").write_text("x <- 1\n")
        git(self.t, "add", "-A"); git(self.t, "commit", "-qm", "e", "--no-verify")
        rc, out = self.ledger("add", "--creator", "coder", "--report", "r.md", "--location", "explorations/m10/03.R 7-13",
                              "--kind", "spec", "--finding", "no reduction check", root=self.t) if False else run(
            "ledger", "add", "--creator", "coder", "--report", "r.md", "--location", "explorations/m10/03.R 7-13", "--kind", "spec",
            "--finding", "no reduction check", root=self.t)
        fid = out.strip().split()[-1]
        sha = self.prose_commit()
        self.assertEqual(self.ledger("close", fid, "--sha", sha)[0], 1)          # prose commit: not that code
        (d / "03.R").write_text("x <- 2\n"); git(self.t, "add", "-A"); git(self.t, "commit", "-qm", "fix", "--no-verify")
        sha = git(self.t, "rev-parse", "HEAD").stdout.strip()
        rc, out = self.ledger("close", fid, "--sha", sha); self.assertEqual(rc, 0, out)

    def test_close_by_chunk_needs_the_chunk_to_have_changed_since_the_finding(self):
        fid = self.add()
        rc, out = self.ledger("close", fid, "--chunk", "estimate-main")
        self.assertEqual(rc, 1, out); self.assertIn("unchanged", out)
        rc, out = self.ledger("close", fid, "--chunk", "no-such-chunk"); self.assertEqual(rc, 1, out)
        self.model_commit()
        rc, out = self.ledger("close", fid, "--chunk", "estimate-main")
        self.assertEqual(rc, 0, out); self.assertEqual(self.rows()[fid]["status"], "fixed chunk estimate-main")

    def test_close_needs_exactly_one_of_sha_or_chunk(self):
        fid = self.add(); rc, out = self.ledger("close", fid); self.assertEqual(rc, 2, out)

    def test_text_row_still_closes_by_a_wording_commit(self):
        fid = self.add(kind="text"); sha = self.prose_commit()
        self.assertEqual(self.ledger("close", fid, "--sha", sha)[0], 0)


class TestKeep(SpecCase):
    def test_keep_needs_the_authors_token(self):
        fid = self.add(); rc, out = self.ledger("keep", fid)
        self.assertEqual(rc, 1, out); self.assertIn("refused", out); self.assertEqual(self.rows()[fid]["status"], "open")

    def test_keep_records_the_authors_words_verbatim_and_spends_the_token(self):
        fid = self.add(); self.keep_token(fid)
        rc, out = self.ledger("keep", fid); self.assertEqual(rc, 0, out)
        self.assertEqual(self.rows()[fid]["status"], "kept: " + WORDS)
        rr = fl.rows(self.t / fl.RULINGS_REL)[-1]; self.assertEqual((rr["by"], rr["reason"]), ("author", WORDS))
        self.assertIsNotNone(json.loads((self.t / tok.TOKEN_REL).read_text())["used_at"])
        rc, out = self.ledger("keep", fid); self.assertEqual(rc, 1, out)     # already closed

    def test_a_token_for_another_finding_is_refused(self):
        a, b = self.add(), self.add(model="M1")
        self.keep_token(a); rc, out = self.ledger("keep", b)
        self.assertEqual(rc, 1, out); self.assertIn(f"kept {a}, not {b}", out)

    def test_an_expired_token_is_refused(self):
        fid = self.add(); tok.issue(self.t, "keep", f"{fid}: {WORDS}", None, now=dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=40))
        rc, out = self.ledger("keep", fid); self.assertEqual(rc, 1, out); self.assertIn("expired", out)

    def test_a_sign_token_does_not_keep(self):
        fid = self.add(); tok.issue(self.t, "sign", None, "h")
        rc, out = self.ledger("keep", fid); self.assertEqual(rc, 1, out)

    def test_only_a_spec_row_is_kept(self):
        fid = self.add(kind="text"); self.keep_token(fid)
        rc, out = self.ledger("keep", fid); self.assertEqual(rc, 1, out); self.assertIn("not a spec finding", out)


class TestApprovalLine(unittest.TestCase):
    def test_grammar(self):
        self.assertEqual(tok.approval("approve keep: F-012: the author's words."), ("keep", "F-012: the author's words"))
        self.assertEqual(tok.approval("Yes.\n Approve Keep: f-3: ok to keep\n"), ("keep", "F-3: ok to keep"))
        for msg in ("approve keep: F-012", "approve keep: F-012:", "approve keep: all", "> approve keep: F-1: x",
                    "```\napprove keep: F-1: x\n```", "approve keep: F-1: x\napprove keep: F-2: y", "please approve keep: F-1: x"):
            self.assertIsNone(tok.approval(msg), msg)

    def test_the_hook_issues_a_keep_token(self):
        import tempfile, shutil
        root = pathlib.Path(tempfile.mkdtemp())
        try:
            (root / "CLAUDE.md").write_text("manuscript: m.qmd\n")
            p = subprocess.run([sys.executable, str(TOKEN_HOOK)], input=json.dumps({"prompt": "approve keep: F-004: keep the July baseline"}),
                               capture_output=True, text=True, env=dict(os.environ, CLAUDE_PROJECT_DIR=str(root)))
            self.assertEqual(p.returncode, 0, p.stderr); self.assertIn("kept finding F-004", p.stdout)
            t = json.loads((root / tok.TOKEN_REL).read_text())
            self.assertEqual((t["op"], t["reason"]), ("keep", "F-004: keep the July baseline"))
        finally: shutil.rmtree(root)

    def test_a_nested_claude_cannot_submit_a_keep_line(self):
        sys.path.insert(0, str(ROOT / "tests"))
        from test_guard_hooks import ProjectCase
        case = ProjectCase("run_hook"); case.setUp()
        try:
            out = case.run_hook(ROOT / "hooks" / "design-guard.py", {"hook_event_name": "PreToolUse", "tool_name": "Bash",
                                "tool_input": {"command": 'claude -p "approve keep: F-001: fine"'}})
            self.assertTrue(case.denied(out))
        finally: case.tearDown()


class TestCommitBlock(SpecCase):
    def setUp(self):
        super().setUp(); self.sign_committed = None

    def test_a_spec_finding_older_than_seven_days_blocks_a_commit(self):
        fid = self.add(); self.age(fid, 8)
        (self.t / "README.md").write_text("x\n"); self.stage("README.md")
        rc, out = self.cc(); self.assertEqual(rc, 1, out)
        self.assertIn(fid, out); self.assertIn("older than 7 days", out); self.assertIn("approve keep", out)

    def test_seven_days_still_passes_and_text_rows_never_block(self):
        fid = self.add(); self.age(fid, 7); tid = self.add(kind="text"); self.age(tid, 30)
        (self.t / "README.md").write_text("x\n"); self.stage("README.md")
        rc, out = self.cc(); self.assertEqual(rc, 0, out)

    def test_the_commit_that_changes_the_model_passes_with_a_warning(self):
        fid = self.add(); self.age(fid, 20)
        self.edit(CHUNK_OLD, CHUNK_NEW); self.stage(MS); self.receipt()
        rc, out = self.cc(); self.assertEqual(rc, 0, out); self.assertIn("this commit changes model chunks", out)

    def test_a_prose_commit_does_not_get_the_exemption(self):
        fid = self.add(); self.age(fid, 20); self.prose(); self.stage(MS)
        rc, out = self.cc(); self.assertEqual(rc, 1, out); self.assertIn(fid, out)

    def test_a_kept_or_fixed_row_stops_blocking(self):
        fid = self.add(); self.age(fid, 20); self.keep_token(fid); self.assertEqual(self.ledger("keep", fid)[0], 0)
        (self.t / "README.md").write_text("x\n"); self.stage("README.md")
        rc, out = self.cc(); self.assertEqual(rc, 0, out)

    def test_unclassified_rows_are_listed_and_do_not_block(self):
        p = self.t / fl.LEDGER_REL; p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("# Finding ledger\n\n| id | created | creator | report | location | finding | status | guard |\n|---|---|---|---|---|---|---|---|\n"
                     "| F-001 | 2026-01-01 | coder | r.md | est | legacy | open |  |\n")
        (self.t / "README.md").write_text("x\n"); self.stage("README.md")
        rc, out = self.cc(); self.assertEqual(rc, 0, out); self.assertIn("classify these", out); self.assertIn("F-001", out)


class TestMemoGate(SpecCase):
    with_memo = False

    def test_a_model_change_without_a_memo_fails(self):
        self.edit(CHUNK_OLD, CHUNK_NEW); self.stage(MS); self.receipt()
        rc, out = self.cc(); self.assertEqual(rc, 1, out)
        self.assertIn("no strategy memo is staged", out); self.assertIn("quality_reports/strategy/", out)

    def test_a_memo_in_the_same_commit_passes(self):
        self.edit(CHUNK_OLD, CHUNK_NEW); self.stage(MS); self.receipt(); self.memo()
        rc, out = self.cc(); self.assertEqual(rc, 0, out)

    def test_a_memo_amendment_file_counts(self):
        self.edit(CHUNK_OLD, CHUNK_NEW); self.stage(MS); self.receipt()
        d = self.t / "quality_reports" / "memo_amendments"; d.mkdir(parents=True)
        (d / "2026-12-11_M9.md").write_text("Amendment: M9 uses the main model's two comparisons.\n"); self.stage(str(d / "2026-12-11_M9.md"))
        rc, out = self.cc(); self.assertEqual(rc, 0, out)

    def test_a_build_chunk_or_prose_change_needs_no_memo(self):
        self.edit(BUILD_OLD, BUILD_NEW); self.prose(); self.stage(MS)
        rc, out = self.cc(); self.assertEqual(rc, 0, out)

    def test_the_prefixes_are_configurable_per_paper(self):
        # est-/perm-/boot-/size-/spec- are model chunks by default; a paper can say otherwise
        text = self.ms().read_text().replace("#| label: estimate-main", "#| label: est-main")
        self.ms().write_text(text); self.stage(MS); git(self.t, "commit", "-qm", "rename", "--no-verify")
        self.edit(CHUNK_OLD, CHUNK_NEW); self.stage(MS); self.receipt()
        rc, out = self.cc(); self.assertEqual(rc, 1, out); self.assertIn("est-", out)
        (self.t / "CLAUDE.md").write_text((self.t / "CLAUDE.md").read_text() + "\nmodel-chunk-prefixes: estimate-, robustness-\n")
        self.receipt()
        rc, out = self.cc(); self.assertEqual(rc, 0, out)

    def test_default_prefixes(self):
        self.assertEqual(pipeline.model_prefixes(self.t), pipeline.DEFAULT_MODEL_PREFIXES)
        for label in ("estimate-main", "robustness-x", "est-m9", "perm-m9", "boot-m9", "size-m7", "spec-m1"):
            self.assertTrue(pipeline.model_label_re(self.t).match(label), label)
        for label in ("build-panel", "tbl-main", "fig-x", "setup"):
            self.assertFalse(pipeline.model_label_re(self.t).match(label), label)


BUILD_OLD = "n_years <- n_distinct(panel$year)"
BUILD_NEW = "n_years <- n_distinct(panel$year) + 0L"


class TestSessionStartHook(SpecCase):
    def hook(self):
        p = subprocess.run([sys.executable, str(HOOK)], capture_output=True, text=True, env=dict(os.environ, CLAUDE_PROJECT_DIR=str(self.t)))
        self.assertEqual(p.returncode, 0, p.stderr); return p.stdout

    def test_silent_without_a_ledger_or_without_findings(self):
        self.assertEqual(self.hook(), "")
        self.add(kind="text"); self.assertEqual(self.hook(), "")

    def test_lists_each_open_spec_finding_in_plain_words(self):
        a = self.add(); b = self.add(model="M10", finding="M10 pools announcement months"); self.age(b, 9)
        out = json.loads(self.hook())["systemMessage"]
        self.assertIn(f"{a}, open 0 days; model M9", out); self.assertIn(f"{b}, open 9 days — OVERDUE", out)
        self.assertIn("model M10: M10 pools announcement months", out); self.assertIn("fix-or-keep question", out)

    def test_a_closed_row_drops_off_and_legacy_rows_are_named(self):
        a = self.add(); self.keep_token(a); self.ledger("keep", a)
        p = self.t / fl.LEDGER_REL
        p.write_text(p.read_text().rstrip("\n") + "\n| F-009 | 2026-01-01 | coder | r.md | est | legacy | open |  |  |  |\n")
        out = json.loads(self.hook())["systemMessage"]
        self.assertNotIn(a + ",", out); self.assertIn("Classify these findings", out); self.assertIn("F-009", out)


if __name__ == "__main__":
    unittest.main()
