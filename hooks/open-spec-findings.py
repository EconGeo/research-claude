#!/usr/bin/env python3
"""open-spec-findings.py — SessionStart: show the author every open model-specification finding.

Author ruling 2026-12-11 (core rule 17). Prints, for the paper in the working directory, each open
`spec` row of quality_reports/findings_ledger.md in plain words — id, age in days, model, one line —
and lists unclassified legacy rows as "classify these". A finding open more than 7 days blocks
commits (`pipeline.py commit-check`); this hook only shows. Silent when there is nothing to show or
no ledger. Never blocks a session. Fails open.

Hook Event: SessionStart
"""
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import findings_ledger as fl

MAX_DAYS = 7   # keep in step with pipeline.SPEC_MAX_DAYS

def one_line(text: str, n: int = 220) -> str:
    t = " ".join(text.split())
    return t if len(t) <= n else t[: n - 1] + "…"

def main() -> int:
    root = Path(os.environ.get("CLAUDE_PROJECT_DIR", "")).resolve()
    path = root / fl.LEDGER_REL
    if not path.exists():
        return 0
    spec, unc = fl.open_spec(path), fl.unclassified(path)
    if not spec and not unc:
        return 0
    lines = []
    if spec:
        lines.append(f"Open model-specification findings ({len(spec)}). Put each to the author as one standalone fix-or-keep question "
                     "(core rule 17); never close one by a wording change.")
        for r in spec:
            age = fl.age_days(r)
            flag = f" — OVERDUE, blocks commits (over {MAX_DAYS} days)" if age > MAX_DAYS else ""
            lines.append(f"- {r['id']}, open {age} day{'s' if age != 1 else ''}{flag}; model {r.get('model') or r['location']}: {one_line(r['finding'])}")
    if unc:
        lines.append("Classify these findings (`pipeline.py ledger classify ID spec|text`): " + ", ".join(r["id"] for r in unc))
    body = "\n".join(lines)
    print(json.dumps({"systemMessage": body,
                      "hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": "## Open spec findings\n\n" + body}}))
    return 0

if __name__ == "__main__":
    try: sys.exit(main())
    except Exception: sys.exit(0)
