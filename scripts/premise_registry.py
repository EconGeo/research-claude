#!/usr/bin/env python3
"""premise_registry.py — the premise registry and the premise gate (plan 2026-12-18, items A1–A3).

`quality_reports/premises.md` holds one row per factual premise the design rests on: each unit's
treatment status, each event date, each data-coverage fact, each institutional rule the
identification uses. It is written only through `pipeline.py premise add|challenge|verify`
(design-guard and protect-files deny every other write), like the finding ledger.

Evidence is one of, `;`-separated:
  - `src:<id>` — a row of quality_reports/sources.csv whose `sentence` source_check finds verbatim and
    once in its local `file`, with a `page` or `label` to locate it;
  - `chunk:<label> = <value>` — a chunk label in the manuscript or an `explorations/` .qmd, and the
    value it printed.
A sentence from a plan, memo, handoff or earlier prose is never evidence: nothing else parses.

A premise needs a recorded challenge (a search for evidence against it) before it can be VERIFIED
when its kind is `treatment` or its claim says something is untreated, unaffected, unchanged, absent,
a control/comparison/placebo, or did not happen. A challenge records at least two searches from two
different places (zotero, web, archive, data, other), each with its query and what it found, and a
verdict. A `contradicted` verdict makes the row CONTRADICTED for good — the design drops or replaces
the premise; a CONTRADICTED row is never verified — and files a standalone question for the author.

An independent premise-critic (A4) runs its own searches against every premise before `design sign`;
`pipeline.py premise review` records its report (refused without the critic's read receipt for the whole
registry and the design: block), bound to both as they stand. The gate wants that review fresh, every
premise CONFIRMED and nothing left unregistered.

The gate (`gate_problems`) is what `design sign`, the `premises` predicate (`pre coder`,
`post strategist`) and commit-check read. Stdlib only, Python 3.9.
"""
from __future__ import annotations
import datetime as dt, glob, re
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import findings_ledger as fl
import design_block as dsb
import source_check as sc

PREMISES_REL = Path("quality_reports") / "premises.md"
COLS = ["id", "added", "kind", "claim", "status", "evidence", "challenge", "checked"]
KINDS = ("treatment", "date", "coverage", "rule", "other")
STATUSES = ("UNVERIFIED", "VERIFIED", "CONTRADICTED")
SEARCH_PLACES = ("zotero", "web", "archive", "data", "other")
VERDICTS = ("upheld", "contradicted")
REQUIRED_KINDS = ("treatment", "date")   # the design names at least the treatment status and the windows
_ID = re.compile(r"^P-(\d{3,})$")
_NEGATIVE = re.compile(
    r"\b(un(?:treated|affected|changed|exposed)|absent|no\s+(?:event|change|policy|rule|treatment|exposure|announcement)"
    r"|not\s+(?:treated|affected|changed|exposed|subject)|never|did\s+not|does\s+not|placebo|control|comparison|clean)\b", re.I)
_DATE = re.compile(r"\b(\d{4}-\d{2}(?:-\d{2})?)\b")
_ASSUMED = re.compile(r"\bASSUMED\b")

TEMPLATE = """# Premise registry

Written only by `pipeline.py premise add|challenge|verify` (plan 2026-12-18, A1–A3). One row per factual
premise the design rests on. `kind`: treatment · date · coverage · rule · other. `status`: UNVERIFIED ·
VERIFIED · CONTRADICTED. `evidence`: `src:<sources.csv id>` (found verbatim by source_check) or
`chunk:<label> = <printed value>`; a plan, memo or earlier prose is never evidence. `challenge`: the
searches run against the premise (place: query → found) and the verdict. The design names the premises
it rests on in `design.premises`; `design sign`, `pre coder` and commit-check refuse while any is not VERIFIED.

| id | added | kind | claim | status | evidence | challenge | checked |
|---|---|---|---|---|---|---|---|
"""

def today() -> str:
    return dt.date.today().isoformat()

