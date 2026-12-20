# 2026-12-18 — Dialog answers are approvals

**Author ruling, 2026-12-17 (NAR Phase 2):** "Buttons are the approval." Typing `approve keep: F-NNN: <words>`
and `approve design unlock: <reason>` lines was too cumbersome. Brief: `~/.claude/.planning/2026-12-17_button_approvals_brief.md`.

## Payload test (tested: 2026-12-18)

Logging hooks (PreToolUse, PermissionRequest, PostToolUse on AskUserQuestion) in the desktop app, auto mode:

- The author's answer reaches **PostToolUse** as `tool_input.answers` and `tool_response.answers`, keyed by
  the question text. A typed "Other" answer is the answer string itself.
- A model that **pre-fills** `answers` shows them in PreToolUse's `tool_input`. The app dropped them, still
  asked the author (PermissionRequest carried no answers), and PostToolUse carried the author's choice
  (`Fix F-998`), not the forged one (`Keep F-998`).
- **Headless** `claude -p` in default, auto and bypassPermissions modes does not offer AskUserQuestion at all
  (three runs; the tool was absent from the session), so an unattended run cannot reach this path.

## What landed

- `author_token.dialog_approval`: fixed labels `Keep F-NNN`, `Sign design`, `Unlock design: <reason>` (or
  the label with the reason in the notes), `Approve sources: <ids>`.
- `hooks/design-token.py` gains PreToolUse/PostToolUse branches (matcher AskUserQuestion). Pre refuses a
  call with pre-filled answers and records the call id; Post issues a token only for a recorded call,
  exactly one approval answer, single-select. Same token, same bindings (design hash, source fingerprints,
  30 minutes, one use). Typed lines remain as the fallback.
- `design-guard.py` protects `.claude/state/dialog_pending.json`.
- Seed settings and `wire_guard_hooks.py` wire the two branches; rules `core.md` 13 and 17, `agents.md` §6,
  `quarto-word.md`, `skills/analyze`, the ledger template and pipeline messages name the dialog.
- Tests: `tests/test_dialog_approval.py`.

## What could not be made safe

- A hook the session itself wires into settings could rewrite a dialog's input. That is the same boundary
  as a session unwiring design-guard; protect-files guards the settings files.
- A keep's recorded "own words" are now the session-written question plus the author's chosen label and
  notes, not words the author typed. This is the author's choice.
- **Paper projects pick the dialog path up only after their `.claude/settings.json` is re-wired**
  (`apply.sh --link`, which runs `wire_guard_hooks.py`). Until then a dialog answer issues no token and the
  typed line still works.
