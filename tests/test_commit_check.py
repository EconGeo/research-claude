"""Task 12: `pipeline.py commit-check`, `render --cold`, and the git hooks that run them."""
import hashlib, json, os, pathlib, stat, subprocess, sys, unittest
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests")); sys.path.insert(0, str(ROOT / "scripts"))
from test_pipeline import FixtureCase, run
import pipeline

MS = "manuscript_fixture.qmd"
FP = "quality_reports/render_fingerprint.json"
CR = "quality_reports/cold_render.json"
CHUNK_OLD = "sampling_band      <- qnorm(0.975) * se_hat"        # in estimate-main: a model chunk
CHUNK_NEW = "sampling_band      <- qnorm(0.975) * se_hat + 0"
BUILD_OLD = "n_years <- n_distinct(panel$year)"                    # in build-panel: not a model chunk
BUILD_NEW = "n_years <- n_distinct(panel$year) + 0L"


def git(cwd, *a, check=True):
    p = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-C", str(cwd), *a],
                       capture_output=True, text=True)
    if check and p.returncode: raise AssertionError(p.stderr + p.stdout)
    return p


class CommitCase(FixtureCase):
    def setUp(self):
        super().setUp()
        git(self.t, "init", "-q", "-b", "main"); git(self.t, "add", "-A"); git(self.t, "commit", "-qm", "base")
        self.assertEqual(run("state", "init", root=self.t)[0], 0)

    with_memo = True      # a model-chunk edit stages a strategy memo with it (core rule 18), unless a test says otherwise
    def ms(self): return self.t / MS
    def memo(self, name="strategy_memo_2026-12-11_1200.md"):
        d = self.t / "quality_reports" / "strategy" / "fixture"; d.mkdir(parents=True, exist_ok=True)
        (d / name).write_text(f"# Strategy memo\n\nAmended for the edit made {name}.\n"); git(self.t, "add", str(d / name))
    def edit(self, old, new):
        self.ms().write_text(self.ms().read_text().replace(old, new))
        if self.with_memo and CHUNK_OLD in old + new + CHUNK_NEW and CHUNK_NEW in new: self.memo()
    def prose(self, sentence="A further plain sentence."): self.ms().write_text(self.ms().read_text() + "\n" + sentence + "\n")
    def stage(self, *p): git(self.t, "add", *p)
    def commit_plain(self, *p, msg="c"): git(self.t, "add", *p); git(self.t, "commit", "-qm", msg)
    def cc(self): return run("commit-check", root=self.t)
    def fp(self, h, data="d"):
        p = self.t / FP; p.parent.mkdir(exist_ok=True)
        p.write_text(json.dumps({"estimates_hash": h, "data_hash": data, "design_hash": "x", "models": {}}))
    def receipt(self, sha=None, old_format=False):
        if old_format:
            rec = {"manuscript_sha256": hashlib.sha256(self.ms().read_bytes()).hexdigest(), "at": "now"}
        else:
            rec = {"manuscript_sha256": hashlib.sha256(self.ms().read_bytes()).hexdigest(),
                   "chunk_sha256": sha or pipeline.chunk_sha256(self.ms().read_text()), "at": "now"}
        (self.t / CR).write_text(json.dumps(rec))
    def score(self, comp, critic):
        rc, out = run("state", "record-score", comp, "90", "--critic", critic, "--report", "r.md", root=self.t)
        self.assertEqual(rc, 0, out)
    def stale_setup(self):
        """manuscript scored under fingerprint A, fingerprint B committed."""
        self.fp("A"); self.commit_plain(FP); self.score("manuscript", "writer-critic")
        self.fp("B"); self.commit_plain(FP)