# ── file I/O (the finding ledger's table format) ───────────────────────────
def rows(path) -> List[Dict[str, str]]:
    path = Path(path)
    if not path.exists(): return []
    return [r for _, r in fl._parse(path, COLS)[1]]

def by_id(path) -> Dict[str, Dict[str, str]]:
    return {r["id"]: r for r in rows(path)}

def add(path, kind: str, claim: str) -> str:
    path = Path(path)
    if kind not in KINDS: raise ValueError(f"kind must be one of {', '.join(KINDS)}")
    if not claim.strip(): raise ValueError("a premise needs a claim")
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True); path.write_text(TEMPLATE)
    nums = [int(m.group(1)) for r in rows(path) if (m := _ID.match(r["id"]))]
    pid = f"P-{max(nums, default=0) + 1:03d}"
    txt = path.read_text()
    if not txt.endswith("\n"): txt += "\n"
    path.write_text(txt + fl._row_line([pid, today(), kind, claim, "UNVERIFIED", "", "", ""]) + "\n")
    return pid

def update(path, pid: str, **fields: str) -> None:
    path = Path(path)
    lines, parsed = fl._parse(path, COLS)
    for i, r in parsed:
        if r["id"] == pid:
            r.update(fields); lines[i] = fl._row_line([r[c] for c in COLS]); path.write_text("\n".join(lines)); return
    raise KeyError(pid)

# ── rules ───────────────────────────────────────────────────────────────────
def needs_challenge(row: Dict[str, str]) -> bool:
    return row.get("kind") == "treatment" or bool(_NEGATIVE.search(row.get("claim", "")))

def challenge_text(searches: List[Tuple[str, str, str]], verdict: str) -> str:
    return " ¦ ".join(f"{p}: {q} → {f}" for p, q, f in searches) + f" ¦ verdict: {verdict}"

def challenge_verdict(cell: str) -> Optional[str]:
    m = re.search(r"verdict:\s*(upheld|contradicted)\s*$", cell or "")
    return m.group(1) if m else None

def challenge_problems(searches: List[Tuple[str, str, str]], verdict: str) -> List[str]:
    probs = []
    if verdict not in VERDICTS: probs.append(f"--verdict must be one of {', '.join(VERDICTS)}")
    bad = [p for p, _, _ in searches if p not in SEARCH_PLACES]
    if bad: probs.append(f"search place(s) {', '.join(bad)} not one of {', '.join(SEARCH_PLACES)}")
    if any(not q.strip() or not f.strip() for _, q, f in searches):
        probs.append("every search records its query and what it found")
    if len(searches) < 2 or len({p for p, _, _ in searches}) < 2:
        probs.append("a challenge records at least two searches in two different places (e.g. zotero and web, or archive and data)")
    return probs

# pipeline.py replaces this with its own chunk_labels (all three Quarto label spellings); the default
# reads `#| label:` lines only, for a caller that imports this module alone.
label_fn = lambda f: re.findall(r"^#\|\s*label:\s*([A-Za-z0-9_.-]+)\s*$", f.read_text(errors="ignore"), re.M)

def _chunk_labels(root: Path, ms: Optional[Path]) -> set:
    files = ([ms] if ms and ms.exists() else []) + [Path(p) for p in glob.glob(str(root / "explorations" / "**" / "*.qmd"), recursive=True)]
    return {l for f in files for l in label_fn(f)}

