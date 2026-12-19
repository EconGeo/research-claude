#!/usr/bin/env python3
"""journal_norms.py — the target journal's norms file and its approval (plan 2026-12-18, B1–B3).

The project CLAUDE.md declares `target-journal: <name>` (one line). `/write norms` measures eight recent
articles from that journal (author decision D3, 2026-12-18) into
`quality_reports/references/<slug>_section_norms.md`, written from
`.claude/skills/write/templates/journal-norms.md`. The author approves the exemplar list before it is
measured and picks a model paper among the exemplars (D3b); `pre writer` refuses until all of this stands.

The file's machine part (everything else in it is guidance for the writer and the critic):

    journal: <name, as on the target-journal line>
    measured: YYYY-MM-DD

    ## Exemplars
    | key | citation | why chosen | depth |      depth: `full`, or `partial: <what was not read>`
    ## Measures
    | measure | <key> | <key> | ... |            one column per exemplar; a cell is a number or n/a
    ## Section order
    order: introduction, literature, ...        section types (SECTION_TYPES), in the journal's usual order

Ranges are computed here from the per-paper cells — never typed — so a range cannot be labelled a median.
The approval is `quality_reports/journal_norms_approval.json`, written only by `pipeline.py norms
approve-exemplars|approve-model` with the author's token (design-token.py; core rule 13).
Stdlib only, Python 3.9.
"""
from __future__ import annotations
import datetime as dt, hashlib, json, re, statistics
from pathlib import Path
from typing import Dict, List, Optional, Tuple

NORMS_DIR_REL = Path("quality_reports") / "references"
APPROVAL_REL = Path("quality_reports") / "journal_norms_approval.json"
EXEMPLARS_REQUIRED = 8          # author decision D3
MIN_VALUES = 6                  # a measure needs a number for at least this many exemplars
MAX_AGE_DAYS = 365              # B3: a norms file over 12 months old warns
FAR = 1.5                       # D4: beyond 1.5x the exemplars' maximum (or below min/1.5) fails the stage
MEASURES = ("total_pages", "appendix_pages", "abstract_words", "intro_words", "intro_numbers",
            "body_exhibits", "appendix_exhibits")
# Heading -> section type. Tested in this order; the first match wins ("Data and Methodology" is data).
SECTION_TYPES: List[Tuple[str, "re.Pattern[str]"]] = [(n, re.compile(p, re.I)) for n, p in (
    ("introduction", r"^introduction\b"),
    ("conclusion", r"conclu"),
    ("robustness", r"robust|additional\s+analys|sensitivity|falsification|placebo"),
    ("results", r"results|findings|empirical\s+analysis"),
    ("data", r"^data\b|\bdata\b|sample|descriptive"),
    ("method", r"method|empirical\s+(?:strategy|model|approach|specification)|identification|estimation|research\s+design"),
    ("theory", r"theor|hypothes|conceptual|framework"),
    ("literature", r"literature|related\s+(?:work|research)|prior\s+(?:work|research|studies)"),
    ("context", r"background|institutional|context|setting"),
    ("discussion", r"discussion|implication|mechanism"),
)]
TYPE_NAMES = [n for n, _ in SECTION_TYPES]

_TJ = re.compile(r"^target-journal:[ \t]*(\S.*?)[ \t]*$", re.M)
_ROW = re.compile(r"^\s*\|(.*)\|\s*$")
_SEP = re.compile(r"^\s*\|?\s*:?-{2,}")

def target_journals(root: Path) -> List[str]:
    cl = root / "CLAUDE.md"
    return _TJ.findall(cl.read_text(errors="ignore")) if cl.is_file() else []

def target_journal(root: Path) -> Optional[str]:
    hits = target_journals(root)
    return hits[0] if len(hits) == 1 else None

def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")

def norms_path(root: Path, journal: str) -> Path:
    return root / NORMS_DIR_REL / f"{slug(journal)}_section_norms.md"

