"""The author's answer in a question dialog (AskUserQuestion) issues the same one-time token as a
typed approval line (hooks/design-token.py PreToolUse/PostToolUse branches; author_token.dialog_approval).
Payload shapes follow the 2026-12-18 desktop-app test recorded in the hook's docstring."""
import json, pathlib, sys, unittest
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests")); sys.path.insert(0, str(ROOT / "scripts"))
from test_guard_hooks import ProjectCase
from test_design_block import BASE
import author_token as tok, design_block as dsb
HOOK = ROOT / "hooks" / "design-token.py"
GUARD = ROOT / "hooks" / "design-guard.py"
Q = "Model M3 uses 2019 as baseline; the main model uses 2018; consequence: shorter pre-period; fix or keep?"


class TestDialogGrammar(unittest.TestCase):
    def test_keep(self):
        op, reason = tok.dialog_approval("Keep F-012", Q)
        self.assertEqual(op, "keep")
        fid, words = tok.keep_parts(reason)
        self.assertEqual(fid, "F-012"); self.assertIn(Q, words); self.assertIn('"Keep F-012"', words)
        self.assertIn("notes: the 2018 window has the rule change",
                      tok.dialog_approval("keep F-012.", Q, "the 2018 window has the rule change")[1])
    def test_sign_and_sources(self):
        self.assertEqual(tok.dialog_approval("Sign design"), ("sign", None))
        self.assertEqual(tok.dialog_approval(" sign design. "), ("sign", None))
        self.assertEqual(tok.dialog_approval("Approve sources: t2, t1"), ("sources", "t2,t1"))
    def test_unlock_needs_the_authors_reason(self):
        self.assertEqual(tok.dialog_approval("Unlock design: cluster at state level"), ("unlock", "cluster at state level"))
        self.assertEqual(tok.dialog_approval("Unlock design", Q, "add the 2017 cohort"), ("unlock", "add the 2017 cohort"))
        self.assertIsNone(tok.dialog_approval("Unlock design"))
        self.assertIsNone(tok.dialog_approval("Unlock design:"))
    def test_not_approvals(self):
        for a in ("Fix F-012", "Keep", "Keep F-012 for now", "keep it", "Sign design: later", "sign the design",
                  "Approve sources", "Approve sources: all of them", "Other text", ""):
            self.assertIsNone(tok.dialog_approval(a, Q), a)