class TestCommitCheck(CommitCase):
    def test_no_claude_md(self):
        (self.t / "CLAUDE.md").unlink()
        self.assertEqual(self.cc()[0], 0)

    def test_nothing_relevant_staged(self):
        (self.t / "README.md").write_text("x\n"); self.stage("README.md")
        rc, out = self.cc(); self.assertEqual(rc, 0, out)

    def test_unrelated_staged_file_with_stale_manuscript_passes(self):
        self.stale_setup(); (self.t / "README.md").write_text("x\n"); self.stage("README.md")
        rc, out = self.cc(); self.assertEqual(rc, 0, out)

    def test_header_option_change_needs_cold_render(self):
        self.ms().write_text(self.ms().read_text().replace("```{r}\n#| label: estimate-main", "```{r, cache=FALSE}\n#| label: estimate-main", 1))
        self.stage(MS); rc, out = self.cc(); self.assertEqual(rc, 1); self.assertIn("cold render", out)

    def test_non_ascii_manuscript_name(self):
        new = self.t / "manuscrit_é.qmd"; new.write_text(self.ms().read_text()); self.ms().unlink()
        (self.t / "CLAUDE.md").write_text("manuscript: manuscrit_é.qmd\n")
        self.commit_plain("-A"); new.write_text(new.read_text() + "\nOne more plain sentence.\nSee @fig-nope.\n")
        self.stage("manuscrit_é.qmd"); rc, out = self.cc(); self.assertEqual(rc, 1, out)

    def test_build_chunk_change_needs_no_cold_render(self):
        # The cold render is for model chunks (estimate-*/robustness-*); a build-* edit is covered by
        # the fingerprint and the warm render.
        self.edit(BUILD_OLD, BUILD_NEW); self.stage(MS)
        rc, out = self.cc(); self.assertEqual(rc, 0, out); self.assertNotIn("cold render", out)
        self.edit(CHUNK_OLD, CHUNK_NEW); self.receipt(); self.edit(BUILD_NEW, BUILD_NEW + " + 0L"); self.stage(MS)
        rc, out = self.cc(); self.assertEqual(rc, 0, out)       # a build edit after the cold render keeps the receipt

    def test_prose_only_passes(self):
        self.prose(); self.stage(MS)
        rc, out = self.cc(); self.assertEqual(rc, 0, out)

    def test_chunk_change_needs_cold_render(self):
        self.edit(CHUNK_OLD, CHUNK_NEW); self.stage(MS)
        rc, out = self.cc(); self.assertEqual(rc, 1); self.assertIn("cold render", out)
        self.receipt("0" * 64)
        self.assertEqual(self.cc()[0], 1)                     # a receipt for other bytes does not count
        self.receipt()
        rc, out = self.cc(); self.assertEqual(rc, 0, out)

    def test_old_format_receipt_does_not_count(self):
        self.edit(CHUNK_OLD, CHUNK_NEW); self.stage(MS)
        self.receipt(old_format=True)
        rc, out = self.cc(); self.assertEqual(rc, 1, out); self.assertIn("cold render", out)

    def test_prose_edit_after_cold_render_still_passes(self):
        self.edit(CHUNK_OLD, CHUNK_NEW); self.receipt()
        self.prose("A sentence added after the cold render."); self.stage(MS)
        rc, out = self.cc(); self.assertEqual(rc, 0, out)

    def test_chunk_edit_after_cold_render_needs_another(self):
        self.edit(CHUNK_OLD, CHUNK_NEW); self.receipt()
        self.edit(CHUNK_NEW, CHUNK_NEW + " + 0L"); self.stage(MS)
        rc, out = self.cc(); self.assertEqual(rc, 1, out); self.assertIn("cold render", out)

    def unretrofit(self):
        """A paper not yet retrofitted: no lock, no fingerprint, no `design:` block in the manuscript."""
        import design_block as dsb
        for rel in (dsb.LOCK_REL, FP): (self.t / rel).unlink(missing_ok=True)
        text = self.ms().read_text(); lo, hi = dsb.design_span(text)
        lines = text.split("\n"); del lines[lo - 1:hi]; self.ms().write_text("\n".join(lines))
        self.commit_plain(MS, FP, msg="unretrofit")
        self.assertIn("NOT-RETROFITTED", run("design", "status", root=self.t)[1])

    def test_not_retrofitted_fails_and_names_the_fix(self):
        # Author ruling 2026-12-11 (supersedes 2026-09-28 for the design block).
        self.unretrofit(); self.prose(); self.stage(MS)
        rc, out = self.cc(); self.assertEqual(rc, 1, out)
        self.assertIn("design: NOT-RETROFITTED", out); self.assertIn("approve design sign", out)

    def test_not_retrofitted_chunk_change_needs_cold_render(self):
        self.unretrofit(); self.edit(CHUNK_OLD, CHUNK_NEW); self.stage(MS)
        rc, out = self.cc(); self.assertEqual(rc, 1, out); self.assertIn("cold render", out)

    def exempt(self):
        c = self.t / "CLAUDE.md"; c.write_text(c.read_text() + "design-exempt: begun before the pipeline\n")

    def test_design_exempt_passes_the_design_line(self):
        self.unretrofit(); self.exempt(); self.prose(); self.stage(MS)
        rc, out = self.cc(); self.assertEqual(rc, 0, out); self.assertNotIn("design:", out.split("WARN")[0])

    def test_design_exempt_still_needs_cold_render(self):
        self.unretrofit(); self.exempt(); self.edit(CHUNK_OLD, CHUNK_NEW); self.stage(MS)
        rc, out = self.cc(); self.assertEqual(rc, 1, out); self.assertIn("cold render", out)

    def test_design_exempt_prose_literal_still_fails(self):
        self.unretrofit(); self.exempt(); self.prose("The effect is 0.4372 percent."); self.stage(MS)
        rc, out = self.cc(); self.assertEqual(rc, 1, out); self.assertIn("commit-check: prose", out)

    def test_not_retrofitted_prose_literal_fails(self):
        self.unretrofit(); self.prose("The effect is 0.4372 percent."); self.stage(MS)
        rc, out = self.cc(); self.assertEqual(rc, 1, out)
        self.assertIn("commit-check: prose", out); self.assertNotIn("WARN (not retrofitted)", out)

    def test_not_retrofitted_structure_and_staging_still_gate(self):
        self.unretrofit(); self.prose("See @fig-nope.\n"); self.stage(MS)
        rc, out = self.cc(); self.assertEqual(rc, 1, out); self.assertIn("structure", out)

    def test_unsigned_design_blocks(self):
        # The fixture carries a design: block; FixtureCase signs it. Without the lock it is unsigned.
        (self.t / "quality_reports" / "design_lock.json").unlink()
        self.prose(); self.stage(MS)
        rc, out = self.cc(); self.assertEqual(rc, 1, out); self.assertIn("design: UNSIGNED", out)

    def test_typed_literal_in_prose(self):
        self.prose("The effect is 0.4372 percent."); self.stage(MS)
        rc, out = self.cc(); self.assertEqual(rc, 1); self.assertIn("prose", out)

    def test_stale_prose_only_blocks(self):
        self.stale_setup(); self.prose(); self.stage(MS)
        rc, out = self.cc(); self.assertEqual(rc, 1); self.assertIn("STALE", out)
        self.score("manuscript", "writer-critic")
        rc, out = self.cc(); self.assertEqual(rc, 0, out)

    def test_stale_reestimation_commit_warns(self):
        self.fp("A"); self.commit_plain(FP); self.score("manuscript", "writer-critic")
        self.edit(CHUNK_OLD, CHUNK_NEW); self.receipt(); self.fp("B"); self.stage(MS, FP)
        rc, out = self.cc(); self.assertEqual(rc, 0, out); self.assertIn("WARN re-estimation commit", out)

    def test_data_only_reestimation_warns(self):
        self.fp("A", "d1"); self.commit_plain(FP); self.score("manuscript", "writer-critic")
        self.fp("A", "d2"); self.stage(FP); self.prose(); self.stage(MS)
        rc, out = self.cc(); self.assertEqual(rc, 0, out)
        # estimates unchanged, so not stale: no warning needed, but the data change must register as re-estimation
        import importlib; sys.path.insert(0, str(ROOT / "scripts")); import pipeline
        self.assertTrue(pipeline.reestimation(self.t)[0])

    def test_data_only_with_stale_manuscript_warns(self):
        self.stale_setup(); self.fp("B", "d2"); self.stage(FP); self.prose(); self.stage(MS)
        rc, out = self.cc(); self.assertEqual(rc, 0, out); self.assertIn("WARN re-estimation commit", out)

    def test_stale_strategy_only_warns(self):
        self.fp("A"); self.commit_plain(FP); self.score("strategy", "strategist-critic")
        self.fp("B"); self.commit_plain(FP); self.score("manuscript", "writer-critic")
        self.prose(); self.stage(MS)
        rc, out = self.cc(); self.assertEqual(rc, 0, out); self.assertIn("WARN stale: strategy", out)

    def test_unstaged_fingerprint(self):
        self.fp("A"); self.commit_plain(FP)
        self.prose(); self.stage(MS); self.fp("B")
        rc, out = self.cc(); self.assertEqual(rc, 1)
        self.assertIn("stage quality_reports/render_fingerprint.json", out)

    def test_unstaged_manuscript_is_checked_on_the_staged_bytes(self):
        # `git add -p`: the staged hunk is clean, the unstaged working file is not — the commit passes.
        self.prose(); self.stage(MS); self.prose("The effect is 0.4372 percent.")
        rc, out = self.cc(); self.assertEqual(rc, 0, out)
        # and the other way round: a staged literal fails even when the working file is clean again
        self.prose("The gap is 0.9191 percent."); self.stage(MS)
        self.ms().write_text(self.ms().read_text().replace("The gap is 0.9191 percent.\n", ""))
        rc, out = self.cc(); self.assertEqual(rc, 1, out); self.assertIn("0.9191", out); self.assertNotIn(".commit-check-", out)
        self.assertFalse(list(self.t.glob(".commit-check-*")))

    def test_amendments_need_table_chunk(self):
        (self.t / "quality_reports" / "design_amendments.csv").write_text(
            "date,field,old,new,reason\n2026-01-01,cluster,a,b,why\n")
        self.commit_plain("quality_reports/design_amendments.csv")
        self.prose(); self.stage(MS)
        rc, out = self.cc(); self.assertEqual(rc, 1); self.assertIn("tbl-design-changes", out)
        self.ms().write_text(self.ms().read_text() + "\nSee @tbl-design-changes.\n\n```{r}\n#| label: tbl-design-changes\nx <- 1\n```\n")
        self.receipt(); self.stage(MS)
        rc, out = self.cc(); self.assertEqual(rc, 0, out)


