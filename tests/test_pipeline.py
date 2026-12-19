import json, os, shutil, subprocess, sys, tempfile, time, unittest, pathlib
ROOT = pathlib.Path(__file__).resolve().parents[1]
PIPE = ROOT / "scripts" / "pipeline.py"

def run(*args, root, seed_read=True):
    if seed_read and len(args) >= 4 and args[:2] == ("state", "record-score"):
        simulate_full_read(pathlib.Path(root), args)
    p = subprocess.run([sys.executable, str(PIPE), "--root", str(root), *args], capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr

def simulate_full_read(root, args):
    """Stand in for the critic's own reading (plan 2026-12-18, item E), so tests about other parts of
    record-score are not refused for want of a read: a receipt covering every page/line the gate asks
    for, in order, now; and a reading record with one entry per expected section in the report. The
    read gate's own refusals are tested in test_read_receipts.py with seed_read=False."""
    if str(ROOT / "scripts") not in sys.path: sys.path.insert(0, str(ROOT / "scripts"))
    import read_receipts as rr, pipeline as pl
    comp = args[2]; opts = dict(zip(args[4::2], args[5::2]))
    if comp not in rr.READERS: return
    try: ms = pl.declared_manuscript(root)
    except SystemExit: return
    scope = opts.get("--scope"); section = scope.split(":", 1)[1] if scope and scope.startswith("section:") else None
    rendered = pl.rendered_output(ms)
    if rendered is not None and rendered.suffix == ".pdf" and not pl.is_fresh(root, ms)[0]:
        os.utime(rendered)          # the dispatching skill renders before the critic reads (critic-inputs)
    if section and rr.section_span(ms, section, pl.section_key) is None: return   # not a manuscript section: not gated
    for reader, what in rr.READERS[comp]:
        if what == "memo":
            target = rr.newest(root, rr.MEMO_GLOB)
            if target is None:   # a strategy score needs a memo the critic read; the stub stands in for one
                target = root / "quality_reports/strategy/simulated/strategy_memo_2000-01-01_0000.md"
                target.parent.mkdir(parents=True, exist_ok=True); target.write_text("# Memo\n\n## Estimand\n\ntext\n")
            expected = [h for h, _ in rr.section_headings(target, 2) if h not in {x for x, _ in rr.section_headings(target, 1)}]
        else:
            target = rendered if (what == "paper" and rendered is not None and rendered.suffix == ".pdf" and section is None) else ms
            expected = [section] if section else [h for h, _ in rr.section_headings(ms, 2)]
        rel = target.relative_to(root).as_posix()
        ev = ({"at": rr.now(), "pages": list(range(1, (rr.pdf_page_count(target) or 0) + 1))} if target.suffix == ".pdf"
              else {"at": rr.now(), "lines": [1, rr.text_line_count(target)]})
        rec = {"agent_type": reader, "agent_id": "simulated", "files": {rel: {rr.sha256(target): {"events": [ev]}}}}
        d = root / rr.READS_REL / reader; d.mkdir(parents=True, exist_ok=True)
        (d / f"simulated_{len(list(d.iterdir()))}.json").write_text(json.dumps(rec))
        body = "\n<!-- simulated read -->\n## Reading record\n\n" + "".join(f"### {h}\n\n" + "word " * 30 + "\n\n" for h in (expected or ["Whole"])) + "\n## Findings\n"
        if comp == "referees":
            rep = rr.newest(root, rr.REFEREE_REPORTS[reader])
            if rep is None:
                rep = root / rr.REFEREE_REPORTS[reader].replace("*", "simulated"); rep.parent.mkdir(parents=True, exist_ok=True); rep.write_text("# referee\n")
        else:
            rep = root / opts.get("--report", "")
            if not opts.get("--report") or not rep.is_file(): continue
        rep.write_text(rep.read_text().split("\n<!-- simulated read -->")[0] + body)

def sign_fixture_design(case, root):
    """Sign the fixture's `design:` block the way the author would: a test token stands in for the
    chat approval, then `design sign`. The lock depends on the block, so it is generated here and
    never committed. Once a lock exists, a score recorded with no fingerprint file is stale (fail
    closed), so a stub fingerprint goes beside it; the staleness tests rewrite it."""
    if str(ROOT / "scripts") not in sys.path: sys.path.insert(0, str(ROOT / "scripts"))
    import author_token, design_block
    ms_text = (root / "manuscript_fixture.qmd").read_text()
    from premise_review_sim import simulate_premise_review
    rc, out = simulate_premise_review(root); case.assertEqual(rc, 0, out)   # stands in for premise-critic (A4)
    author_token.issue(root, "sign", None, design_block.design_hash(ms_text))
    rc, out = run("design", "sign", "--signer", "fixture", root=root)
    case.assertEqual(rc, 0, out)
    fp = root / "quality_reports" / "render_fingerprint.json"
    fp.parent.mkdir(parents=True, exist_ok=True)
    fp.write_text(json.dumps({"estimates_hash": "fixture", "data_hash": "fixture",
                              "design_hash": "fixture", "models": ["m_main"]}, indent=2) + "\n")

class FixtureCase(unittest.TestCase):
    def setUp(self):
        self.t = pathlib.Path(tempfile.mkdtemp())
        shutil.copytree(ROOT / "tests" / "fixture-project", self.t, dirs_exist_ok=True)
        (self.t / ".claude" / "scripts").mkdir(parents=True, exist_ok=True)
        os.symlink(ROOT / "scripts" / "prose_number_check.py", self.t / ".claude" / "scripts" / "prose_number_check.py")
        os.symlink(ROOT / "scripts" / "quarto_structure_check.py", self.t / ".claude" / "scripts" / "quarto_structure_check.py")
        (self.t / ".claude" / "rules").mkdir(exist_ok=True)
        os.symlink(ROOT / "rules" / "registry.yaml", self.t / ".claude" / "rules" / "registry.yaml")
        # record-score refuses a --report path that does not exist (Phase 2.3); this stub is
        # the report every FixtureCase test that isn't specifically testing that refusal passes
        # via `--report r.md`.
        (self.t / "r.md").write_text("stub report\n")
        sign_fixture_design(self, self.t)
    def tearDown(self): shutil.rmtree(self.t)
    def record_sweep(self, date="2026-12-11"):
        """A model sweep over the fixture's model chunks as they stand (core rule 19)."""
        d = self.t / "quality_reports" / "audits"; d.mkdir(parents=True, exist_ok=True)
        (d / f"model_sweep_{date}_M1.md").write_text("# Model sweep — M1\n")
        (d / f"model_sweep_{date}_SUMMARY.md").write_text("# Summary\n")
        rc, out = run("sweep", "record", "--summary", f"quality_reports/audits/model_sweep_{date}_SUMMARY.md", root=self.t)
        self.assertEqual(rc, 0, out); return out
    def log(self, agent): self.assertEqual(run("log", agent, root=self.t)[0], 0)
    def approve_norms(self, model="p1"):
        """The author's approval of the fixture's exemplar list and model paper (plan B3); test tokens
        stand in for the dialog answers."""
        sys.path.insert(0, str(ROOT / "scripts")); import author_token as tok, journal_norms as jn
        _, _, norms, probs = jn.load(self.t); self.assertEqual(probs, [])
        tok.issue(self.t, "exemplars", None, jn.exemplars_hash(jn.exemplar_keys(norms)))
        rc, out = run("norms", "approve-exemplars", root=self.t); self.assertEqual(rc, 0, out)
        tok.issue(self.t, "model", model, None)
        rc, out = run("norms", "approve-model", model, root=self.t); self.assertEqual(rc, 0, out)

class TestManuscript(FixtureCase):
    def test_declared(self):
        rc, out = run("manuscript", root=self.t); self.assertEqual(rc, 0); self.assertIn("manuscript_fixture.qmd", out)
    def test_missing_declaration(self):
        (self.t / "CLAUDE.md").write_text("# no declaration\n")
        rc, out = run("manuscript", root=self.t); self.assertEqual(rc, 1); self.assertIn("manuscript:", out)
    def test_ambiguous(self):
        (self.t / "CLAUDE.md").write_text("manuscript: a.qmd\nmanuscript: b.qmd\n")
        self.assertEqual(run("manuscript", root=self.t)[0], 1)

class TestChunkLabels(unittest.TestCase):
    """`chunk_labels()` must parse every spelling Quarto accepts for a chunk label, not only
    `#| label:` — tested against a real 80-chunk manuscript, 79 chunks carried their label in
    the brace header and exactly one used `#| label:` (Phase 1.1)."""
    def setUp(self):
        if str(ROOT / "scripts") not in sys.path: sys.path.insert(0, str(ROOT / "scripts"))
        import pipeline as _p
        self.chunk_labels = _p.chunk_labels
        self.t = pathlib.Path(tempfile.mkdtemp())
    def tearDown(self): shutil.rmtree(self.t)
    def _labels(self, body):
        p = self.t / "m.qmd"; p.write_text(body); return self.chunk_labels(p)
    def test_hash_label_line(self):
        self.assertEqual(self._labels("```{r}\n#| label: setup\nx <- 1\n```\n"), ["setup"])
    def test_brace_positional_bare(self):
        self.assertEqual(self._labels("```{r tbl-main}\nx <- 1\n```\n"), ["tbl-main"])
    def test_brace_positional_with_trailing_options(self):
        self.assertEqual(self._labels('```{r fig-trends, fig.width=6.5}\nx <- 1\n```\n'), ["fig-trends"])
    def test_brace_named_label_option(self):
        self.assertEqual(self._labels('```{r, label="tbl-alt"}\nx <- 1\n```\n'), ["tbl-alt"])
    def test_unlabelled_chunk_contributes_no_label(self):
        self.assertEqual(self._labels("```{r}\nx <- 1\n```\n"), [])
        self.assertEqual(self._labels("```{r, echo=FALSE}\nx <- 1\n```\n"), [])
    def test_non_r_engine_brace_label(self):
        self.assertEqual(self._labels("```{python py-check}\nx = 1\n```\n"), ["py-check"])
    def test_mixed_document(self):
        body = ("```{r}\n#| label: setup\nlibrary(x)\n```\n\n"
                "```{r tbl-main, echo=FALSE}\nt <- 1\n```\n\n"
                "```{r fig-trends}\nplot(1)\n```\n")
        self.assertEqual(sorted(self._labels(body)), ["fig-trends", "setup", "tbl-main"])

class TestSourceCalls(unittest.TestCase):
    """INV-19b: no `source()` call inside any chunk. `source_calls()` reuses qmd_chunks.py's
    extraction, so it must see only R-chunk bodies and skip comments (Phase 1.4)."""
    def setUp(self):
        if str(ROOT / "scripts") not in sys.path: sys.path.insert(0, str(ROOT / "scripts"))
        import pipeline as _p
        self.source_calls = _p.source_calls
        self.t = pathlib.Path(tempfile.mkdtemp())
    def tearDown(self): shutil.rmtree(self.t)
    def _hits(self, body):
        p = self.t / "m.qmd"; p.write_text(body); return self.source_calls(p)
    def test_clean_chunk_no_hits(self):
        self.assertEqual(self._hits("```{r}\n#| label: setup\nlibrary(x)\n```\n"), [])
    def test_source_call_flagged_at_its_line(self):
        hits = self._hits('```{r}\n#| label: setup\nlibrary(x)\nsource("helper.R")\n```\n')
        self.assertEqual(hits, [4])
    def test_commented_source_call_ignored(self):
        self.assertEqual(self._hits('```{r}\n# source("helper.R")\n```\n'), [])
    def test_source_outside_a_chunk_ignored(self):
        # Prose mentioning source() is not code; qmd_chunks.py blanks everything outside a
        # ```{r fence, so this must never fire.
        self.assertEqual(self._hits('See `source("helper.R")` in prose.\n\n```{r}\nx <- 1\n```\n'), [])
    def test_similarly_named_identifier_not_flagged(self):
        self.assertEqual(self._hits('```{r}\ndata_source(1)\n```\n'), [])

class TestState(FixtureCase):
    def test_init_validate_roundtrip(self):
        self.assertEqual(run("state", "init", root=self.t)[0], 0)
        self.assertEqual(run("state", "validate", root=self.t)[0], 0)
    def test_legacy_shape_rejected(self):
        run("state", "init", root=self.t)
        (self.t / "quality_reports" / "pipeline_state.json").write_text(json.dumps({"project": "x", "current_phase": "Execution", "phases": {}}))
        rc, out = run("state", "validate", root=self.t); self.assertEqual(rc, 1); self.assertIn("schema_version", out)
    def test_score_range(self):
        run("state", "init", root=self.t)
        self.assertEqual(run("state", "record-score", "code", "101", "--critic", "coder-critic", "--report", "r.md", root=self.t)[0], 1)
    def test_record_score_refuses_a_report_path_that_does_not_exist(self):
        """A critic that produced no report must not be able to close its creator's stage
        (Phase 2.3). Deliberately does NOT use the FixtureCase 'r.md' stub."""
        run("state", "init", root=self.t)
        rc, out = run("state", "record-score", "code", "85", "--critic", "coder-critic",
                       "--report", "nonexistent-report.md", root=self.t)
        self.assertEqual(rc, 1, out)
        self.assertIn("does not exist", out)
        self.assertFalse((self.t / "quality_reports" / "pipeline_state.json").exists()
                          and json.loads((self.t / "quality_reports" / "pipeline_state.json").read_text())
                          .get("components", {}).get("code"),
                          "a refused record-score must not have recorded a score")
class TestReceipts(FixtureCase):
    """record-score must bind its verdict to the exact bytes it scored — a receipt line
    naming the manuscript's and report's sha256 at the moment of recording, so a later
    claim "verifier passed" can't silently apply to a since-edited file."""
    def test_record_score_writes_a_receipt(self):
        run("state", "init", root=self.t)
        rc, out = run("state", "record-score", "code", "85", "--critic", "coder-critic",
                       "--report", "r.md", root=self.t)
        self.assertEqual(rc, 0, out)
        receipts_path = self.t / "quality_reports" / "receipts.jsonl"
        self.assertTrue(receipts_path.exists())
        lines = receipts_path.read_text().strip().splitlines()
        self.assertEqual(len(lines), 1)
        receipt = json.loads(lines[0])
        self.assertEqual(receipt["agent"], "coder-critic")
        self.assertEqual(receipt["component"], "code")
        self.assertEqual(receipt["score"], 85.0)
        self.assertEqual(receipt["report"], "r.md")
        self.assertEqual(receipt["manuscript"], "manuscript_fixture.qmd")
        import hashlib
        expected_ms_hash = hashlib.sha256((self.t / "manuscript_fixture.qmd").read_bytes()).hexdigest()
        expected_report_hash = hashlib.sha256((self.t / "r.md").read_bytes()).hexdigest()
        self.assertEqual(receipt["manuscript_sha256"], expected_ms_hash)
        self.assertEqual(receipt["report_sha256"], expected_report_hash)
        self.assertIn("at", receipt)

    def test_a_refused_record_score_writes_no_receipt(self):
        """The report-must-exist refusal (Phase 2.3) must not leave a receipt behind —
        a receipt for a score that was never recorded would be a lie."""
        run("state", "init", root=self.t)
        rc, _ = run("state", "record-score", "code", "85", "--critic", "coder-critic",
                     "--report", "nonexistent-report.md", root=self.t)
        self.assertEqual(rc, 1)
        self.assertFalse((self.t / "quality_reports" / "receipts.jsonl").exists())

    def test_second_record_score_appends_a_second_line(self):
        run("state", "init", root=self.t)
        run("state", "record-score", "code", "70", "--critic", "coder-critic", "--report", "r.md", root=self.t)
        run("state", "record-score", "code", "85", "--critic", "coder-critic", "--report", "r.md", root=self.t)
        lines = (self.t / "quality_reports" / "receipts.jsonl").read_text().strip().splitlines()
        self.assertEqual(len(lines), 2)

    def test_manuscript_content_changing_between_scores_produces_different_hashes(self):
        """The whole point of a receipt: if the manuscript changes after a PASS, the next
        receipt's hash differs, so the two PASSes are visibly not about the same content."""
        run("state", "init", root=self.t)
        run("state", "record-score", "code", "85", "--critic", "coder-critic", "--report", "r.md", root=self.t)
        ms = self.t / "manuscript_fixture.qmd"
        ms.write_text(ms.read_text() + "\n% edited\n")
        run("state", "record-score", "code", "90", "--critic", "coder-critic", "--report", "r.md", root=self.t)
        lines = (self.t / "quality_reports" / "receipts.jsonl").read_text().strip().splitlines()
        r1, r2 = json.loads(lines[0]), json.loads(lines[1])
        self.assertNotEqual(r1["manuscript_sha256"], r2["manuscript_sha256"])

class TestStateStrike(FixtureCase):
    """`state strike` (Phase 3.3): a 4th strike must not be accepted silently, and an unknown
    agent must be rejected before anything is saved — not after, once a KeyError has already
    poisoned `strikes` with a name `state validate` then rejects with no undo."""
    def test_unknown_agent_rejected_before_save(self):
        run("state", "init", root=self.t)
        rc, out = run("state", "strike", "ghost-agent", root=self.t)
        self.assertEqual(rc, 1, out); self.assertIn("not a registry agent", out)
        st = json.loads((self.t / "quality_reports" / "pipeline_state.json").read_text())
        self.assertNotIn("ghost-agent", st["strikes"])

    def test_fourth_strike_exits_non_zero_and_is_not_recorded(self):
        run("state", "init", root=self.t)
        for i in range(3):
            rc, out = run("state", "strike", "coder", root=self.t); self.assertEqual(rc, 0, out)
        rc, out = run("state", "strike", "coder", root=self.t)
        self.assertEqual(rc, 1, out); self.assertIn("already at strike 3 of 3", out)
        st = json.loads((self.t / "quality_reports" / "pipeline_state.json").read_text())
        self.assertEqual(st["strikes"]["coder"], 3)

    def test_third_strike_escalates_and_still_succeeds(self):
        run("state", "init", root=self.t)
        run("state", "strike", "coder", root=self.t); run("state", "strike", "coder", root=self.t)
        rc, out = run("state", "strike", "coder", root=self.t)
        self.assertEqual(rc, 0, out); self.assertIn("ESCALATE to", out)
        self.assertEqual(run("state", "validate", root=self.t)[0], 0)


class TestPredicates(FixtureCase):
    def test_pre_explorer_green_no_requires(self):
        self.assertEqual(run("pre", "explorer", root=self.t)[0], 0)
    def test_post_coder_fails_on_stray_non_native_label(self):
        """The `chunk` predicate's naive `n >= min` count passes as long as ONE `tbl-*` chunk
        exists; it cannot fail on a DIFFERENT chunk that uses the wrong prefix. A fixture with
        `tbl-main` intact plus one stray `tab-*` chunk must still fail `post coder`, via
        quarto_structure_check.py's `label-prefix` finding (Phase 1.2)."""
        ms = self.t / "manuscript_fixture.qmd"
        ms.write_text(ms.read_text() + '\n```{r}\n#| label: tab-secondary\n#| tbl-cap: "A second table"\n1\n```\n')
        rc, out = run("post", "coder", root=self.t)
        self.assertEqual(rc, 1, out)
        self.assertIn("label-prefix", out)
        self.assertIn("tab-secondary", out)
    def test_render_predicate_fails_on_unresolved_crossref_even_at_exit_0(self):
        """`quarto render` exits 0 on a dangling `@tbl-`/`@fig-` reference — it is a WARNING,
        not an error. The `render` predicate must not read exit 0 as clean (Phase 1.3)."""
        ms = self.t / "manuscript_fixture.qmd"
        ms.write_text(ms.read_text().replace("@fig-trends plots", "@fig-trends and @tbl-nonexistent plot"))
        rc, out = run("pre", "writer", root=self.t)
        self.assertEqual(rc, 1, out)
        self.assertIn("crossref", out.lower())
    def test_post_coder_fails_on_source_call(self):
        """INV-19b: a `source()` call in any chunk must fail `post coder` (Phase 1.4)."""
        ms = self.t / "manuscript_fixture.qmd"
        ms.write_text(ms.read_text().replace(
            "#| label: build-panel\n", '#| label: build-panel\nsource("helpers.R")\n'))
        rc, out = run("post", "coder", root=self.t)
        self.assertEqual(rc, 1, out)
        self.assertIn("no-source", out)
        self.assertIn("INV-19", out)
    def test_pre_writer_red_then_green(self):
        run("state", "init", root=self.t)
        rc, out = run("pre", "writer", root=self.t); self.assertEqual(rc, 1); self.assertIn("code score", out)
        run("state", "record-score", "code", "85", "--critic", "coder-critic", "--report", "r.md", root=self.t)
        rc, out = run("pre", "writer", root=self.t); self.assertEqual(rc, 1, out); self.assertIn("model-sweep: no model sweep recorded", out)
        self.record_sweep()
        rc, out = run("pre", "writer", root=self.t); self.assertEqual(rc, 1, out); self.assertIn("journal-norms: the author has not approved", out)
        self.approve_norms()
        rc, out = run("pre", "writer", root=self.t); self.assertEqual(rc, 0, out)   # render runs here (fixture renders)
    def test_post_coder_needs_critic(self):
        """`critic-ran` carries both halves of the contract, and reports its three failure
        states distinctly: critic never ran / ran but scored nothing / score predates."""
        run("state", "init", root=self.t)
        self.log("coder")
        rc, out = run("post", "coder", root=self.t)
        self.assertEqual(rc, 1); self.assertIn("has not completed after coder", out)
        time.sleep(0.01); self.log("coder-critic")
        rc, out = run("post", "coder", root=self.t)
        self.assertEqual(rc, 1, out); self.assertIn("recorded no code score", out)
        run("state", "record-score", "code", "85", "--critic", "coder-critic", "--report", "r.md", root=self.t)
        rc, out = run("post", "coder", root=self.t); self.assertEqual(rc, 0, out)

    def test_post_coder_fails_if_the_recorded_report_vanishes_after_scoring(self):
        """record-score refuses a missing --report path up front (Phase 2.3), but a report
        recorded when it existed can still be deleted, moved or cleaned up afterward. `post`
        must not treat a state-file record-score entry as proof the report still exists."""
        run("state", "init", root=self.t)
        self.log("coder"); time.sleep(0.01); self.log("coder-critic")
        run("state", "record-score", "code", "85", "--critic", "coder-critic", "--report", "r.md", root=self.t)
        (self.t / "r.md").unlink()
        rc, out = run("post", "coder", root=self.t)
        self.assertEqual(rc, 1, out)
        self.assertIn("no longer exists on disk", out)

    def test_post_coder_rejects_a_score_that_predates_the_creator(self):
        """The staleness hole: a `code` score recorded BEFORE coder ran reviewed earlier work.
        Sequence: init → record-score → log coder → log coder-critic → post coder."""
        run("state", "init", root=self.t)
        run("state", "record-score", "code", "85", "--critic", "coder-critic", "--report", "r.md", root=self.t)
        time.sleep(0.01); self.log("coder")
        time.sleep(0.01); self.log("coder-critic")
        rc, out = run("post", "coder", root=self.t)
        self.assertEqual(rc, 1, out); self.assertIn("from an earlier round", out)
        # re-scoring after the creator's completion closes the round
        run("state", "record-score", "code", "85", "--critic", "coder-critic", "--report", "r.md", root=self.t)
        rc, out = run("post", "coder", root=self.t); self.assertEqual(rc, 0, out)

    def test_component_none_skips_the_score_half(self):
        """storyteller has a critic but `component: none`. The skip is keyed on the COMPONENT,
        so a future creator without a component inherits it; `critic-ran` still binds the log."""
        run("state", "init", root=self.t)
        self.log("storyteller"); time.sleep(0.01); self.log("storyteller-critic")
        rc, out = run("post", "storyteller", root=self.t)      # fails on talks/*, not on the score
        self.assertIn("ok      critic-ran: storyteller-critic after storyteller (component none", out)

    def test_section_only_draft_names_the_sections_case(self):
        """A section-scoped score lands in state['sections'], so `post writer` fails — but it
        must not read as 'the critic never ran'."""
        run("state", "init", root=self.t)
        run("state", "record-score", "manuscript", "88", "--critic", "writer-critic", "--report", "r.md",
            "--scope", "section:Introduction", root=self.t)
        self.log("writer"); time.sleep(0.01); self.log("writer-critic")
        rc, out = run("post", "writer", root=self.t)
        self.assertEqual(rc, 1, out)
        self.assertIn("`sections`", out); self.assertIn("does not close the writer stage", out)
    def test_post_strategist_sections(self):
        d = self.t / "quality_reports" / "strategy" / "fixture"; d.mkdir(parents=True)
        (d / "strategy_memo_2026-09-25_1430.md").write_text("# Memo\n## Estimand\n## Specification\n## Assumptions\n")
        rc, out = run("post", "strategist", root=self.t); self.assertEqual(rc, 1); self.assertIn("MISSING heading 'Robustness Plan'", out)
    MEMO_FULL = "# Memo\n## Estimand\n## Specification\n## Assumptions\n## Robustness Plan\n## Threats\n"
    def test_post_strategist_reads_only_the_newest_memo(self):
        """Memos are timestamped, one file per round, never overwritten. `section` used to pass
        if ANY matching file carried the heading, so a complete earlier memo would have masked a
        newer one missing a required section. `select: newest` checks the newest name only."""
        d = self.t / "quality_reports" / "strategy" / "fixture"; d.mkdir(parents=True)
        (d / "strategy_memo_2026-09-25_0900.md").write_text(self.MEMO_FULL)
        (d / "strategy_memo_2026-09-25_1430.md").write_text("# Memo\n## Estimand\n")
        rc, out = run("post", "strategist", root=self.t)
        self.assertEqual(rc, 1, out); self.assertIn("MISSING heading 'Threats'", out)
        self.assertIn("strategy_memo_2026-09-25_1430.md", out)
        # A newer complete memo supersedes the incomplete one.
        (d / "strategy_memo_2026-09-25_1615.md").write_text(self.MEMO_FULL)
        rc, out = run("post", "strategist", root=self.t)
        self.assertNotIn("MISSING heading", out)
    def test_undated_memo_and_review_files_are_not_memos(self):
        """The pre-timestamp name, and clo-author-era `strategy_memo_review*.md` files that sit
        in real projects' strategy directories, must match neither the path nor the section
        glob — a review file sorts after every digit and would otherwise read as 'newest'."""
        d = self.t / "quality_reports" / "strategy" / "fixture"; d.mkdir(parents=True)
        for n in ("strategy_memo.md", "strategy_memo_review.md", "strategy_memo_review_round2.md"):
            (d / n).write_text(self.MEMO_FULL)
        rc, out = run("post", "strategist", root=self.t)
        self.assertEqual(rc, 1, out); self.assertIn("(0 found, need 1)", out)
        self.assertIn("MISSING heading 'Estimand'", out)
    def test_the_shipped_template_satisfies_its_own_gate(self):
        """The template writes `## 1. Estimand` … `## 5. Threats`; the gate compared heading text
        exactly, so every real memo failed all five checks (verified 2026-09-25 on four
        projects). A memo that IS the template's memo body, verbatim, must pass every section
        predicate. The body sits in a four-backtick fence so its nested ```r pseudo-code block
        does not close it — with three, Markdown ends the outer fence at ```r."""
        import re
        d = self.t / "quality_reports" / "strategy" / "fixture"; d.mkdir(parents=True)
        tpl = (ROOT / "skills" / "strategize" / "templates" / "strategy-memo.md").read_text()
        body = re.search(r"^````markdown\n(.*)^````\s*$", tpl, re.M | re.S)
        self.assertIsNotNone(body, "template memo body must sit in a ````markdown fence")
        (d / "strategy_memo_2026-09-25_1430.md").write_text(body.group(1))
        rc, out = run("post", "strategist", root=self.t)
        self.assertNotIn("MISSING heading", out)
    def test_a_heading_inside_a_code_fence_is_not_a_heading(self):
        """A `#` comment in a pseudo-code block is code, not a section — it must not satisfy the
        predicate. Both fence characters, and an info string, as CommonMark allows."""
        d = self.t / "quality_reports" / "strategy" / "fixture"; d.mkdir(parents=True)
        (d / "strategy_memo_2026-09-25_1430.md").write_text(
            "# Memo\n## 1. Estimand\n## 2. Specification\n```r\n# Assumptions\nx <- 1\n```\n"
            "## 4. Robustness Plan\n~~~\n# Threats\n~~~\n")
        rc, out = run("post", "strategist", root=self.t)
        self.assertEqual(rc, 1, out)
        self.assertIn("MISSING heading 'Assumptions'", out); self.assertIn("MISSING heading 'Threats'", out)
        self.assertNotIn("MISSING heading 'Robustness Plan'", out)   # headings after a closed fence count
    def test_a_fence_closes_only_on_its_own_character_and_length(self):
        """CommonMark: a ```` fence is not closed by ``` inside it, and ``` is not closed by ~~~.
        A naive toggle would read the lines after the inner marker as prose."""
        if str(ROOT / "scripts") not in sys.path: sys.path.insert(0, str(ROOT / "scripts"))
        import pipeline as _p
        f = self.t / "m.md"
        f.write_text("````markdown\n## Inside\n```r\n# comment\n```\n## Still inside\n````\n## Outside\n"
                     "```\n~~~\n# Not closed by tildes\n```\n## After\n")
        self.assertEqual(_p.headings(f), ["Outside", "After"])
    def test_section_numbers_qualifiers_case_and_depth_are_tolerated(self):
        """Shapes observed in real memos: a `Section N:` prefix, a level-3 heading, lower-case
        `plan`, and a trailing parenthetical qualifier."""
        d = self.t / "quality_reports" / "strategy" / "fixture"; d.mkdir(parents=True)
        (d / "strategy_memo_2026-09-25_1430.md").write_text(
            "# Memo\n### 1. Estimand\n## Section 2: Specification\n## 3 Assumptions\n"
            "### 4. Robustness plan (short; detail in `robustness_plan.md`)\n## 5. Threats (C1)\n")
        rc, out = run("post", "strategist", root=self.t)
        self.assertNotIn("MISSING heading", out)
    def test_numbered_memo_missing_a_section_still_fails(self):
        d = self.t / "quality_reports" / "strategy" / "fixture"; d.mkdir(parents=True)
        (d / "strategy_memo_2026-09-25_1430.md").write_text(
            "# Memo\n## 1. Estimand\n## 2. Specification\n## 3. Assumptions\n## 4. Robustness Plan\n")
        rc, out = run("post", "strategist", root=self.t)
        self.assertEqual(rc, 1, out); self.assertIn("MISSING heading 'Threats'", out)
        self.assertNotIn("MISSING heading 'Estimand'", out)
    def test_a_heading_that_only_contains_the_name_does_not_count(self):
        """Tolerance is typographic, not semantic: the words after the number must BE the
        section name. `Key Assumptions and Threats` (a real memo's shape) is neither section, and
        a subsection that merely mentions a name is not that section."""
        d = self.t / "quality_reports" / "strategy" / "fixture"; d.mkdir(parents=True)
        (d / "strategy_memo_2026-09-25_1430.md").write_text(
            "# Memo\n## 1. Estimand\n## 2. Specification\n## Section 3: Key Assumptions and Threats\n"
            "## 4. Robustness Plan\n### 4.1 Threats to validity\n")
        rc, out = run("post", "strategist", root=self.t)
        self.assertEqual(rc, 1, out)
        self.assertIn("MISSING heading 'Assumptions'", out); self.assertIn("MISSING heading 'Threats'", out)
    def test_fresh_stale_after_data_touch(self):
        subprocess.run(["quarto", "render", "manuscript_fixture.qmd"], cwd=self.t, capture_output=True)
        self.assertEqual(run("fresh", root=self.t)[0], 0)
        time.sleep(1.1); (self.t / "data" / "raw" / "panel.csv").touch()
        self.assertEqual(run("fresh", root=self.t)[0], 1)

class TestScoreIfScored(FixtureCase):
    """`score-if-scored`: a component that HAS been scored must clear `min`; one never
    scored is ignored. `pre strategist` carries two of them (literature, data)."""
    def discovery_input(self):   # satisfies strategist's any_of, so only the scores decide
        d = self.t / "quality_reports" / "literature" / "fixture"; d.mkdir(parents=True)
        (d / "positioning.md").write_text("# Positioning\n")
    def record(self, comp, score):
        rc, out = run("state", "record-score", comp, str(score), "--critic", _scorer(comp), "--report", "r.md", root=self.t)
        self.assertEqual(rc, 0, out)

    def test_scored_below_min_blocks(self):
        self.discovery_input(); run("state", "init", root=self.t); self.record("literature", 40)
        rc, out = run("pre", "strategist", root=self.t)
        self.assertEqual(rc, 1, out); self.assertIn("literature score", out); self.assertIn("40", out)
    def test_scored_at_min_passes(self):
        self.discovery_input(); run("state", "init", root=self.t); self.record("literature", 80)
        rc, out = run("pre", "strategist", root=self.t); self.assertEqual(rc, 0, out)
    def test_never_scored_passes(self):
        self.discovery_input(); run("state", "init", root=self.t)
        rc, out = run("pre", "strategist", root=self.t); self.assertEqual(rc, 0, out)
    def test_mixed_scored_low_and_high_blocks(self):
        self.discovery_input(); run("state", "init", root=self.t)
        self.record("literature", 40); self.record("data", 90)
        rc, out = run("pre", "strategist", root=self.t)
        self.assertEqual(rc, 1, out); self.assertIn("literature score", out); self.assertIn("data score", out)
    def test_missing_state_file_fails(self):
        """H1: no state file must NOT read as 'never scored' — that would be fail-open."""
        self.discovery_input()
        self.assertFalse((self.t / "quality_reports" / "pipeline_state.json").exists())
        rc, out = run("pre", "strategist", root=self.t)
        self.assertEqual(rc, 1, out); self.assertIn("no pipeline_state.json", out)
    def test_zero_score_blocks(self):
        """H2: 0.0 is a recorded score, not an absent one — truthiness would let it through."""
        self.discovery_input(); run("state", "init", root=self.t); self.record("literature", 0)
        rc, out = run("pre", "strategist", root=self.t)
        self.assertEqual(rc, 1, out); self.assertIn("literature score", out); self.assertIn("have 0.0", out)

# record-score now refuses a --critic that is not the component's declared `scored_by`
# (a creator could otherwise score itself and close its own stage). Tests must therefore
# name the real critic; read it from the registry so this can never drift.
def _scorer(comp):
    if str(ROOT / "scripts") not in sys.path:
        sys.path.insert(0, str(ROOT / "scripts"))
    import registry_lib as _rl
    return _rl.load_registry(ROOT)["components"][comp]["scored_by"]

class TestFreshnessAcrossFormats(FixtureCase):
    """`fresh` must consider EVERY rendered output, not whichever is newest.

    A live run surfaced this in a real project: a stray .html sat beside the .docx
    deliverable, rendered_output() returned the newer .html, and `post verifier`
    reported `ok render` without rendering — a stale deliverable certified by a
    file of a format the project does not publish.
    """
    def _touch(self, path, when):
        path.write_text("x")
        os.utime(path, (when, when))

    def test_stale_docx_is_not_saved_by_a_newer_html(self):
        run("state", "init", root=self.t)
        ms = self.t / "manuscript_fixture.qmd"
        base = ms.stat().st_mtime
        self._touch(ms.with_suffix(".docx"), base - 100)   # stale deliverable
        self._touch(ms.with_suffix(".html"), base + 100)   # newer, different format
        rc, out = run("fresh", root=self.t)
        self.assertNotEqual(rc, 0, f"a stale .docx must not pass: {out}")
        self.assertIn("manuscript_fixture.docx", out)

    def test_all_outputs_fresh_passes(self):
        run("state", "init", root=self.t)
        ms = self.t / "manuscript_fixture.qmd"
        base = ms.stat().st_mtime
        # newest input includes everything under data/raw/, not just the .qmd
        future = time.time() + 10_000
        self._touch(ms.with_suffix(".docx"), future)
        self._touch(ms.with_suffix(".html"), future)
        rc, out = run("fresh", root=self.t)
        self.assertEqual(rc, 0, out)


class TestScoredByEnforced(FixtureCase):
    """`record-score` honours the registry's `scored_by`.

    Without this, `record-score code 100 --critic coder` was accepted and `post coder`
    then passed on a creator that had scored itself — the invariant
    .claude/rules/agents.md states as "Creators never self-score"."""
    def test_creator_cannot_score_itself(self):
        run("state", "init", root=self.t)
        rc, out = run("state", "record-score", "code", "100", "--critic", "coder",
                      "--report", "r.md", root=self.t)
        self.assertEqual(rc, 1, out)
        self.assertIn("scored by coder-critic", out)

    def test_declared_critic_is_accepted(self):
        run("state", "init", root=self.t)
        rc, out = run("state", "record-score", "code", "85", "--critic", "coder-critic",
                      "--report", "r.md", root=self.t)
        self.assertEqual(rc, 0, out)

    def test_every_component_scorer_is_accepted(self):
        run("state", "init", root=self.t)
        for comp in ["literature", "data", "strategy", "theory", "code",
                     "manuscript", "referees", "replication"]:
            rc, out = run("state", "record-score", comp, "85", "--critic", _scorer(comp),
                          "--report", "r.md", root=self.t)
            self.assertEqual(rc, 0, f"{comp}: {out}")

class TestScore(FixtureCase):
    def test_weighted_and_renormalised(self):
        run("state", "init", root=self.t)
        for c, s in [("literature", 90), ("data", 80), ("strategy", 90), ("code", 85), ("manuscript", 88), ("referees", 85), ("replication", 100)]:
            run("state", "record-score", c, str(s), "--critic", _scorer(c), "--report", "r.md", root=self.t)
        rc, out = run("score", root=self.t); self.assertIn("overall=87.3", out)
        run("state", "record-score", "theory", "92", "--critic", "theorist-critic", "--report", "r.md", root=self.t)
        rc, out = run("score", root=self.t); self.assertIn("overall=88.08", out)
        self.assertEqual(run("score", "--gate", "submission", root=self.t)[0], 1)
    def test_conflicts(self):
        self.assertEqual(run("conflicts", "coder", "writer", root=self.t)[0], 1)
        self.assertEqual(run("conflicts", "explorer", "coder", root=self.t)[0], 0)

class TestSubmissionGateNeedsVerifyClaims(FixtureCase):
    """Phase 3.1: `/submit final` could pass the `submission` gate at >= 95 with `/verify-claims`
    never having run — a scored 95 says nothing about hallucinated citations or numbers.
    `score --gate submission` must refuse until a passing, on-disk-backed result is recorded."""
    def _score_everything(self, value):
        run("state", "init", root=self.t)
        for c in ["literature", "data", "strategy", "theory", "code", "manuscript", "referees", "replication"]:
            rc, out = run("state", "record-score", c, str(value), "--critic", _scorer(c), "--report", "r.md", root=self.t)
            self.assertEqual(rc, 0, out)

    def test_never_recorded_fails_even_at_a_qualifying_score(self):
        self._score_everything(96)
        rc, out = run("score", "--gate", "submission", root=self.t)
        self.assertEqual(rc, 1, out)
        self.assertIn("verify_claims: never recorded", out)

    def test_missing_report_is_refused_at_record_time(self):
        run("state", "init", root=self.t)
        rc, out = run("state", "record-verify-claims", "--report", "nope.md", "--result", "pass", root=self.t)
        self.assertEqual(rc, 1, out); self.assertIn("does not exist", out)

    def test_a_recorded_fail_blocks_the_gate(self):
        self._score_everything(96)
        run("state", "record-verify-claims", "--report", "r.md", "--result", "fail", root=self.t)
        rc, out = run("score", "--gate", "submission", root=self.t)
        self.assertEqual(rc, 1, out); self.assertIn("last recorded result was 'fail'", out)

    def test_a_recorded_pass_lets_a_qualifying_score_through(self):
        self._score_everything(96); self.record_sweep()
        run("state", "record-verify-claims", "--report", "r.md", "--result", "pass", root=self.t)
        rc, out = run("score", "--gate", "submission", root=self.t)
        self.assertEqual(rc, 0, out); self.assertIn("gate submission: PASS", out)

    # ── the model sweep gate (core rule 19) ──
    def test_no_sweep_fails_the_submission_gate(self):
        self._score_everything(96)
        run("state", "record-verify-claims", "--report", "r.md", "--result", "pass", root=self.t)
        rc, out = run("score", "--gate", "submission", root=self.t)
        self.assertEqual(rc, 1, out); self.assertIn("model-sweep: no model sweep recorded", out)

    def test_a_model_chunk_change_after_the_sweep_makes_it_stale(self):
        self._score_everything(96); self.record_sweep()
        run("state", "record-verify-claims", "--report", "r.md", "--result", "pass", root=self.t)
        ms = self.t / "manuscript_fixture.qmd"
        ms.write_text(ms.read_text().replace("sampling_band      <- qnorm(0.975) * se_hat", "sampling_band      <- qnorm(0.95) * se_hat"))
        rc, out = run("score", "--gate", "submission", root=self.t)
        self.assertEqual(rc, 1, out); self.assertIn("a model chunk changed after the sweep", out)
        rc, out = run("sweep", "status", root=self.t); self.assertEqual(rc, 1, out)

    def test_a_prose_edit_after_the_sweep_keeps_it_current(self):
        self.record_sweep()
        ms = self.t / "manuscript_fixture.qmd"; ms.write_text(ms.read_text() + "\nA further plain sentence.\n")
        rc, out = run("sweep", "status", root=self.t); self.assertEqual(rc, 0, out)

    def test_an_open_spec_defect_fails_the_sweep_gate_and_a_text_defect_does_not(self):
        self.record_sweep()
        add = lambda kind: run("ledger", "add", "--creator", "coder", "--report", "r.md", "--location", "estimate-main",
                               "--kind", kind, "--model", "M1", "--finding", "baseline is a single month", root=self.t)
        self.assertEqual(add("text")[0], 0)
        self.assertEqual(run("sweep", "status", root=self.t)[0], 0)
        self.assertEqual(add("spec")[0], 0)
        rc, out = run("sweep", "status", root=self.t); self.assertEqual(rc, 1, out); self.assertIn("open spec defect(s) F-002", out)
        self.assertEqual(run("pre", "writer", root=self.t)[0], 1)

    def test_sweep_record_needs_summary_and_group_report(self):
        rc, out = run("sweep", "record", root=self.t); self.assertEqual(rc, 2, out)
        d = self.t / "quality_reports" / "audits"; d.mkdir(parents=True)
        (d / "model_sweep_2026-12-11_SUMMARY.md").write_text("s\n")
        rc, out = run("sweep", "record", "--summary", "quality_reports/audits/model_sweep_2026-12-11_SUMMARY.md", root=self.t)
        self.assertEqual(rc, 1, out); self.assertIn("no group report", out)
        (d / "notes.md").write_text("s\n")
        rc, out = run("sweep", "record", "--summary", "quality_reports/audits/notes.md", root=self.t); self.assertEqual(rc, 1, out)

    def test_a_deleted_report_reopens_the_gate(self):
        self._score_everything(96)
        run("state", "record-verify-claims", "--report", "r.md", "--result", "pass", root=self.t)
        (self.t / "r.md").unlink()
        rc, out = run("score", "--gate", "submission", root=self.t)
        self.assertEqual(rc, 1, out); self.assertIn("no longer exists on disk", out)

    def test_state_validate_accepts_a_recorded_verify_claims(self):
        run("state", "init", root=self.t)
        run("state", "record-verify-claims", "--report", "r.md", "--result", "pass", root=self.t)
        self.assertEqual(run("state", "validate", root=self.t)[0], 0)

    def test_state_validate_rejects_a_malformed_verify_claims(self):
        run("state", "init", root=self.t)
        sp = self.t / "quality_reports" / "pipeline_state.json"; st = json.loads(sp.read_text())
        st["verify_claims"] = {"result": "maybe", "report": "r.md", "at": "2026-09-24T00:00:00.000+00:00"}
        sp.write_text(json.dumps(st))
        rc, out = run("state", "validate", root=self.t)
        self.assertEqual(rc, 1, out); self.assertIn("verify_claims", out)


class TestRecordDeposit(FixtureCase):
    """Phase 3.5: `/submit` claimed to replace `data-deposit` while nothing recorded that a
    deposit ever happened. `state record-deposit` is the executable half of the new
    `/submit deposit` mode — same report-must-exist contract as record-score (Phase 2.3)."""
    def test_missing_report_refused(self):
        run("state", "init", root=self.t)
        rc, out = run("state", "record-deposit", "--repository", "openICPSR", "--url", "https://example.org/x",
                      "--report", "nope.md", root=self.t)
        self.assertEqual(rc, 1, out); self.assertIn("does not exist", out)

    def test_recorded_deposit_round_trips(self):
        run("state", "init", root=self.t)
        rc, out = run("state", "record-deposit", "--repository", "openICPSR", "--url", "https://example.org/x",
                      "--report", "r.md", root=self.t)
        self.assertEqual(rc, 0, out)
        st = json.loads((self.t / "quality_reports" / "pipeline_state.json").read_text())
        self.assertEqual(st["deposit"]["repository"], "openICPSR")
        self.assertEqual(st["deposit"]["url"], "https://example.org/x")
        self.assertEqual(run("state", "validate", root=self.t)[0], 0)

    def test_malformed_deposit_rejected_by_validate(self):
        run("state", "init", root=self.t)
        sp = self.t / "quality_reports" / "pipeline_state.json"; st = json.loads(sp.read_text())
        st["deposit"] = {"repository": "openICPSR"}
        sp.write_text(json.dumps(st))
        rc, out = run("state", "validate", root=self.t)
        self.assertEqual(rc, 1, out); self.assertIn("deposit", out)


class TestRegistryCheck(unittest.TestCase):
    def test_runs(self):
        rc, out = run("registry", "check", root=ROOT)
        for c in ["registry-complete", "registry-authority", "registry-rendered", "weights-sum", "registry-parse-agree"]:
            self.assertIn(f"[{c}]", out)

class TestProducerHint(FixtureCase):
    """A failing predicate must name the skill that produces it — `pipeline/SKILL.md` promises
    `status` reports "what is missing AND which skill produces it". The `producer` key is
    declared per predicate, including on predicates nested inside an `any_of`, so the
    composition must carry those hints out rather than swallow them."""
    def positioning(self):
        d = self.t / "quality_reports" / "literature" / "fixture"; d.mkdir(parents=True)
        (d / "positioning.md").write_text("# Positioning\n")

    def test_any_of_branches_name_their_producers(self):
        """The red: strategist's any_of declares a producer on BOTH branches."""
        run("state", "init", root=self.t)
        rc, out = run("pre", "strategist", root=self.t)
        self.assertEqual(rc, 1, out)
        self.assertIn("run `/lit-position`", out)
        self.assertIn("run `/discover data`", out)

    def test_flat_predicate_still_names_its_producer(self):
        """Control: a top-level predicate's hint already worked and must keep working."""
        self.positioning(); run("state", "init", root=self.t)
        run("state", "record-score", "literature", "40", "--critic", "lit-critic", "--report", "r.md", root=self.t)
        rc, out = run("pre", "strategist", root=self.t)
        self.assertEqual(rc, 1, out); self.assertIn("run `/lit-position`", out)

    def test_satisfied_any_of_emits_no_hint(self):
        """A hint on a branch of an any_of that is already satisfied would tell the user to
        run a skill they do not need."""
        self.positioning(); run("state", "init", root=self.t)
        rc, out = run("pre", "strategist", root=self.t)
        self.assertEqual(rc, 0, out); self.assertNotIn("run `", out)


class TestNext(FixtureCase):
    """`pipeline.py next` — where the driver starts.

    A component stage is CLOSED when its score postdates every completion its creators have
    in the dispatch log, or when it has a score and no completion at all — the adopted /
    cloned case, where the work was reviewed by the registry's critic but never ran under
    this driver (or ran on another machine, whose gitignored log did not travel). Without
    that rule an in-progress paper reads as unstarted and `run` restarts at literature.
    Stages behind the frontier (the last CLOSED one) that are still open are SKIPPED, not
    suggested; a conditional component is never suggested; `post` stays the in-run gate."""
    def record(self, comp, score):
        rc, out = run("state", "record-score", comp, str(score), "--critic", _scorer(comp), "--report", "r.md", root=self.t)
        self.assertEqual(rc, 0, out)

    def test_no_state_file_names_state_init(self):
        rc, out = run("next", root=self.t)
        self.assertEqual(rc, 1, out); self.assertIn("state init", out)

    def test_fresh_project_starts_at_the_first_component(self):
        run("state", "init", root=self.t)
        rc, out = run("next", root=self.t)
        self.assertEqual(rc, 0, out); self.assertIn("next: literature", out)

    def test_a_score_with_no_logged_completion_closes_the_stage(self):
        """Adoption: code scored by coder-critic, coder never in the log. The stage is CLOSED
        (and says why), the stages before it are SKIPPED, and the frontier moves to manuscript
        — whose `pre writer` passes on the fixture (code >= 80, a tbl-* chunk, a render)."""
        run("state", "init", root=self.t); self.record("code", 85); self.record_sweep(); self.approve_norms()
        rc, out = run("next", root=self.t)
        self.assertEqual(rc, 0, out)
        self.assertRegex(out, r"CLOSED\s+code\s.*no creator completion logged")
        self.assertRegex(out, r"SKIPPED\s+literature\s")
        self.assertIn("next: manuscript", out)

    def test_a_creator_completion_after_the_score_reopens_the_stage(self):
        """R-44 again, from the driver's side: coder ran after the last code score, so the
        round is open and the stage is where work is — its critic must score."""
        run("state", "init", root=self.t); self.record("code", 85)
        time.sleep(0.01); self.log("coder")
        rc, out = run("next", root=self.t)
        self.assertEqual(rc, 0, out)
        self.assertRegex(out, r"OPEN\s+code\s.*coder completed at .* no code score after it")
        self.assertIn("next: code", out)

    def test_skipped_behind_the_frontier_and_blocked_ahead_of_it(self):
        """manuscript scored, nothing else: everything before it is SKIPPED (never suggested,
        never faked); referees is BLOCKED on the code score; replication is BLOCKED on overall.
        Nothing is ready, so `next` says so and exits 1."""
        run("state", "init", root=self.t); self.record("manuscript", 88)
        rc, out = run("next", root=self.t)
        self.assertEqual(rc, 1, out)
        for c in ("literature", "data", "strategy", "code"):
            self.assertRegex(out, r"SKIPPED\s+" + c + r"\s", out)
        self.assertRegex(out, r"BLOCKED\s+referees\s.*code score")
        self.assertRegex(out, r"BLOCKED\s+replication\s.*overall score")
        self.assertIn("next: none", out); self.assertNotIn("next: literature", out)

    def test_a_conditional_component_behind_the_frontier_is_optional_not_skipped(self):
        """theory is conditional: behind a closed stage it is still the user's opt-in, and
        SKIPPED would read as a gap to close (observed on a real adoption, 2026-09-10)."""
        run("state", "init", root=self.t); self.record("code", 85)
        rc, out = run("next", root=self.t)
        self.assertRegex(out, r"OPTIONAL\s+theory\s"); self.assertNotRegex(out, r"SKIPPED\s+theory\s")

    def test_a_conditional_component_is_never_suggested(self):
        """strategy >= 80 makes theorist's `pre` pass, but theory is conditional: the user opts
        in. The suggestion is code (data-engineer / coder), whose `pre` also passes."""
        run("state", "init", root=self.t); self.record("strategy", 85)
        rc, out = run("next", root=self.t)
        self.assertEqual(rc, 0, out)
        self.assertRegex(out, r"OPTIONAL\s+theory\s")
        self.assertIn("next: code", out)

    def test_pre_is_evaluated_lazily_past_the_first_ready_stage(self):
        """`pre writer` renders the manuscript. `next` must not pay for stages after the one it
        is going to suggest — a fresh project stops at literature and leaves the rest PENDING."""
        run("state", "init", root=self.t)
        rc, out = run("next", root=self.t)
        self.assertRegex(out, r"PENDING\s+manuscript\s")
        self.assertNotIn("render", out)

    def test_every_stage_closed(self):
        run("state", "init", root=self.t)
        for c in ("literature", "data", "strategy", "code", "manuscript", "referees", "replication"):
            self.record(c, 90)
        rc, out = run("next", root=self.t)
        self.assertEqual(rc, 0, out); self.assertIn("next: none", out); self.assertIn("closed", out)


class TestDeductions(FixtureCase):
    """A floored score carries no ranking. Adoption runs deducted 185, 187, 347 and 817 points
    from critics that start at 100 and floor at 0 — four zeros that say nothing about which
    paper is closer to 80. `--deductions` records the unfloored total beside the score."""
    def rec(self, comp, score, *extra):
        return run("state", "record-score", comp, str(score), "--critic", _scorer(comp),
                   "--report", "r.md", *extra, root=self.t)
    def entry(self, comp):
        return json.loads((self.t / "quality_reports" / "pipeline_state.json").read_text())["components"][comp]

    def test_deductions_are_stored_beside_the_floored_score(self):
        run("state", "init", root=self.t)
        rc, out = self.rec("code", 0, "--deductions", "185"); self.assertEqual(rc, 0, out)
        self.assertEqual(self.entry("code")["deductions"], 185.0)
        self.assertEqual(run("state", "validate", root=self.t)[0], 0)

    def test_score_shows_the_deductions_behind_a_floor(self):
        run("state", "init", root=self.t)
        self.rec("code", 0, "--deductions", "185"); self.rec("manuscript", 0, "--deductions", "347")
        rc, out = run("score", root=self.t)
        self.assertRegex(out, r"code\s.*floored.*185 deducted")
        self.assertRegex(out, r"manuscript\s.*floored.*347 deducted")

    def test_a_floor_without_deductions_says_so(self):
        """Fail toward noticing: a 0 with no total is exactly the lost ranking."""
        run("state", "init", root=self.t); self.rec("code", 0)
        rc, out = run("score", root=self.t)
        self.assertRegex(out, r"code\s.*floored.*deductions not recorded")

    def test_an_unfloored_score_is_not_labelled(self):
        run("state", "init", root=self.t); self.rec("strategy", 61, "--deductions", "39")
        rc, out = run("score", root=self.t)
        self.assertNotIn("floored", out); self.assertIn("39 deducted", out)

    def test_score_and_deductions_must_agree(self):
        """A score that is not max(0, 100 - deductions) is a transcription error, not a score."""
        run("state", "init", root=self.t)
        rc, out = self.rec("code", 50, "--deductions", "185")
        self.assertEqual(rc, 1, out); self.assertIn("does not match", out)
        self.assertNotIn("code", json.loads((self.t / "quality_reports" / "pipeline_state.json").read_text())["components"])

    def test_negative_deductions_rejected(self):
        run("state", "init", root=self.t)
        rc, out = self.rec("code", 100, "--deductions", "-5"); self.assertEqual(rc, 1, out)

    def test_next_reports_the_deductions_of_a_closed_stage(self):
        run("state", "init", root=self.t); self.rec("code", 0, "--deductions", "187")
        rc, out = run("next", root=self.t)
        self.assertRegex(out, r"CLOSED\s+code\s.*187 deducted")

    def test_validate_rejects_a_malformed_deductions_field(self):
        run("state", "init", root=self.t); self.rec("code", 85)
        sp = self.t / "quality_reports" / "pipeline_state.json"; st = json.loads(sp.read_text())
        st["components"]["code"]["deductions"] = "lots"; sp.write_text(json.dumps(st))
        rc, out = run("state", "validate", root=self.t)
        self.assertEqual(rc, 1, out); self.assertIn("deductions", out)


class TestCriticInputs(FixtureCase):
    """`critic-inputs` (ledger L-005): writer-critic has no Bash (.claude/rules/agents.md §2), so
    the dispatching skill runs the mechanical checks its Render category scores and hands it the
    log. The log must exist even when the render fails — a failed render is the finding."""
    def setUp(self):
        super().setUp()
        os.symlink(ROOT / "scripts" / "check_render.py", self.t / ".claude" / "scripts" / "check_render.py")
    def _log(self, out):
        last = out.strip().splitlines()[-1]
        self.assertTrue(last.startswith("critic-inputs: quality_reports/critic_inputs/writer-critic_"), out)
        p = self.t / last.split(": ", 1)[1]; self.assertTrue(p.is_file(), out); return p.read_text()

    def test_clean_fixture_logs_all_three_sections(self):
        rc, out = run("critic-inputs", root=self.t); self.assertEqual(rc, 0, out)
        log = self._log(out)
        self.assertIn("## quarto render manuscript_fixture.qmd — exit 0", log)
        self.assertIn("## prose_number_check.py manuscript_fixture.qmd — exit 0", log)
        self.assertIn("## check_render.py", log)

    def test_latex_log_is_passed_when_present_and_reported_absent_otherwise(self):
        rc, out = run("critic-inputs", root=self.t); self.assertEqual(rc, 0, out)
        self.assertIn("latex log: absent", self._log(out))
        # Quarto deletes the LaTeX log unless `latex-clean: false` (tested 2026-10-18).
        ms = self.t / "manuscript_fixture.qmd"
        ms.write_text(ms.read_text().replace("keep-tex: false", "latex-clean: false"))
        rc, out = run("critic-inputs", root=self.t); self.assertEqual(rc, 0, out)
        self.assertTrue((self.t / "manuscript_fixture.log").is_file())
        self.assertIn("latex log: passed manuscript_fixture.log", self._log(out))

    def test_renders_even_when_the_output_is_fresh(self):
        """`render` the predicate skips a fresh manuscript; the critic counts WARNINGs, so this
        must not — a skipped render leaves nothing to count."""
        subprocess.run(["quarto", "render", "manuscript_fixture.qmd"], cwd=self.t, capture_output=True)
        self.assertEqual(run("fresh", root=self.t)[0], 0)
        rc, out = run("critic-inputs", root=self.t); self.assertEqual(rc, 0, out)
        self.assertIn("Output created", self._log(out))

    def test_a_failed_render_still_writes_the_log_and_skips_the_page_check(self):
        ms = self.t / "manuscript_fixture.qmd"
        ms.write_text(ms.read_text() + '\n```{r}\n#| label: boom\nstop("critic-inputs test")\n```\n')
        rc, out = run("critic-inputs", root=self.t); self.assertEqual(rc, 0, out)
        log = self._log(out)
        self.assertRegex(log, r"## quarto render manuscript_fixture\.qmd — exit [1-9]")
        self.assertIn("skipped: render failed", log)

    def test_a_typed_prose_number_is_in_the_log(self):
        ms = self.t / "manuscript_fixture.qmd"
        ms.write_text(ms.read_text() + "\n\nThe effect is 0.42 points.\n")
        rc, out = run("critic-inputs", root=self.t); self.assertEqual(rc, 0, out)
        self.assertRegex(self._log(out), r"## prose_number_check\.py manuscript_fixture\.qmd — exit [1-9]")

    def test_two_runs_never_share_a_log(self):
        rc1, out1 = run("critic-inputs", root=self.t); rc2, out2 = run("critic-inputs", root=self.t)
        self.assertEqual((rc1, rc2), (0, 0))
        self.assertNotEqual(out1.strip().splitlines()[-1], out2.strip().splitlines()[-1])
        self.assertEqual(len(list((self.t / "quality_reports" / "critic_inputs").glob("*.log"))), 2)

if __name__ == "__main__": unittest.main()


class TestOverallRoundLimit(FixtureCase):
    """`limits.rounds_overall` was declared in registry.yaml, printed in permissions.md and
    stated as a rule in rules/agents.md §3 ("5 rounds overall; never loop indefinitely") and
    read by nothing. `state strike` now refuses once the strikes summed over every creator
    reach it, so the overall cap is a check rather than a sentence."""
    def test_sixth_strike_across_pairs_is_refused_and_not_recorded(self):
        run("state", "init", root=self.t)
        for cr in ("coder", "coder", "coder", "writer", "writer"):
            rc, out = run("state", "strike", cr, root=self.t); self.assertEqual(rc, 0, out)
        rc, out = run("state", "strike", "explorer", root=self.t)
        self.assertEqual(rc, 1, out); self.assertIn("5 of 5 overall", out)
        st = json.loads((self.t / "quality_reports" / "pipeline_state.json").read_text())
        self.assertNotIn("explorer", st["strikes"])
        self.assertEqual(run("state", "validate", root=self.t)[0], 0)

    def test_fifth_strike_names_the_overall_limit(self):
        run("state", "init", root=self.t)
        for cr in ("coder", "coder", "coder", "writer"):
            run("state", "strike", cr, root=self.t)
        rc, out = run("state", "strike", "writer", root=self.t)
        self.assertEqual(rc, 0, out); self.assertIn("5 of 5 overall", out)


class TestNoPhantomLimits(unittest.TestCase):
    """A limit nothing reads is a claim nothing verifies. `verification_retries` had no
    consumer anywhere (scripts, hooks, skills, agents) — deleted rather than kept as prose."""
    def test_every_declared_limit_is_read_by_pipeline_py(self):
        import re
        reg = (ROOT / "rules" / "registry.yaml").read_text()
        block = re.search(r"^limits:\n((?:[ \t]+\S.*\n)+)", reg, re.M).group(1)
        keys = re.findall(r"^\s+(\w+):", block, re.M)
        src = (ROOT / "scripts" / "pipeline.py").read_text()
        for k in keys:
            self.assertIn(f'"limits"]["{k}"]', src, f"limits.{k} is declared and read by nothing")
