#!/usr/bin/env python3
"""citation_source_check.py — every paraphrase of a cited work names its source passage (plan 2026-12-18, A5).

A claim about what a source says is stated only after reading that source. The mechanical part: in the
literature, hypothesis and theory sections, every sentence that cites a work (`@key`, `[@key]`) must
either sit inside a `.src` span — `[claim [@key]]{.src ref="<sources.csv id>" id="<tag id>"}`, which
source_check matches word for word against a local copy — or carry a ZotPilot passage id in an HTML
comment in the same sentence, `<!-- zp:<doc_id>:<chunk> -->`, naming the passage the session read.
Cross-references (`@tbl-`, `@fig-`, `@sec-`, `@eq-`, …) are not citations.

Sections checked: a heading (any level) whose text matches literature, related work, prior work or
research or studies, hypothes(is|es), theory or theoretical, conceptual or framework — and every heading
under one. A project may replace the list with `paraphrase-sections: <name>, <name>` in CLAUDE.md
(case-insensitive substrings of the heading text).

Usage: citation_source_check.py MANUSCRIPT.qmd [--root DIR]   exit 0 = every citing sentence is sourced,
1 = at least one is not (each printed with its line), 2 = usage error. Stdlib only, Python 3.9.
"""
from __future__ import annotations
import argparse, re, sys
from pathlib import Path
from typing import List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
import source_check as sc

DEFAULT_SECTIONS = re.compile(
    r"literature|related\s+(?:work|literature|research)|prior\s+(?:work|research|studies)|hypothes[ie]s"
    r"|\btheor(?:y|etical)\b|conceptual|framework", re.I)
XREF_PREFIXES = ("tbl-", "fig-", "sec-", "eq-", "lst-", "thm-", "lem-", "cor-", "prp-", "cnj-", "def-", "exm-", "exr-", "apx-")
_CITE = re.compile(r"(?<![\w@.])-?@([A-Za-z0-9_][\w:.#$%&+?<>~/-]*\w|[A-Za-z0-9_])")
_ZP = re.compile(r"<!--\s*zp:\s*[A-Za-z0-9_-]+:[A-Za-z0-9_-]+\s*-->")
_HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_FENCE = re.compile(r"^\s*(`{3,}|~{3,})")

def section_matcher(root: Optional[Path]):
    """The heading test: the project's `paraphrase-sections:` list, else the default pattern."""
    cl = (root / "CLAUDE.md") if root else None
    if cl and cl.is_file():
        m = re.search(r"^paraphrase-sections:\s*(\S.*)$", cl.read_text(errors="ignore"), re.M)
        if m:
            names = [n.strip().lower() for n in m.group(1).split(",") if n.strip()]
            if names: return lambda h: any(n in h.lower() for n in names)
    return lambda h: bool(DEFAULT_SECTIONS.search(h))

def _blank(s: str) -> str:
    return re.sub(r"[^\n]", " ", s)

def prose_only(text: str) -> str:
    """The manuscript with front matter, code chunks, HTML comments (except zp markers) and inline code
    blanked out, same length and line breaks, so positions still give line numbers."""
    lines = text.split("\n"); out = []; in_fence = None; in_yaml = bool(lines) and lines[0].strip() == "---"
    for i, ln in enumerate(lines):
        if in_yaml:
            out.append(" " * len(ln))
            if i > 0 and ln.strip() in ("---", "..."): in_yaml = False
            continue
        m = _FENCE.match(ln)
        if in_fence:
            out.append(" " * len(ln))
            if m and m.group(1)[0] == in_fence[0] and len(m.group(1)) >= len(in_fence): in_fence = None
            continue
        if m: in_fence = m.group(1); out.append(" " * len(ln)); continue
        out.append(ln)
    s = "\n".join(out)
    s = re.sub(r"<!--(?!\s*zp:).*?-->", lambda m: _blank(m.group(0)), s, flags=re.S)
    return re.sub(r"`[^`\n]*`", lambda m: _blank(m.group(0)), s)