class TestRenderCold(CommitCase):
    def test_cold_removes_cache_and_writes_receipt(self):
        bindir = self.t / "mockbin"; bindir.mkdir()
        q = bindir / "quarto"; q.write_text("#!/bin/sh\nexit 0\n"); q.chmod(0o755)
        cache = self.t / "manuscript_fixture_cache"; (cache / "html").mkdir(parents=True); (cache / "html" / "x").write_text("c")
        env = dict(os.environ, PATH=f"{bindir}:{os.environ['PATH']}")
        p = subprocess.run([sys.executable, str(ROOT / "scripts" / "pipeline.py"), "--root", str(self.t), "render", "--cold"],
                           capture_output=True, text=True, env=env)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertFalse(cache.exists())
        rec = json.loads((self.t / CR).read_text())
        self.assertEqual(rec["manuscript_sha256"], hashlib.sha256(self.ms().read_bytes()).hexdigest())
        self.assertEqual(rec["chunk_sha256"], pipeline.chunk_sha256(self.ms().read_text()))
        self.assertIn("at", rec)

    def test_cold_receipt_survives_prose_edit_not_chunk_edit(self):
        bindir = self.t / "mockbin"; bindir.mkdir()
        q = bindir / "quarto"; q.write_text("#!/bin/sh\nexit 0\n"); q.chmod(0o755)
        env = dict(os.environ, PATH=f"{bindir}:{os.environ['PATH']}")
        self.edit(CHUNK_OLD, CHUNK_NEW)
        p = subprocess.run([sys.executable, str(ROOT / "scripts" / "pipeline.py"), "--root", str(self.t), "render", "--cold"],
                           capture_output=True, text=True, env=env)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.prose("Prose written after the cold render."); self.stage(MS)
        rc, out = self.cc(); self.assertEqual(rc, 0, out)
        self.edit(CHUNK_NEW, CHUNK_NEW + " + 0L"); self.stage(MS)
        rc, out = self.cc(); self.assertEqual(rc, 1, out); self.assertIn("cold render", out)

    def test_failed_render_writes_no_receipt(self):
        bindir = self.t / "mockbin"; bindir.mkdir()
        q = bindir / "quarto"; q.write_text("#!/bin/sh\nexit 3\n"); q.chmod(0o755)
        env = dict(os.environ, PATH=f"{bindir}:{os.environ['PATH']}")
        p = subprocess.run([sys.executable, str(ROOT / "scripts" / "pipeline.py"), "--root", str(self.t), "render", "--cold"],
                           capture_output=True, text=True, env=env)
        self.assertNotEqual(p.returncode, 0); self.assertFalse((self.t / CR).exists())