def source_evidence_problem(root: Path, ref: str) -> Optional[str]:
    """None when sources.csv row `ref` has a sentence found verbatim once in its local file, and a page
    or label that locates it; otherwise why not. Fails closed: a file not on this machine fails."""
    reg_rows, err = sc._read_rows(root / sc.REGISTRY_REL, "id")
    if err: return f"src:{ref}: sources.csv unusable ({err})"
    entry = {r["id"]: r for r in reg_rows}.get(ref)
    if entry is None: return f"src:{ref}: no row {ref} in {sc.REGISTRY_REL}"
    if not ((entry.get("page") or "").strip() or (entry.get("label") or "").strip()):
        return f"src:{ref}: the source row gives no page or label — a quote must be located"
    sent = (entry.get("sentence") or "").strip()
    if not sent: return f"src:{ref}: the source row has no sentence"
    fname = entry.get("file") or ""
    if not fname or not sc.inside_project(fname): return f"src:{ref}: file must be a path inside the project"
    path = root / fname
    if not path.is_file(): return f"src:{ref}: source file {fname} is not on this machine — premise evidence must be checkable here"
    ok, text = sc._source_text(path, sc._cleanup_rules(entry), {})
    if not ok: return f"src:{ref}: cannot read {fname}: {text}"
    status, _parts, reason = sc.find_parts(text, sent)
    return None if status == "ok" else f"src:{ref}: the sentence is not found verbatim once in {fname} ({reason})"

def evidence_problems(root: Path, ms: Optional[Path], evidence: str) -> List[str]:
    items = [e.strip() for e in (evidence or "").split(";") if e.strip()]
    if not items: return ["no evidence — give `src:<sources.csv id>` or `chunk:<label> = <printed value>`"]
    probs: List[str] = []; labels = None
    for it in items:
        if it.startswith("src:"):
            p = source_evidence_problem(root, it[4:].strip())
            if p: probs.append(p)
        elif it.startswith("chunk:"):
            m = re.match(r"^chunk:\s*([A-Za-z0-9_.-]+)\s*=\s*(\S.*)$", it)
            if not m: probs.append(f"{it!r}: write `chunk:<label> = <the value it printed>`"); continue
            labels = _chunk_labels(root, ms) if labels is None else labels
            if m.group(1) not in labels:
                probs.append(f"chunk:{m.group(1)} is not a chunk label in the manuscript or an explorations/ .qmd")
        else:
            probs.append(f"{it!r} is not evidence — a plan, memo, handoff or earlier prose is traced to its source "
                         "(`src:<id>`) or to a chunk that printed it (`chunk:<label> = <value>`)")
    return probs

def verify_problems(root: Path, ms: Optional[Path], row: Dict[str, str], evidence: str) -> List[str]:
    if row["status"] == "CONTRADICTED":
        return [f"{row['id']} is CONTRADICTED — it is never verified; change the design and register the corrected premise"]
    probs = evidence_problems(root, ms, evidence)
    if needs_challenge(row):
        v = challenge_verdict(row.get("challenge", ""))
        if v is None:
            probs.append(f"{row['id']} needs a recorded challenge first (`premise challenge {row['id']} --search PLACE QUERY FOUND ... "
                         "--verdict upheld|contradicted`): its kind is treatment or it claims something is untreated, unaffected, "
                         "unchanged, absent or did not happen")
    return probs

# ── the gate ────────────────────────────────────────────────────────────────
def named_premises(design_text: str) -> Optional[List[str]]:
    d = dsb.design_dict(design_text)
    if d is None: return None
    v = d.get("premises")
    if isinstance(v, list): return [str(x).strip() for x in v if str(x).strip()]
    if isinstance(v, str) and v.strip(): return [s.strip() for s in v.split(",") if s.strip()]
    return []

def _dates_overlap(a: str, b: str) -> bool:
    return a == b or (len(a) == 7 and b.startswith(a)) or (len(b) == 7 and a.startswith(b))

_RANGE = re.compile(r"\d{4}-\d{2}(?:-\d{2})?\s*(?:\.\.|/|–|—|\bto\b|\bthrough\b)\s*\d{4}-\d{2}", re.I)
_FULL_DATE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")

def _placebo_leaves(node) -> List[str]:
    """Every string in a model entry (nested dicts and lists included) that mentions a placebo."""
    if isinstance(node, dict): return [s for k, v in node.items() for s in _placebo_leaves(v) + _placebo_leaves(k)]
    if isinstance(node, (list, tuple)): return [s for v in node for s in _placebo_leaves(v)]
    return [str(node)] if node is not None and "placebo" in str(node).lower() else []

