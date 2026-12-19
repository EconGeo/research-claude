#!/usr/bin/env python3
"""design-token.py — the author's approval, in chat or in a question dialog, becomes a one-time token.

Spec §0.3. A line `approve design sign` or `approve design unlock: <reason>` in the author's own
message issues .claude/state/design_token.json for the design block as it stands now; any other
message revokes an unused token. `pipeline.py design sign|unlock` spends it. A line
`approve sources: <id>[, <id>…]` issues the same file as a `sources` token for those ids (no design
hash), carrying each id's claim, registry-entry and source-file hashes as they stand at that message
(no token at all, with the reason in additionalContext, if they cannot be taken); `pipeline.py
sources approve <id>…` spends it only while they still match. Never blocks a prompt. Fails open on
internal error.

Approval grammar (.claude/rules/core.md rule 13): a whole line, trimmed, case-insensitive, optionally
ending in one `.`; not inside a fenced block or a `>` quote; exactly one per message.

tested: 2026-10-18, `claude -p "approve design sign"` in a scratch project wired with the seed
settings fired this hook, and the payload key `prompt` carried the message (the token file appeared).

Known limit: a prompt submitted by a nested `claude -p` fires UserPromptSubmit too, so this hook
cannot tell it from the author's; the design-guard hook refuses Bash commands that run `claude`
with an approval line.

Question dialogs (PreToolUse and PostToolUse, matcher AskUserQuestion). The author's answer in a
dialog approves too, when it has one of the fixed forms in `author_token.dialog_approval`:
`Keep F-NNN`, `Sign design`, `Unlock design: <reason>` (or the label `Unlock design` with the reason
in the dialog's notes), `Approve sources: <id>[, <id>…]`, `Approve exemplars` (bound to the norms file's
exemplar list as it stands), `Model paper: <key>`. It issues the same token with the same
bindings (design hash or source fingerprints, 30 minutes, one use). A session must not answer its
own dialog: the PreToolUse branch refuses an AskUserQuestion call that arrives with `answers` already
filled in, and records every other call's id as asked unanswered; the PostToolUse branch issues a
token only for a call so recorded, and only when the dialog carried exactly one approval answer,
from a single-select question.
tested: 2026-12-18, logging hooks in the desktop app (auto mode). The author's answer reaches
PostToolUse as `tool_input.answers` and `tool_response.answers`, keyed by question text; a typed
"Other" answer is the answer string itself. A model that pre-fills `answers` shows them in
PreToolUse's `tool_input`; the app dropped them and still asked the author (PermissionRequest carried
no answers; PostToolUse carried the author's choice, not the forged one). Headless `claude -p`
(default, auto and bypassPermissions modes) does not offer AskUserQuestion at all, so an unattended
run cannot reach this path.
Known limit: a hook the session itself wired into settings could rewrite a dialog's input; that is
the same boundary as a session unwiring design-guard, and protect-files guards the settings.

Hook Event: UserPromptSubmit|PreToolUse|PostToolUse (the last two with matcher AskUserQuestion)
"""
import datetime as dt, json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import author_token as tok
import design_block as dsb
import source_check
import journal_norms as jn

PENDING_REL = Path(".claude") / "state" / "dialog_pending.json"
EVENT = "UserPromptSubmit"

def say(text: str) -> None:
    print(json.dumps({"hookSpecificOutput": {"hookEventName": EVENT, "additionalContext": text}}))

def sources_token(root: Path, reason: str, via: str) -> int:
    """Issue a sources token bound to what the author saw: per id, the claim, registry entry and
    source file hashes as they stand at this approval. If they cannot be taken, issue no token."""
    id_list = tok.source_ids(reason)
    ids = ", ".join(id_list)
    try:
        ms = source_check.declared_manuscript(root)
        if ms is None or not ms.is_file():
            raise ValueError("no declared manuscript (CLAUDE.md `manuscript:` line)")
        prints = source_check.fingerprints(root, ms.read_text(encoding="utf-8"), id_list)
    except (ValueError, OSError, UnicodeDecodeError) as err:
        tok.revoke_unused(root)
        say(f"design-token: the author's {via} `approve sources: {ids}` issued no token: {err}. "
            "Nothing can be approved; tell the author why and let them approve again.")
        return 0
    tok.issue(root, "sources", reason, None, fingerprints=prints)
    say(f"design-token: the author approved sources {ids} in this {via}. The token is good for one "
        f"`pipeline.py sources approve` this turn, with exactly these ids: {ids}, and only while each "
        "claim, its registry entry and its source file are as they stand now.")
    return 0