class TestGitHooks(CommitCase):
    def install(self):
        (self.t / ".claude" / "hooks").mkdir(parents=True, exist_ok=True)
        os.symlink(ROOT / "hooks" / "git", self.t / ".claude" / "hooks" / "git")
        os.symlink(ROOT / "scripts" / "pipeline.py", self.t / ".claude" / "scripts" / "pipeline.py")
        for m in ("registry_lib", "design_block", "author_token", "findings_ledger", "qmd_chunks"):
            f = self.t / ".claude" / "scripts" / f"{m}.py"
            if not f.exists(): os.symlink(ROOT / "scripts" / f"{m}.py", f)
        git(self.t, "config", "core.hooksPath", ".claude/hooks/git")

    def test_hooks_are_executable(self):
        for h in ("pre-commit", "post-commit"):
            self.assertTrue(os.access(ROOT / "hooks" / "git" / h, os.X_OK), h)

    def test_hook_exits_0_when_pipeline_not_linked(self):
        (self.t / ".claude" / "hooks").mkdir(parents=True, exist_ok=True)
        os.symlink(ROOT / "hooks" / "git", self.t / ".claude" / "hooks" / "git")
        git(self.t, "config", "core.hooksPath", ".claude/hooks/git")
        (self.t / ".claude" / "scripts" / "x").write_text("")           # keep scripts dir; pipeline.py absent
        self.prose(); git(self.t, "add", MS)
        self.assertEqual(git(self.t, "commit", "-qm", "p", check=False).returncode, 0)

    def test_stale_commit_refused_then_settled(self):
        self.stale_setup(); self.install()
        rc, out = run("ledger", "add", "--creator", "writer-critic", "--report", "r.md",
                      "--location", "s1", "--kind", "text", "--finding", "fix it", root=self.t); self.assertEqual(rc, 0, out)
        fid = out.split("added")[1].strip()
        rc, out = run("ledger", "close", fid, "--pending", root=self.t); self.assertEqual(rc, 0, out)
        self.prose(); git(self.t, "add", MS)
        p = git(self.t, "commit", "-qm", "stale", check=False)
        self.assertNotEqual(p.returncode, 0); self.assertIn("STALE", p.stdout + p.stderr)
        self.score("manuscript", "writer-critic")
        p = git(self.t, "commit", "-qm", "rescored", check=False)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        sha = git(self.t, "rev-parse", "--short=7", "HEAD").stdout.strip()
        rc, out = run("ledger", "show", root=self.t)
        self.assertIn("closed " + sha, out)