def placebo_problems(design_text: str, reg: Dict[str, Dict[str, str]]) -> List[str]:
    """A placebo date that falls on a VERIFIED event date.

    An event is a single day (YYYY-MM-DD) asserted by a dated premise that is not negative and does not
    describe a window or range (fit/reference/post windows are boundaries, not events). A placebo date is a
    date written in the same field of a model entry as the word placebo, so a model that mentions placebo
    outcomes or placebo tests is not compared on its unrelated window fields (fix 2026-12-19: the old check
    matched every date in any model mentioning placebo against every verified date, windows included)."""
    events = []
    for r in reg.values():
        if r["kind"] == "date" and r["status"] == "VERIFIED" and not _NEGATIVE.search(r["claim"]) \
                and not _RANGE.search(r["claim"]):
            events += [(d, r["id"]) for d in _FULL_DATE.findall(r["claim"])]
    models = (dsb.design_dict(design_text) or {}).get("models") or {}
    probs = []
    for mid, m in (models.items() if isinstance(models, dict) else []):
        for leaf in _placebo_leaves(m):
            for d in _DATE.findall(leaf):
                for ev, pid in events:
                    if _dates_overlap(d, ev):
                        probs.append(f"model {mid} is a placebo but its date {d} is the event date {ev} of {pid} — a placebo date must not be an event")
    return sorted(set(probs))

def gate_problems(root: Path, ms: Optional[Path], design_text: Optional[str], exempt: bool = False) -> List[str]:
    """Why the design's premises do not stand. Empty list = the gate passes.

    With a design: block, the block's `premises:` list must name registered premises covering the
    treatment status and the dates, each VERIFIED with evidence that still checks; the block may hold
    no ASSUMED placeholder; no placebo model may sit on a verified event date. A design-exempt paper
    has no block to name them, so every registered premise must be VERIFIED and the registry must
    cover the treatment status and the dates (author decision D2, 2026-12-18: no exemption). Either way a
    fresh premise-critic review must find every premise CONFIRMED and none unregistered (A4)."""
    path = root / PREMISES_REL; reg = by_id(path); probs: List[str] = []
    block = dsb.design_block(design_text) if design_text is not None else None
    if block is None:
        if not exempt: return ["no design: block to name the premises it rests on"]
        ids = list(reg)
        if not ids: return [f"no premise registry ({PREMISES_REL}) — register the treatment status and event dates "
                            "with `pipeline.py premise add` (applies to design-exempt papers too)"]
    else:
        if _ASSUMED.search(block):
            probs.append("the design: block still holds an ASSUMED placeholder — register it as a premise and verify it")
        ids = named_premises(design_text) or []
        if not ids:
            return probs + ["design.premises is missing or empty — list the premise ids (P-NNN) the design rests on: "
                            "each unit's treatment status, each event and window date, coverage facts and the rules used"]
        for pid in ids:
            if pid not in reg: probs.append(f"design.premises names {pid}, which is not in {PREMISES_REL}")
    named = [reg[p] for p in ids if p in reg]
    kinds = {r["kind"] for r in named}
    for k in REQUIRED_KINDS:
        if k not in kinds:
            probs.append(f"no {k} premise is named — the {'treatment status of the treated and comparison units' if k == 'treatment' else 'event and window dates'} must be registered and verified")
    for r in named:
        if r["status"] == "CONTRADICTED":
            probs.append(f"{r['id']} is CONTRADICTED ({r['claim']}) — every model resting on it stops; the author decides how the design changes")
        elif r["status"] != "VERIFIED":
            probs.append(f"{r['id']} is {r['status']}: {r['claim']}")
        else:
            ev = evidence_problems(root, ms, r["evidence"])
            if ev: probs.append(f"{r['id']} evidence no longer checks: " + "; ".join(ev))
            if needs_challenge(r) and challenge_verdict(r["challenge"]) != "upheld":
                probs.append(f"{r['id']} is VERIFIED without an upheld challenge")
    if block is not None: probs += placebo_problems(design_text, reg)
    probs += review_problems(root, design_text if block is not None else None)
    return probs