def grant(root: Path, op: str, reason, via: str) -> int:
    """Issue the token for one approval, from a chat line or a dialog answer, and say so."""
    if op == "sources":
        return sources_token(root, reason, via)
    if op == "exemplars":
        j, path, norms, probs = jn.load(root)
        probs = probs or jn.list_problems(root, norms)
        if probs:
            tok.revoke_unused(root)
            say(f"design-token: the author's {via} `approve exemplars` issued no token: " + "; ".join(probs)
                + ". Fix the Exemplars table, show it to the author and ask again.")
            return 0
        keys = jn.exemplar_keys(norms)
        tok.issue(root, "exemplars", None, jn.exemplars_hash(keys))
        say(f"design-token: the author approved the {len(keys)}-paper exemplar list for {j} in this {via}. The token is good "
            "for one `pipeline.py norms approve-exemplars` this turn, for the list exactly as it stands: " + ", ".join(keys) + ".")
        return 0
    if op == "model":
        tok.issue(root, "model", reason, None)
        say(f"design-token: the author picked {reason} as the model paper in this {via}. The token is good for one "
            f"`pipeline.py norms approve-model {reason}` this turn.")
        return 0
    if op == "keep":
        fid, words = tok.keep_parts(reason)
        tok.issue(root, "keep", reason, None)
        say(f"design-token: the author kept finding {fid} in this {via}, in their own words: {words!r}. The token is good "
            f"for one `pipeline.py ledger keep {fid}` this turn; the ledger records those words verbatim.")
        return 0
    ms = dsb.manuscript_path(root)
    tok.issue(root, op, reason, dsb.design_hash(ms.read_text()) if ms and ms.exists() else None)
    say(f"design-token: the author approved `design {op}` in this {via}. The token is good for one "
        "`pipeline.py design " + op + "` this turn, for the design block exactly as it stands now."
        + (f" Pass --reason exactly: {reason!r}." if op == "unlock" else ""))
    return 0

def _pending(root: Path) -> dict:
    p = root / PENDING_REL
    try:
        d = json.loads(p.read_text()) if p.exists() else {}
    except (ValueError, OSError):
        d = {}
    return d if isinstance(d, dict) else {}

def _save_pending(root: Path, d: dict) -> None:
    p = root / PENDING_REL
    p.parent.mkdir(parents=True, exist_ok=True)
    recent = sorted(d.items(), key=lambda kv: kv[1])[-50:]          # the 50 most recent calls
    p.write_text(json.dumps(dict(recent), indent=2) + "\n")

def dialog_pre(payload: dict, root: Path) -> int:
    """A dialog must reach the author unanswered: refuse pre-filled answers, record the call id."""
    ti = payload.get("tool_input") or {}
    if ti.get("answers"):
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
            "permissionDecisionReason": "design-token: a session never fills in a dialog's answers; ask the "
            "question with no `answers` field and let the author choose."}}))
        return 0
    tid = payload.get("tool_use_id")
    if tid:
        d = _pending(root); d[tid] = dt.datetime.now(dt.timezone.utc).isoformat(); _save_pending(root, d)
    return 0

def dialog_post(payload: dict, root: Path) -> int:
    """Issue a token for exactly one approval answer in a dialog the PreToolUse branch saw unanswered."""
    global EVENT
    EVENT = "PostToolUse"
    ti = payload.get("tool_input") or {}
    resp = payload.get("tool_response") if isinstance(payload.get("tool_response"), dict) else {}
    answers = resp.get("answers") or ti.get("answers") or {}
    notes_by_q = resp.get("annotations") or ti.get("annotations") or {}
    found, multi = [], []
    for q in ti.get("questions") or []:
        text = q.get("question", "")
        ans = answers.get(text) if isinstance(answers, dict) else None
        if not isinstance(ans, str):
            continue
        note = notes_by_q.get(text) if isinstance(notes_by_q, dict) else None
        note = note.get("notes") if isinstance(note, dict) else None
        a = tok.dialog_approval(ans, text, note)
        if a is None and tok.DIALOG_UNLOCK_RE.match(" ".join(ans.split())):
            say("design-token: the author chose `Unlock design` with no reason, so no token was issued. Ask "
                "again; the author types the reason (`Unlock design: <reason>` under Other, or in the notes).")
            return 0
        if a is not None:
            (multi if q.get("multiSelect") else found).append(a)
    if not found and not multi:
        return 0
    tid = payload.get("tool_use_id"); d = _pending(root)
    if not tid or tid not in d:
        say("design-token: this dialog's approval issued no token: the dialog was not recorded as asked "
            "unanswered (design-token.py must be wired on PreToolUse for AskUserQuestion too).")
        return 0
    d.pop(tid); _save_pending(root, d)
    if multi or len(found) != 1:
        say("design-token: no token: a dialog approves one thing at a time, from a single-select question. "
            "Ask each approval as its own question.")
        return 0
    op, reason = found[0]
    return grant(root, op, reason, "dialog answer")

def main() -> int:
    payload = json.load(sys.stdin)
    root = Path(os.environ.get("CLAUDE_PROJECT_DIR", "")).resolve()
    if not (root / "CLAUDE.md").exists():
        return 0
    event = payload.get("hook_event_name", "UserPromptSubmit")
    if event in ("PreToolUse", "PostToolUse"):
        if payload.get("tool_name") != "AskUserQuestion":
            return 0
        return dialog_pre(payload, root) if event == "PreToolUse" else dialog_post(payload, root)
    found = tok.approval(payload.get("prompt", ""))
    if found is None:
        tok.revoke_unused(root); return 0
    op, reason = found
    return grant(root, op, reason, "message")

if __name__ == "__main__":
    try: sys.exit(main())
    except Exception: sys.exit(0)