def _cells(line: str) -> Optional[List[str]]:
    m = _ROW.match(line)
    return [c.strip() for c in m.group(1).split("|")] if m else None

def _section(text: str, name: str) -> List[str]:
    """The lines under `## <name>` up to the next `## ` heading."""
    out, on = [], False
    for ln in text.split("\n"):
        if re.match(r"^##\s", ln):
            on = ln[2:].strip().lower() == name.lower(); continue
        if on: out.append(ln)
    return out

def _table(lines: List[str]) -> List[List[str]]:
    rows = [c for ln in lines if (c := _cells(ln)) is not None and not _SEP.match(ln)]
    return rows

def _num(cell: str) -> Optional[float]:
    c = cell.replace(",", "").replace("~", "").strip()
    try: return float(c)
    except ValueError: return None

def parse(text: str) -> Dict:
    """The machine part of a norms file; see the module docstring. Missing parts come back empty."""
    head = {k: (m.group(1).strip() if (m := re.search(rf"^{k}:[ \t]*(\S.*?)[ \t]*$", text, re.M)) else None)
            for k in ("journal", "measured")}
    ex = _table(_section(text, "Exemplars"))
    exemplars = []
    if ex:
        hdr = [h.lower() for h in ex[0]]
        for r in ex[1:]:
            d = dict(zip(hdr, r + [""] * (len(hdr) - len(r))))
            if d.get("key"): exemplars.append({"key": d["key"], "citation": d.get("citation", ""), "depth": d.get("depth", "")})
    ms = _table(_section(text, "Measures")); measures: Dict[str, Dict[str, Optional[float]]] = {}; cells_raw: Dict[str, Dict[str, str]] = {}
    if ms:
        keys = ms[0][1:]
        for r in ms[1:]:
            if not r: continue
            measures[r[0]] = {k: _num(v) for k, v in zip(keys, r[1:])}
            cells_raw[r[0]] = dict(zip(keys, r[1:]))
    order_line = next((m.group(1) for ln in _section(text, "Section order") if (m := re.match(r"^order:\s*(\S.*)$", ln.strip()))), None)
    order = [x.strip().lower() for x in order_line.split(",") if x.strip()] if order_line else []
    return {**head, "exemplars": exemplars, "measures": measures, "cells": cells_raw,
            "measure_keys": (ms[0][1:] if ms else []), "order": order}

def exemplar_keys(norms: Dict) -> List[str]:
    return sorted(e["key"] for e in norms["exemplars"])

def exemplars_hash(keys: List[str]) -> str:
    return hashlib.sha256("\n".join(sorted(keys)).encode()).hexdigest()

def ranges(norms: Dict) -> Dict[str, Tuple[float, float, float, int]]:
    """measure -> (min, median, max, n) over the exemplars with a number."""
    out = {}
    for m in MEASURES:
        vals = [v for v in (norms["measures"].get(m) or {}).values() if v is not None]
        if vals: out[m] = (min(vals), statistics.median(vals), max(vals), len(vals))
    return out

def read_approval(root: Path) -> Optional[Dict]:
    try: d = json.loads((root / APPROVAL_REL).read_text())
    except (OSError, ValueError): return None
    return d if isinstance(d, dict) else None

def write_approval(root: Path, d: Dict) -> None:
    p = root / APPROVAL_REL; p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(d, indent=2) + "\n")

def load(root: Path) -> Tuple[Optional[str], Optional[Path], Optional[Dict], List[str]]:
    """(journal, norms path, parsed norms, problems that stop anything being read)."""
    hits = target_journals(root)
    if not hits:
        return None, None, None, ["no `target-journal: <name>` line in CLAUDE.md — declare the target journal"]
    if len(hits) > 1:
        return None, None, None, [f"CLAUDE.md declares {len(hits)} target journals; exactly one `target-journal:` line is required"]
    j = hits[0]; p = norms_path(root, j)
    if not p.is_file():
        return j, p, None, [f"no norms file {p.relative_to(root)} for {j} — run `/write norms`"]
    return j, p, parse(p.read_text(errors="ignore")), []