def src_spans(s: str) -> List[Tuple[int, int]]:
    """(start, end) of every `[…]{.src …}` span."""
    spans = []; pos = 0
    while True:
        start = s.find("[", pos)
        if start == -1: return spans
        end = sc._closing_bracket(s, start)
        if end == -1: pos = start + 1; continue
        attrs = sc._ATTRS.match(s, end + 1)
        if attrs and sc._SRC_CLASS.search(attrs.group(1)): spans.append((start, attrs.end())); pos = attrs.end()
        else: pos = start + 1

def _mask_brackets(s: str) -> str:
    """Sentence ends inside brackets/parentheses (`[@a, p. 4]`, `(e.g. X)`) are not sentence ends."""
    out = list(s); depth = 0
    for i, ch in enumerate(s):
        if ch in "[(": depth += 1
        elif ch in "])": depth = max(0, depth - 1)
        elif depth and ch in ".!?": out[i] = ","
    return "".join(out)

_ABBREV = re.compile(r"\b(?:al|e\.g|i\.e|cf|vs|etc|p|pp|ch|no|vol|eq|fig|sec|Dr|Mr|Ms|St|Jr|U\.S)\.$", re.I)

def sentences(par: str, offset: int) -> List[Tuple[int, int]]:
    masked = _mask_brackets(par); out = []; start = 0
    for m in re.finditer(r"[.!?][\"')\]]*\s+(?=[\"'(\[]?[A-Z@])", masked):
        if _ABBREV.search(masked[start:m.start() + 1]): continue
        out.append((offset + start, offset + m.end())); start = m.end()
    out.append((offset + start, offset + len(par)))
    return out

def problems(text: str, in_section) -> List[Tuple[int, str]]:
    """(line, sentence excerpt) for every citing sentence in a checked section with no source."""
    s = prose_only(text); spans = src_spans(s)
    inside = lambda p: any(a <= p < b for a, b in spans)
    # which character ranges lie in a checked section
    heads = [(m.start(), len(m.group(1)), m.group(2)) for m in re.finditer(r"(?m)^(#{1,6})\s+(.*?)\s*#*\s*$", s)]
    ranges = []; stack: List[Tuple[int, bool]] = []
    for i, (pos, level, title) in enumerate(heads):
        while stack and stack[-1][0] >= level: stack.pop()
        on = in_section(sc._ATTRS.sub("", title)) or any(f for _, f in stack)
        stack.append((level, on))
        end = heads[i + 1][0] if i + 1 < len(heads) else len(s)
        if on: ranges.append((pos, end))
    s = re.sub(r"(?m)^#{1,6}\s.*$", lambda m: _blank(m.group(0)), s)    # headings are not prose
    out = []
    for a, b in ranges:
        for pm in re.finditer(r"(?:[^\n]|\n(?![ \t]*\n))+", s[a:b]):
            par = pm.group(0)
            if not par.strip(): continue
            for sa, sb in sentences(par, a + pm.start()):
                sent = s[sa:sb]
                cites = [m for m in _CITE.finditer(sent) if not m.group(1).lower().startswith(XREF_PREFIXES)]
                if not cites or _ZP.search(sent): continue
                if all(inside(sa + m.start()) for m in cites): continue
                line = s.count("\n", 0, sa + cites[0].start()) + 1
                ex = " ".join(sent.split()); out.append((line, ex[:140] + ("…" if len(ex) > 140 else "")))
    return out

def main(argv: List[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("manuscript"); ap.add_argument("--root", default=".")
    a = ap.parse_args(argv)
    ms = Path(a.manuscript); root = Path(a.root).resolve()
    if not ms.is_absolute(): ms = root / ms
    if not ms.is_file(): print(f"citation_source_check: no such file {ms}"); return 2
    probs = problems(ms.read_text(errors="ignore"), section_matcher(root))
    for line, ex in probs:
        print(f"UNSOURCED {ms.name}:{line}: {ex}")
    if probs:
        print(f"citation_source_check: {len(probs)} citing sentence(s) in the literature, hypothesis and theory sections "
              "carry no source — read the cited passage, then wrap the claim in a `.src` span "
              "(`[claim [@key]]{.src ref=\"<sources.csv id>\" id=\"<tag id>\"}`) or add `<!-- zp:<doc_id>:<chunk> -->` "
              "naming the ZotPilot passage you read. FAIL")
        return 1
    print("citation_source_check: every citing sentence in the literature, hypothesis and theory sections is sourced. PASS")
    return 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