# ── the premise-critic's review (A4) ────────────────────────────────────────
# The session saves the premise-critic's report and records it with `pipeline.py premise review`. The
# record binds the review to the registry's bytes and the design: block as they stood: any later change
# to either makes it stale, and the gate wants a fresh one. A record is accepted only when the read
# receipts (hooks/read-gate.py → read_receipts.py) show a premise-critic read the whole registry and the
# front matter through the design: block, so a review cannot be written by the session itself.
REVIEW_REL = Path("quality_reports") / "premise_review.json"
REVIEWER = "premise-critic"
REVIEW_VERDICTS = ("CONFIRMED", "CONTRADICTED", "UNSUPPORTED")
_VERDICT_LINE = re.compile(r"^VERDICT\s+(P-\d{3,}):\s*(CONFIRMED|CONTRADICTED|UNSUPPORTED)\b", re.M)
_SEARCH_LINE = re.compile(r"^SEARCH\s+(P-\d{3,})\s+([a-z]+):\s*(\S.*?)\s*→\s*(\S.*)$", re.M)
_UNREG_LINE = re.compile(r"^UNREGISTERED:\s*(\S.*)$", re.M)
_REPORT_NAME = re.compile(r"^premise-critic_\d{4}-\d{2}-\d{2}[A-Za-z0-9_.-]*\.md$")

def _sha(p: Path) -> str:
    import hashlib
    return hashlib.sha256(p.read_bytes()).hexdigest()

def parse_review(report: str) -> Tuple[Dict[str, str], Dict[str, List[Tuple[str, str, str]]], List[str]]:
    """(verdict per premise, searches per premise, unregistered premises — [] for `none`)."""
    verdicts: Dict[str, str] = {}
    for pid, v in _VERDICT_LINE.findall(report): verdicts.setdefault(pid, v)
    searches: Dict[str, List[Tuple[str, str, str]]] = {}
    for pid, place, q, f in _SEARCH_LINE.findall(report): searches.setdefault(pid, []).append((place, q, f))
    unreg = [u.strip() for u in _UNREG_LINE.findall(report) if u.strip().rstrip(".").lower() != "none"]
    return verdicts, searches, unreg

