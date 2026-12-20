"""Tests for hooks/script-guard.py and hooks/read-gate.py — piped payloads, as the hooks README asks."""
import json, os, pathlib, shutil, subprocess, sys, tempfile, unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPT_GUARD = ROOT / "hooks" / "script-guard.py"
READ_GATE = ROOT / "hooks" / "read-gate.py"


class ProjectCase(unittest.TestCase):
    def setUp(self):
        self.proj = pathlib.Path(tempfile.mkdtemp()).resolve()
        (self.proj / "CLAUDE.md").write_text("# P\n\nmanuscript: manuscript_p.qmd\n")
        self.ms = self.proj / "manuscript_p.qmd"
        self.ms.write_text("".join(f"line {i}\n" for i in range(1, 2501)))
        self.tmp = pathlib.Path(tempfile.mkdtemp())
        self.session = f"test-{os.getpid()}-{id(self)}"

    def tearDown(self):
        shutil.rmtree(self.proj); shutil.rmtree(self.tmp)

    def run_hook(self, hook, payload):
        payload.setdefault("session_id", self.session)
        payload.setdefault("cwd", str(self.proj))
        env = dict(os.environ, CLAUDE_PROJECT_DIR=str(self.proj), TMPDIR=str(self.tmp))
        r = subprocess.run([sys.executable, str(hook)], input=json.dumps(payload),
                           capture_output=True, text=True, env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def denied(self, out):
        return bool(out) and json.loads(out)["hookSpecificOutput"]["permissionDecision"] == "deny"


class TestScriptGuard(ProjectCase):
    def write(self, rel):
        return self.run_hook(SCRIPT_GUARD, {"hook_event_name": "PreToolUse", "tool_name": "Write",
                                            "tool_input": {"file_path": str(self.proj / rel), "content": "x"}})

    def bash(self, cmd):
        return self.run_hook(SCRIPT_GUARD, {"hook_event_name": "PreToolUse", "tool_name": "Bash",
                                            "tool_input": {"command": cmd}})

    def test_new_script_in_root_or_scripts_is_denied(self):
        for rel in ("model_test.R", "scripts/R/fit.R", "code/try.py", "analysis.Rmd"):
            self.assertTrue(self.denied(self.write(rel)), rel)

    def test_allowed_homes(self):
        for rel in ("explorations/hedonic.R", "explorations/sub/try.qmd", "explorations/x.py",
                    "scripts/acquire/01_get.py", ".claude/scripts/x.py", "notes.md",
                    "manuscript_p.qmd"):
            self.assertFalse(self.denied(self.write(rel)), rel)

    def test_outside_project_allowed(self):
        out = self.run_hook(SCRIPT_GUARD, {"hook_event_name": "PreToolUse", "tool_name": "Write",
                                           "tool_input": {"file_path": str(self.tmp / "scratch.R")}})
        self.assertFalse(self.denied(out))

    def test_existing_script_may_be_overwritten(self):
        (self.proj / "legacy.R").write_text("1\n")
        self.assertFalse(self.denied(self.write("legacy.R")))

    def test_bash_creation_forms(self):
        for cmd in ("cat > fit.R <<'EOF'\nx <- 1\nEOF", "echo 1 >> code/a.py", "touch b.R",
                    "printf x | tee c.jl", "cp explorations/a.R d.R", "Rscript -e '1' && touch e.R"):
            self.assertTrue(self.denied(self.bash(cmd)), cmd)

    def test_bash_harmless(self):
        for cmd in ("Rscript explorations/a.R", "quarto render manuscript_p.qmd 2>&1 | tail -5",
                    "echo hi > explorations/out.R", "ls > /dev/null", "cat x.R"):
            self.assertFalse(self.denied(self.bash(cmd)), cmd)

    def test_bash_shell_variables_are_expanded(self):
        # Observed 2026-10-12..17: 26 of 44 denials were scratchpad writes such as
        # `S=<scratchpad>; cat > $S/x.R`, read as the project-relative path `$S/x.R`.
        for cmd in (f"S={self.tmp}; cat > $S/x.R <<'EOF'\n1\nEOF",
                    f"export SP=\"{self.tmp}\" && echo 1 > \"${{SP}}/m5/y.R\"",
                    "cat > \"$TMPDIR/cnt.R\" <<'EOF'\n1\nEOF",
                    "echo 1 > $UNSET_VAR/z.R"):
            self.assertFalse(self.denied(self.bash(cmd)), cmd)
        for cmd in (f"P={self.proj}; cat > $P/mkvar.py <<'EOF'\n1\nEOF",
                    f"D={self.proj}/code && touch \"$D/fit.R\""):
            self.assertTrue(self.denied(self.bash(cmd)), cmd)

    def test_inactive_without_manuscript_declaration(self):
        (self.proj / "CLAUDE.md").write_text("# no declaration\n")
        self.assertFalse(self.denied(self.write("model_test.R")))

    def test_garbage_input_fails_open(self):
        env = dict(os.environ, CLAUDE_PROJECT_DIR=str(self.proj))
        for bad in ("", "[1]", "not json"):
            r = subprocess.run([sys.executable, str(SCRIPT_GUARD)], input=bad, capture_output=True,
                               text=True, env=env)
            self.assertEqual((r.returncode, r.stdout), (0, ""))


class TestReadGate(ProjectCase):
    def read(self, offset=None, limit=None, agent=None, response=True):
        ti = {"file_path": str(self.ms)}
        if offset: ti["offset"] = offset
        if limit: ti["limit"] = limit
        p = {"hook_event_name": "PostToolUse", "tool_name": "Read", "tool_input": ti}
        if response:
            start = max(offset or 1, 1); n = min(limit or 2000, self.total() - start + 1)
            p["tool_response"] = {"type": "text", "file": {"filePath": str(self.ms), "startLine": start,
                                                           "numLines": n, "totalLines": self.total()}}
        if agent: p["agent_id"] = agent
        return self.run_hook(READ_GATE, p)

    def total(self):
        return len(self.ms.read_text().splitlines())

    def edit(self, agent=None, post=False, old="a"):
        p = {"hook_event_name": "PostToolUse" if post else "PreToolUse", "tool_name": "Edit",
             "tool_input": {"file_path": str(self.ms), "old_string": old, "new_string": "b"}}
        if agent: p["agent_id"] = agent
        return self.run_hook(READ_GATE, p)

    def full_read(self, agent=None, response=True):
        for off in range(1, self.total() + 1, 2000):
            self.read(off, 2000, agent, response)

    def test_edit_without_read_denied(self):
        out = self.edit()
        self.assertTrue(self.denied(out))
        self.assertIn("1-2500", out)

    def test_default_read_is_partial(self):
        self.read()
        out = self.edit()
        self.assertTrue(self.denied(out))
        self.assertIn("2001-2500", out)

    def test_chunked_full_read_allows_edit(self):
        self.full_read()
        self.assertFalse(self.denied(self.edit()))

    def test_fallback_to_offset_limit_without_response(self):
        self.full_read(response=False)
        self.assertFalse(self.denied(self.edit()))

    def test_own_edit_keeps_full_read_valid(self):
        self.full_read()
        self.ms.write_text(self.ms.read_text() + "added\n")  # the Edit tool's effect
        self.edit(post=True)
        self.assertFalse(self.denied(self.edit()))

    def test_outside_change_requires_reread(self):
        self.full_read()
        self.ms.write_text(self.ms.read_text() + "user edit in VS Code\n")
        out = self.edit()
        self.assertTrue(self.denied(out))
        self.assertIn("changed since", out)

    def test_subagent_must_read_for_itself(self):
        self.full_read()
        self.assertTrue(self.denied(self.edit(agent="writer-1")))
        self.full_read(agent="writer-1")
        self.assertFalse(self.denied(self.edit(agent="writer-1")))

    def parallel_reads(self, reads):
        """Run one PostToolUse Read hook per (agent, offset) at the same time."""
        env = dict(os.environ, CLAUDE_PROJECT_DIR=str(self.proj), TMPDIR=str(self.tmp))
        procs = []
        for agent, off in reads:
            n = min(2000, self.total() - off + 1)
            p = {"hook_event_name": "PostToolUse", "tool_name": "Read", "session_id": self.session,
                 "agent_id": agent, "tool_input": {"file_path": str(self.ms), "offset": off, "limit": 2000},
                 "tool_response": {"file": {"startLine": off, "numLines": n, "totalLines": self.total()}}}
            pr = subprocess.Popen([sys.executable, str(READ_GATE)], stdin=subprocess.PIPE, env=env,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
            pr.stdin.write(json.dumps(p)); pr.stdin.close()
            procs.append(pr)
        for pr in procs:
            self.assertEqual(pr.wait(), 0, pr.stderr.read())

    def test_parallel_subagents_keep_their_own_reads(self):
        """EconGeo/research-claude#7: one shared state file let parallel agents overwrite each
        other's records, so an agent that had read the file was refused."""
        agents = [f"writer-{i}" for i in range(20)]
        self.parallel_reads([(a, off) for a in agents for off in (1, 2001)])
        for a in agents:
            self.assertFalse(self.denied(self.edit(agent=a)), a)

    def test_one_agents_parallel_chunk_reads_all_count(self):
        """Chunked Reads sent in one message run their hooks at the same time for one agent."""
        self.ms.write_text("".join(f"line {i}\n" for i in range(1, 20001)))
        self.parallel_reads([("main", off) for off in range(1, 20001, 2000)])
        p = {"hook_event_name": "PreToolUse", "tool_name": "Write",
             "tool_input": {"file_path": str(self.ms), "content": "x"}}
        self.assertFalse(self.denied(self.run_hook(READ_GATE, p)))

    def test_bash_inplace_write_gated_render_not(self):
        sed = {"hook_event_name": "PreToolUse", "tool_name": "Bash",
               "tool_input": {"command": "sed -i '' 's/a/b/' manuscript_p.qmd"}}
        render = {"hook_event_name": "PreToolUse", "tool_name": "Bash",
                  "tool_input": {"command": "quarto render manuscript_p.qmd --quiet"}}
        self.assertTrue(self.denied(self.run_hook(READ_GATE, sed)))
        self.assertFalse(self.denied(self.run_hook(READ_GATE, render)))

    def test_other_files_not_gated(self):
        p = {"hook_event_name": "PreToolUse", "tool_name": "Edit",
             "tool_input": {"file_path": str(self.proj / "explorations" / "a.qmd")}}
        self.assertFalse(self.denied(self.run_hook(READ_GATE, p)))

    def test_new_manuscript_creation_allowed(self):
        self.ms.unlink()
        p = {"hook_event_name": "PreToolUse", "tool_name": "Write",
             "tool_input": {"file_path": str(self.ms), "content": "x"}}
        self.assertFalse(self.denied(self.run_hook(READ_GATE, p)))


class TestReadGateLargeManuscript(TestReadGate.__bases__[0]):
    """Above FULL_READ_MAX_LINES an Edit needs only the level-1/2 section(s) it touches."""
    def setUp(self):
        super().setUp()
        body = ["# Introduction"] + [f"intro {i}" for i in range(2, 1001)]          # 1-1000
        body += ["## Data"] + ["```{r}", "# not a heading, an R comment"]           # 1001-1003
        body += [f"data {i}" for i in range(1004, 3000)] + ["```"]                  # 1004-3000
        body += ["# Results"] + [f"result {i}" for i in range(3002, 5001)]          # 3001-5000
        self.ms.write_text("\n".join(body) + "\n")

    def read(self, lo, hi):
        p = {"hook_event_name": "PostToolUse", "tool_name": "Read",
             "tool_input": {"file_path": str(self.ms), "offset": lo, "limit": hi - lo + 1},
             "tool_response": {"type": "text", "file": {"startLine": lo, "numLines": hi - lo + 1}}}
        return self.run_hook(READ_GATE, p)

    def edit(self, old, **extra):
        ti = {"file_path": str(self.ms), "old_string": old, "new_string": "x", **extra}
        return self.run_hook(READ_GATE, {"hook_event_name": "PreToolUse", "tool_name": "Edit",
                                         "tool_input": ti})

    def test_section_read_is_enough(self):
        self.assertTrue(self.denied(self.edit("result 4000")))
        self.read(3001, 5000)
        self.assertFalse(self.denied(self.edit("result 4000")))

    def test_edit_inside_chunk_needs_the_chunk(self):
        self.read(1004, 2000)
        out = self.edit("data 1500")
        self.assertTrue(self.denied(out))
        self.assertIn("1002-3000", out)
        self.read(1002, 1003); self.read(2001, 3000)
        self.assertFalse(self.denied(self.edit("data 1500")))

    def test_yaml_comment_is_not_a_heading(self):
        text = self.ms.read_text().replace("# Introduction", "---\ntitle: x\n# yaml comment\n---\n# Introduction", 1)
        self.ms.write_text(text)
        out = self.edit("intro 500")
        self.assertIn("lines 5-", out)

    def test_front_matter_edit_needs_only_front_matter(self):
        # L-016: an edit inside the YAML front matter needs lines 1..closing '---', not the
        # whole first section up to the first heading.
        text = self.ms.read_text().replace("# Introduction", "---\ntitle: x\ndesign: y\n---\nsetup line\nsetup line 2\n# Introduction", 1)
        self.ms.write_text(text)
        out = self.edit("design: y")
        self.assertTrue(self.denied(out)); self.assertIn("1-4", out)
        self.read(1, 4)
        self.assertFalse(self.denied(self.edit("design: y")))
        self.assertTrue(self.denied(self.edit("intro 500")))   # the body still needs its section

    def test_edit_spanning_two_sections_needs_both(self):
        self.read(1001, 3000)
        self.assertTrue(self.denied(self.edit("data 2999\n```\n# Results")))

    def test_replace_all_needs_full_read(self):
        self.read(3001, 5000)
        self.assertTrue(self.denied(self.edit("result 4000", replace_all=True)))

    def apply_edit(self, old, new):
        """Pre-check, perform and post-record an Edit, as the Edit tool would."""
        ti = {"file_path": str(self.ms), "old_string": old, "new_string": new}
        out = self.run_hook(READ_GATE, {"hook_event_name": "PreToolUse", "tool_name": "Edit",
                                        "tool_input": ti})
        if not self.denied(out):
            self.ms.write_text(self.ms.read_text().replace(old, new, 1))
            self.run_hook(READ_GATE, {"hook_event_name": "PostToolUse", "tool_name": "Edit",
                                      "tool_input": ti})
        return out

    def test_own_edit_that_adds_lines_keeps_section_read(self):
        # Observed 2026-10-12..17: 69 denials whose unread lines were exactly the lines the
        # agent's previous edit had pushed past the end of the section it had read.
        self.read(3001, 5000)
        self.assertFalse(self.denied(self.apply_edit("result 3100\n", "result 3100\nn1\nn2\nn3\nn4\n")))
        self.assertFalse(self.denied(self.edit("result 4999")))

    def test_own_edit_that_removes_lines_keeps_section_read(self):
        self.read(3001, 5000)
        self.assertFalse(self.denied(self.apply_edit("result 3100\nresult 3101\nresult 3102\n", "")))
        self.assertFalse(self.denied(self.edit("result 4999")))

    def test_shift_does_not_credit_unread_lines(self):
        # Data chunk read, Results not: an edit above Results moves it down; still unread.
        self.read(1001, 3000)
        self.apply_edit("data 1500\n", "data 1500\nn1\nn2\n")
        out = self.edit("result 4000")
        self.assertTrue(self.denied(out))
        self.assertIn("3003-5002", out)

    def test_project_can_force_full(self):
        (self.proj / "CLAUDE.md").write_text("manuscript: manuscript_p.qmd\nread-gate: full\n")
        self.read(3001, 5000)
        self.assertTrue(self.denied(self.edit("result 4000")))


if __name__ == "__main__":
    unittest.main()