def list_problems(root: Path, norms: Dict) -> List[str]:
    """What is wrong with the exemplar list alone (what the author approves)."""
    probs = []; keys = [e["key"] for e in norms["exemplars"]]
    if len(keys) != EXEMPLARS_REQUIRED:
        probs.append(f"the Exemplars table lists {len(keys)} paper(s); {EXEMPLARS_REQUIRED} are required (author decision D3)")
    dup = sorted({k for k in keys if keys.count(k) > 1})
    if dup: probs.append("duplicate exemplar key(s): " + ", ".join(dup))
    bad = [k for k in keys if re.search(r"\s", k)]
    if bad: probs.append("an exemplar key must be one word: " + ", ".join(bad))
    return probs

def gate(root: Path, today: Optional[dt.date] = None) -> Tuple[List[str], List[str]]:
    """(problems, warnings) for `pre writer` (B3). Empty problems = the gate passes."""
    j, p, norms, probs = load(root)
    if probs: return probs, []
    rel = p.relative_to(root); warns: List[str] = []
    if (norms["journal"] or "").casefold() != j.casefold():
        probs.append(f"{rel} declares `journal: {norms['journal']}`, not the target journal {j}")
    probs += list_problems(root, norms)
    keys = exemplar_keys(norms)
    partial = [e["key"] for e in norms["exemplars"] if e["depth"].strip().lower() != "full"]
    if partial:
        probs.append("exemplar(s) not read to the end (depth is not `full`): " + ", ".join(partial) + " — read the rest and record it")
    if sorted(norms["measure_keys"]) != keys:
        probs.append("the Measures table's columns are not the Exemplars table's keys")
    rng = ranges(norms)
    for m in MEASURES:
        if m not in norms["measures"]: probs.append(f"measure {m} missing from the Measures table"); continue
        n = rng.get(m, (0, 0, 0, 0))[3]
        if n < MIN_VALUES: probs.append(f"measure {m} has a number for {n} exemplar(s); at least {MIN_VALUES} are needed")
        junk = [k for k, v in (norms["cells"].get(m) or {}).items() if _num(v) is None and v.strip().lower() not in ("n/a", "na")]
        if junk: probs.append(f"measure {m}: cell(s) that are neither a number nor n/a for " + ", ".join(junk))
    if not norms["order"]: probs.append("no `order:` line under ## Section order")
    else:
        unknown = [t for t in norms["order"] if t not in TYPE_NAMES]
        if unknown: probs.append("unknown section type(s) in `order:`: " + ", ".join(unknown) + f" (known: {', '.join(TYPE_NAMES)})")
    try: measured = dt.date.fromisoformat(norms["measured"] or "")
    except ValueError: measured = None; probs.append("no `measured: YYYY-MM-DD` line")
    if measured and ((today or dt.date.today()) - measured).days > MAX_AGE_DAYS:
        warns.append(f"{rel} was measured {measured}, over 12 months ago — re-measure before the next draft")
    ap = read_approval(root)
    if not ap or ap.get("journal", "").casefold() != j.casefold() or not ap.get("exemplars_sha256"):
        probs.append(f"the author has not approved the exemplar list for {j} (`Approve exemplars` in a dialog, then `pipeline.py norms approve-exemplars`)")
    elif ap["exemplars_sha256"] != exemplars_hash(keys):
        probs.append("the exemplar list changed after the author approved it — the author approves the list as it stands")
    if ap and ap.get("journal", "").casefold() == j.casefold():
        if not ap.get("model"):
            probs.append("no model paper approved (`Model paper: <key>` in a dialog, then `pipeline.py norms approve-model <key>`; author decision D3b)")
        elif ap["model"] not in keys:
            probs.append(f"the approved model paper {ap['model']} is no longer among the exemplars")
    elif not ap or not ap.get("model"):
        probs.append("no model paper approved (author decision D3b)")
    return probs, warns