def review_record_problems(root: Path, ms: Optional[Path], report_rel: str) -> Tuple[List[str], Optional[dict]]:
    """Why `premise review --report` refuses (problems, None), or ([], the record to write)."""
    import read_receipts as rr
    rep = root / report_rel; reg_path = root / PREMISES_REL
    if not _REPORT_NAME.match(rep.name) or rep.parent != root / "quality_reports" / "reviews" or not rep.is_file():
        return [f"--report must be an existing quality_reports/reviews/premise-critic_<YYYY-MM-DD>.md"], None
    if not reg_path.is_file(): return [f"no premise registry ({PREMISES_REL}) to review"], None
    reg = rows(reg_path)
    if not reg: return ["the premise registry has no rows to review"], None
    verdicts, searches, unreg = parse_review(rep.read_text(errors="ignore"))
    probs: List[str] = []
    for r in reg:
        pid = r["id"]
        if pid not in verdicts:
            probs.append(f"no `VERDICT {pid}:` line — every registered premise needs a verdict (re-dispatch the critic on the rest)"); continue
        s = searches.get(pid, [])
        bad = challenge_problems(s, "upheld")
        if bad: probs.append(f"{pid}: the critic's own searches — " + "; ".join(bad))
    if not _UNREG_LINE.search(rep.read_text(errors="ignore")):
        probs.append("no `UNREGISTERED:` line — the critic lists premises nobody registered, or writes `UNREGISTERED: none`")
    text = ms.read_text() if ms and ms.exists() else None
    span = dsb.design_span(text) if text is not None else None
    read_probs, _ = rr.coverage(root, REVIEWER, reg_path, "text", "")
    probs += read_probs
    if span is not None:
        mp, _ = rr.coverage(root, REVIEWER, ms, "text", "", need=(1, span[1]))
        probs += [p.replace("the score waits for a full read", "the review waits for a full read of the front matter "
                            "through the design: block") for p in mp]
    if probs: return probs, None
    return [], {"registry_sha256": _sha(reg_path), "design_hash": dsb.design_hash(text) if text is not None else None,
                "report": rep.relative_to(root).as_posix(), "verdicts": verdicts, "unregistered": unreg,
                "at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}

def review_problems(root: Path, design_text: Optional[str]) -> List[str]:
    """The gate's A4 half: a premise-critic review covers the registry and the design: block as they
    stand, every premise is CONFIRMED and nothing is left unregistered."""
    import json
    fix = ("dispatch premise-critic, save its report to quality_reports/reviews/premise-critic_<date>.md, then "
           "`pipeline.py premise review --report <that path>`")
    try: rec = json.loads((root / REVIEW_REL).read_text())
    except (OSError, ValueError): rec = None
    if not isinstance(rec, dict): return ["no premise-critic review recorded — " + fix]
    reg_path = root / PREMISES_REL
    if not reg_path.is_file() or rec.get("registry_sha256") != _sha(reg_path):
        return [f"the premise registry changed after the premise-critic review of {str(rec.get('at'))[:10]} — " + fix]
    dh = dsb.design_hash(design_text) if design_text is not None else None
    if rec.get("design_hash") != dh:
        return [f"the design: block changed after the premise-critic review of {str(rec.get('at'))[:10]} — " + fix]
    if not (root / str(rec.get("report", ""))).is_file():
        return [f"the recorded premise-critic report {rec.get('report')} no longer exists — " + fix]
    probs = []
    for pid, v in sorted((rec.get("verdicts") or {}).items()):
        if v == "CONTRADICTED":
            probs.append(f"premise-critic found {pid} CONTRADICTED — record it (`premise challenge {pid} ... --verdict contradicted`, "
                         "quoting the critic's source) and put the design change to the author")
        elif v == "UNSUPPORTED":
            probs.append(f"premise-critic found {pid} UNSUPPORTED — trace it to a source it can read (`premise verify` with new "
                         "evidence) or drop it from the design, then re-run the review")
    for u in rec.get("unregistered") or []:
        probs.append(f"premise-critic found an unregistered premise: {u} — `premise add` it, verify it, name it in "
                     "design.premises, then re-run the review")
    return probs

def registered_problems(root: Path) -> List[str]:
    """`/strategize`'s exit before a design: block exists: the premises are registered (treatment status
    and dates at least) and none is CONTRADICTED. Verification follows, before `design sign`."""
    reg = rows(root / PREMISES_REL); kinds = {r["kind"] for r in reg}
    probs = [f"no {k} premise registered — `pipeline.py premise add --kind {k} --claim ...` for each one the strategy rests on"
             for k in REQUIRED_KINDS if k not in kinds]
    probs += [f"{r['id']} is CONTRADICTED ({r['claim']}) — the strategy cannot rest on it" for r in reg if r["status"] == "CONTRADICTED"]
    return probs

def evidence_gate(root: Path, ms: Optional[Path]) -> List[str]:
    """commit-check: every VERIFIED premise's `src:` evidence must still pass source_check."""
    out = []
    for r in rows(root / PREMISES_REL):
        if r["status"] != "VERIFIED": continue
        for it in [e.strip() for e in r["evidence"].split(";") if e.strip().startswith("src:")]:
            p = source_evidence_problem(root, it[4:].strip())
            if p: out.append(f"premise {r['id']}: {p}")
    return out