class TestCommitCheckSourcesAndSize(CommitCase):
    """Source-check lines are warnings; a staged file of 100 MB or more is the one refusal."""
    def link_source_check(self):
        os.symlink(ROOT / "scripts" / "source_check.py", self.t / ".claude" / "scripts" / "source_check.py")

    def staged_file(self, name, nbytes):
        path = self.t / name; path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "wb") as fh: fh.truncate(nbytes)
        self.stage(name)

    def test_commit_check_warns_on_failed_source(self):
        self.link_source_check()
        self.prose('A claim [about a rule]{.src ref="nope" id="t9"} appears here.')
        self.stage(MS); rc, out = self.cc()
        self.assertEqual(rc, 0, out)
        self.assertIn("WARN source-check: FAILED", out)

    def test_commit_check_refuses_101mb_staged_file(self):
        self.staged_file("extra/big.bin", 101 * 1048576)
        rc, out = self.cc()
        self.assertEqual(rc, 1, out)
        self.assertIn("staged file extra/big.bin is 101.0 MB", out)
        self.assertIn("GitHub refuses files over 100 MB", out)

    def test_commit_check_refuses_big_file_staged_beside_manuscript(self):
        self.staged_file("extra/big.bin", 101 * 1048576)
        self.prose(); self.stage(MS); rc, out = self.cc()
        self.assertEqual(rc, 1, out)
        self.assertIn("staged file extra/big.bin is 101.0 MB", out)

    def test_commit_check_allows_99mb_staged_file(self):
        self.staged_file("extra/ok.bin", 99 * 1048576)
        rc, out = self.cc()
        self.assertEqual(rc, 0, out)
        self.assertNotIn("staged file", out)

    def test_limit_is_exactly_104857600_bytes(self):
        self.staged_file("extra/edge.bin", 104857599)
        self.assertEqual(self.cc()[0], 0)
        self.staged_file("extra/edge2.bin", 104857600)
        rc, out = self.cc(); self.assertEqual(rc, 1, out); self.assertIn("edge2.bin", out)


if __name__ == "__main__": unittest.main()
