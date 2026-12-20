#!/usr/bin/env python3
"""premise_review_sim.py — stand in for a premise-critic review (plan 2026-12-18, A4) in tests.

`simulate_premise_review(root)` writes what a real dispatch leaves behind: the read receipt
hooks/read-gate.py records when premise-critic reads the whole registry and the manuscript's front
matter through the design: block, a report with a verdict and two searches per registered premise,
and then runs `pipeline.py premise review`. Tests about other gates call it right before `design sign`;
the review's own refusals are tested in test_premise_gate.py without it.

CLI (tests/run_fixture.sh): premise_review_sim.py ROOT
"""
import json, pathlib, subprocess, sys
ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT / "scripts") not in sys.path: sys.path.insert(0, str(ROOT / "scripts"))
import design_block as dsb, premise_registry as pr, read_receipts as rr

REPORT_REL = "quality_reports/reviews/premise-critic_2000-01-01.md"

def write_receipt(root, files, agent_id="simulated"):
    """A premise-critic read of each (path, (lo, hi)) now, of the file's current bytes."""
    root = pathlib.Path(root); rec = {"agent_type": pr.REVIEWER, "agent_id": agent_id, "files": {}}
    for path, (lo, hi) in files:
        rec["files"][path.relative_to(root).as_posix()] = {rr.sha256(path): {"kind": "text", "events": [{"at": rr.now(), "lines": [lo, hi]}]}}
    d = root / rr.READS_REL / pr.REVIEWER; d.mkdir(parents=True, exist_ok=True)
    (d / f"{agent_id}_{len(list(d.iterdir()))}.json").write_text(json.dumps(rec))

def report_text(ids, verdicts=None, unregistered="none", searches=2):
    verdicts = verdicts or {}; out = ["# Premise review (simulated)", ""]
    places = ["zotero", "archive", "web"]
    for pid in ids:
        out += [f"## {pid}", f"VERDICT {pid}: {verdicts.get(pid, 'CONFIRMED')}"]
        out += [f"SEARCH {pid} {places[i]}: query {i} → found nothing against it" for i in range(searches)]
        out.append("")
    return "\n".join(out + ["## Unregistered premises", f"UNREGISTERED: {unregistered}", ""])

def simulate_premise_review(root, verdicts=None, unregistered="none", record=True):
    """Returns (rc, output) of `premise review`, or (0, '') when there is no registry to review."""
    root = pathlib.Path(root); reg = root / pr.PREMISES_REL
    if not reg.is_file(): return 0, ""
    import pipeline as pl
    try: ms = pl.declared_manuscript(root)
    except SystemExit: return 0, ""
    files = [(reg, (1, rr.text_line_count(reg)))]
    span = dsb.design_span(ms.read_text())
    if span is not None: files.append((ms, (1, span[1])))
    write_receipt(root, files)
    rep = root / REPORT_REL; rep.parent.mkdir(parents=True, exist_ok=True)
    rep.write_text(report_text([r["id"] for r in pr.rows(reg)], verdicts, unregistered))
    if not record: return 0, ""
    p = subprocess.run([sys.executable, str(ROOT / "scripts" / "pipeline.py"), "--root", str(root), "premise", "review",
                        "--report", REPORT_REL], capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr

if __name__ == "__main__":
    rc, out = simulate_premise_review(pathlib.Path(sys.argv[1]).resolve())
    print(out.strip() or "no premise registry — nothing to review"); sys.exit(rc)