class TestDialogHook(ProjectCase):
    def setUp(self): super().setUp(); self.ms.write_text(BASE); self.n = 0
    def token(self):
        p = self.proj / tok.TOKEN_REL
        return json.loads(p.read_text()) if p.exists() else None
    def questions(self, labels, multi=False, q=Q):
        return [{"question": q, "header": "F-012", "multiSelect": multi,
                 "options": [{"label": l, "description": ""} for l in labels]}]
    def pre(self, qs, answers=None):
        self.n += 1; tid = f"toolu_{self.n}"
        ti = {"questions": qs}
        if answers is not None:
            ti["answers"] = answers
        return tid, self.run_hook(HOOK, {"hook_event_name": "PreToolUse", "tool_name": "AskUserQuestion",
                                         "tool_input": ti, "tool_use_id": tid})
    def post(self, tid, qs, answers, notes=None):
        ti = {"questions": qs, "answers": answers}
        resp = {"questions": qs, "answers": answers}
        if notes:
            ti["annotations"] = resp["annotations"] = {q: {"notes": n} for q, n in notes.items()}
        return self.run_hook(HOOK, {"hook_event_name": "PostToolUse", "tool_name": "AskUserQuestion",
                                    "tool_input": ti, "tool_response": resp, "tool_use_id": tid})
    def ask(self, labels, answer, multi=False, notes=None):
        qs = self.questions(labels, multi)
        tid, out = self.pre(qs); self.assertEqual(out, "")
        return self.post(tid, qs, {Q: answer}, notes)

    def test_keep_answer_issues_a_keep_token(self):
        out = self.ask(["Keep F-012", "Fix F-012"], "Keep F-012")
        t = self.token(); self.assertEqual(t["op"], "keep")
        self.assertEqual(tok.keep_parts(t["reason"])[0], "F-012")
        self.assertTrue(tok.check(self.proj, "keep", None, reason="F-012")[0])
        self.assertIn("PostToolUse", out); self.assertIn("ledger keep F-012", out)
    def test_fix_answer_issues_nothing(self):
        self.assertEqual(self.ask(["Keep F-012", "Fix F-012"], "Fix F-012"), ""); self.assertIsNone(self.token())
    def test_sign_answer_binds_the_design_hash(self):
        self.ask(["Sign design", "Not yet"], "Sign design")
        t = self.token(); self.assertEqual((t["op"], t["design_hash"]), ("sign", dsb.design_hash(BASE)))
    def test_unlock_reason_from_other_or_notes(self):
        self.ask(["Unlock design", "Keep locked"], "Unlock design: add the 2017 cohort")
        self.assertEqual(self.token()["reason"], "add the 2017 cohort")
        self.ask(["Unlock design", "Keep locked"], "Unlock design", notes={Q: "state-level clusters"})
        self.assertEqual(self.token()["reason"], "state-level clusters")
    def test_unlock_without_reason_issues_nothing(self):
        out = self.ask(["Unlock design", "Keep locked"], "Unlock design")
        self.assertIsNone(self.token()); self.assertIn("no reason", out)
    def test_prefilled_answers_are_refused(self):
        qs = self.questions(["Keep F-012", "Fix F-012"])
        tid, out = self.pre(qs, answers={Q: "Keep F-012"})
        self.assertTrue(self.denied(out))
        out = self.post(tid, qs, {Q: "Keep F-012"})
        self.assertIsNone(self.token()); self.assertIn("not recorded", out)
    def test_post_without_pre_issues_nothing(self):
        qs = self.questions(["Keep F-012"])
        out = self.post("toolu_never_seen", qs, {Q: "Keep F-012"})
        self.assertIsNone(self.token()); self.assertIn("not recorded", out)
    def test_a_recorded_call_is_spent_once(self):
        qs = self.questions(["Keep F-012"])
        tid, _ = self.pre(qs); self.post(tid, qs, {Q: "Keep F-012"})
        (self.proj / tok.TOKEN_REL).unlink()
        self.post(tid, qs, {Q: "Keep F-012"}); self.assertIsNone(self.token())
    def test_multiselect_and_two_approvals_issue_nothing(self):
        out = self.ask(["Keep F-012", "Fix F-012"], "Keep F-012", multi=True)
        self.assertIsNone(self.token()); self.assertIn("one thing at a time", out)
        q2 = "Model M4 drops 2020; the main model keeps it; consequence: …; fix or keep?"
        qs = self.questions(["Keep F-012"]) + [{"question": q2, "header": "F-013", "multiSelect": False,
                                                "options": [{"label": "Keep F-013", "description": ""}]}]
        tid, _ = self.pre(qs)
        out = self.post(tid, qs, {Q: "Keep F-012", q2: "Keep F-013"})
        self.assertIsNone(self.token()); self.assertIn("one thing at a time", out)
    def test_other_tools_are_ignored(self):
        out = self.run_hook(HOOK, {"hook_event_name": "PreToolUse", "tool_name": "Bash",
                                   "tool_input": {"command": "ls"}, "tool_use_id": "x"})
        self.assertEqual(out, ""); self.assertFalse((self.proj / ".claude/state/dialog_pending.json").exists())
    def test_design_guard_protects_the_dialog_record(self):
        out = self.run_hook(GUARD, {"hook_event_name": "PreToolUse", "tool_name": "Bash",
                                    "tool_input": {"command": "echo '{}' > .claude/state/dialog_pending.json"}})
        self.assertTrue(self.denied(out))
        out = self.run_hook(GUARD, {"hook_event_name": "PreToolUse", "tool_name": "Write",
                                    "tool_input": {"file_path": str(self.proj / ".claude/state/dialog_pending.json"),
                                                   "content": "{}"}})
        self.assertTrue(self.denied(out))
    def test_chat_line_still_works(self):
        self.run_hook(HOOK, {"hook_event_name": "UserPromptSubmit", "prompt": "approve keep: F-012: my words"})
        self.assertEqual(self.token()["reason"], "F-012: my words")


if __name__ == "__main__": unittest.main()
