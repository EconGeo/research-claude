#!/usr/bin/env python3
"""journal_form_check.py — the manuscript's form against the target journal's norms (plan 2026-12-18, B4).

Reads the declared target journal's norms file (journal_norms.py) and measures the manuscript:

  total_pages, appendix_pages   from the rendered PDF (`pdfinfo`, `pdftotext`); the appendix starts on the
                                page that carries the manuscript's first appendix heading
  abstract_words                the YAML `abstract:`; an inline `r` expression counts as one word
  intro_words, intro_numbers    the Introduction section of the .qmd, code and comments removed; a number is
                                an inline `r` expression or a typed number that is not a year
  body_exhibits, appendix_exhibits   `tbl-`/`fig-` labels before / after the first appendix heading
  section order                 the top-level headings, classified into section types, against `order:`

Each measure prints PASS (inside the exemplars' range), WARN (outside it: a writer-critic deduction) or
FAIL (beyond 1.5x the exemplars' maximum or below their minimum / 1.5: fails the writer stage; author
decision D4). Two flags print WARN only: `results-before-hypotheses` (the introduction states numbers and a
hypotheses section follows it) and `section-order`.

A measure that cannot be taken FAILs, except the page measures of a paper whose YAML declares no PDF
output (WARN: not measured). Exit 0 = no FAIL, 1 = at least one FAIL (or no usable norms), 2 = usage.
Usage: journal_form_check.py MANUSCRIPT.qmd [--root DIR] [--pdf FILE]. Stdlib only, Python 3.9.
"""
from __future__ import annotations
import argparse, re, subprocess, sys
from pathlib import Path
from typing import List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
import journal_norms as jn

_HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*$")
_FENCE = re.compile(r"^\s*(`{3,}|~{3,})")
_ATTR = re.compile(r"\s*\{[^{}]*\}\s*$")
_INLINE_R = re.compile(r"`r\s[^`]*`")
_GUARD = re.compile(r"`r\s[^`]*\bstopifnot\b[^`]*`")    # a result guard prints nothing: no word, no number
_BACK = re.compile(r"acknowledg|funding|disclosure|data\s+availability|declaration|conflicts?\s+of|competing|"
                   r"references|bibliography|\bai\s+use|author\s+contributions", re.I)
_INLINE_CODE = re.compile(r"`[^`]*`")
_COMMENT = re.compile(r"<!--.*?-->", re.S)
_CITE = re.compile(r"\[?-?@[\w:.#$%&+?<>~/-]+\]?")
_NUMBER = re.compile(r"(?<![\w.])\d+(?:[.,]\d+)*%?(?![\w])")
_YEAR = re.compile(r"^(1[89]|20)\d\d$")
_LABEL = re.compile(r"(?:#\|\s*label:\s*|\{#|```\{r[ ,]+(?:label\s*=\s*[\"'])?)((?:tbl|fig)-[A-Za-z0-9_-]+)")
_WORD = re.compile(r"[A-Za-z0-9]")

def front_matter(text: str) -> Tuple[List[str], int]:
    lines = text.split("\n")
    if not lines or lines[0].strip() != "---": return [], 0
    for i in range(1, len(lines)):
        if lines[i].strip() in ("---", "..."): return lines[1:i], i + 1
    return [], 0

def yaml_field(fm: List[str], key: str) -> Optional[str]:
    """A top-level scalar or block scalar (| or >) from the front matter, as text."""
    for i, ln in enumerate(fm):
        m = re.match(rf"^{key}:\s*(.*)$", ln)
        if not m: continue
        v = m.group(1).strip()
        if v and v[0] not in "|>": return v.strip("'\"")
        body = []
        for nxt in fm[i + 1:]:
            if nxt.strip() and not nxt[:1].isspace(): break
            body.append(nxt.strip())
        return " ".join(body).strip()
    return None

def words(prose: str) -> int:
    prose = _GUARD.sub(" ", prose)
    prose = _INLINE_R.sub(" RVAL ", prose)
    prose = _INLINE_CODE.sub(" ", prose)
    return sum(1 for t in prose.split() if _WORD.search(t))

def numbers(prose: str) -> int:
    prose = _GUARD.sub(" ", prose); n = len(_INLINE_R.findall(prose))
    rest = _CITE.sub(" ", _INLINE_CODE.sub(" ", prose))
    rest = re.sub(r"@(?:tbl|fig|sec|eq)-[\w-]+", " ", rest)
    return n + sum(1 for m in _NUMBER.findall(rest) if not _YEAR.match(m.rstrip("%")))

def body_lines(text: str) -> List[Tuple[int, str, Optional[Tuple[int, str]]]]:
    """(line index, prose line or "" inside code, heading (level, text) or None), front matter skipped."""
    lines = text.split("\n"); _, start = front_matter(text); out = []; fence = None
    for i in range(start, len(lines)):
        ln = lines[i]; m = _FENCE.match(ln)
        if fence:
            if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence): fence = None
            out.append((i, "", None)); continue
        if m: fence = m.group(1); out.append((i, "", None)); continue
        h = _HEADING.match(ln)
        out.append((i, ln, (len(h.group(1)), _ATTR.sub("", h.group(2)).strip()) if h else None))
    return out

def heading_name(h: str) -> str:
    return re.sub(r"^(?:appendix\s+)?(?:[A-Z]|\d+(?:\.\d+)*)[.:)]?\s+", "", h.strip(), flags=re.I).strip()

def is_appendix(h: str, raw_line: str) -> bool:
    return bool(re.search(r"\bappendi(x|ces)\b", h, re.I) or re.search(r"\{[^}]*\.appendix\b", raw_line))

def sections(text: str):
    """Top-level sections: [(type or None, heading text, start line, end line, level)], the level of the
    Introduction heading (else the shallowest heading) counting as top level; and the appendix line."""
    bl = body_lines(text); raw = text.split("\n")
    heads = [(i, h) for i, _, h in bl if h]
    if not heads: return [], None, None
    intro = next(((i, h) for i, h in heads if re.match(r"^introduction\b", heading_name(h[1]), re.I)), None)
    top = intro[1][0] if intro else min(h[0] for _, h in heads)
    apx = next((i for i, h in heads if is_appendix(h[1], raw[i])), None)
    tops = [(i, h) for i, h in heads if h[0] <= top]
    out = []
    for k, (i, h) in enumerate(tops):
        end = tops[k + 1][0] if k + 1 < len(tops) else len(raw)
        name = heading_name(h[1])
        typ = None if _BACK.search(name) else next((n for n, rx in jn.SECTION_TYPES if rx.search(name)), None)
        out.append((typ, h[1], i, end, h[0]))
    return out, intro, apx

def section_prose(text: str, start: int, end: int) -> str:
    keep = {i: ln for i, ln, h in body_lines(text) if not h}
    return _COMMENT.sub(" ", "\n".join(keep.get(i, "") for i in range(start + 1, end)))

def body_abstract(text: str) -> Optional[str]:
    """An abstract written in the body (a `**Abstract**` line or an `Abstract` heading) before the
    Introduction: the paragraphs after it up to the next heading or blank-line-separated bold label."""
    lines = [ln for _, ln, h in body_lines(text)] ; out = None
    for i, ln in enumerate(lines):
        if re.match(r"^\s*(\*\*|#+\s*)abstract\b", ln, re.I):
            out = []
            for nxt in lines[i + 1:]:
                if nxt.startswith("#") or (out and re.match(r"^\s*\*\*[^*]+\*\*\s*$", nxt)): break
                out.append(nxt)
            break
        if re.match(r"^#+\s*(\d+\s*)?introduction\b", ln, re.I): break
    return " ".join(out).strip() if out else None

def exhibits(text: str, apx: Optional[int]) -> Tuple[int, int]:
    body = appendix = 0; seen = set()
    for i, ln in enumerate(text.split("\n")):
        for lab in _LABEL.findall(ln):
            if lab in seen: continue
            seen.add(lab)
            if apx is not None and i >= apx: appendix += 1
            else: body += 1
    return body, appendix

def pdf_pages(pdf: Path) -> Tuple[Optional[int], Optional[List[str]], str]:
    """(page count, per-page text, why not) via poppler."""
    try:
        info = subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True)
        txt = subprocess.run(["pdftotext", "-layout", str(pdf), "-"], capture_output=True, text=True)
    except FileNotFoundError:
        return None, None, "pdfinfo/pdftotext (poppler) not installed"
    m = re.search(r"^Pages:\s*(\d+)", info.stdout, re.M)
    if info.returncode != 0 or not m: return None, None, f"pdfinfo could not read {pdf.name}"
    pages = txt.stdout.split("\f") if txt.returncode == 0 else None
    return int(m.group(1)), pages, ""

def _norm(s: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9 ]", " ", s.lower()).split())

def appendix_start_page(pages: List[str], heading: str) -> Optional[int]:
    """The LAST page with a line equal to the heading (as typed, or without its `Appendix A:` / number
    prefix): the appendix comes last, so a body section of the same name earlier does not count."""
    want = {w for w in (_norm(heading), _norm(heading_name(heading))) if w}
    hit = None
    for n, page in enumerate(pages, 1):
        for ln in page.split("\n"):
            if {_norm(ln.strip()), _norm(heading_name(ln.strip()))} & want: hit = n
    return hit

def verdict(v: float, lo: float, hi: float) -> str:
    if lo <= v <= hi: return "PASS"
    if v > hi * jn.FAR or v < lo / jn.FAR: return "FAIL"
    return "WARN"

def check(root: Path, ms: Path, pdf: Optional[Path] = None) -> Tuple[List[str], int]:
    j, npath, norms, probs = jn.load(root)
    if probs: return ["FAIL norms: " + p for p in probs], 1
    text = ms.read_text(errors="ignore"); fm, _ = front_matter(text)
    rng = jn.ranges(norms); lines: List[str] = []; measured = {}
    secs, intro, apx = sections(text)
    # abstract
    ab = yaml_field(fm, "abstract") or body_abstract(text)
    measured["abstract_words"] = (words(ab), "") if ab else (None, "no `abstract:` in the front matter")
    # introduction
    if intro:
        isec = next(s for s in secs if s[2] == intro[0]); prose = section_prose(text, isec[2], isec[3])
        measured["intro_words"] = (words(prose), ""); measured["intro_numbers"] = (numbers(prose), "")
    else:
        measured["intro_words"] = measured["intro_numbers"] = (None, "no Introduction heading")
    # exhibits
    b, a = exhibits(text, apx); measured["body_exhibits"] = (b, ""); measured["appendix_exhibits"] = (a, "")
    # pages
    pdf = pdf or ms.with_suffix(".pdf")
    declares_pdf = any(re.match(r"^\s*(format:\s*)?pdf\s*:?", ln) for ln in fm) or bool(re.search(r"^format:\s*pdf\b", "\n".join(fm), re.M))
    if pdf.is_file():
        n, pages, why = pdf_pages(pdf)
        if n is None: measured["total_pages"] = measured["appendix_pages"] = (None, why)
        else:
            measured["total_pages"] = (n, "")
            if apx is None: measured["appendix_pages"] = (0, "")
            else:
                start = appendix_start_page(pages or [], _ATTR.sub("", text.split("\n")[apx].lstrip("#")).strip())
                measured["appendix_pages"] = (n - start + 1, "") if start else (None, f"the appendix heading was not found in {pdf.name}")
    else:
        why = f"no {pdf.name}" + ("" if declares_pdf else " (the YAML declares no PDF output: not measured)")
        measured["total_pages"] = measured["appendix_pages"] = (None, why)
    for m in jn.MEASURES:
        val, why = measured[m]
        if m not in rng: lines.append(f"FAIL {m}: the norms give no range"); continue
        lo, med, hi, k = rng[m]; tail = f"(exemplars {lo:g}–{hi:g}, median {med:g}, n={k})"
        if val is None:
            soft = m in ("total_pages", "appendix_pages") and "not measured" in why
            lines.append(f"{'WARN' if soft else 'FAIL'} {m}: not measured — {why} {tail}"); continue
        lines.append(f"{verdict(val, lo, hi)} {m}: {val:g} {tail}")
    # flags
    hyp = next((s for s in secs if intro and s[2] > intro[0] and re.search(r"hypothes", s[1], re.I)), None)
    if hyp and (measured["intro_numbers"][0] or 0) > 0:
        lines.append(f"WARN results-before-hypotheses: the introduction states {measured['intro_numbers'][0]} number(s) "
                     f"before the hypotheses section ({hyp[1]})")
    typed = [s[0] for s in secs if s[0] in norms["order"] and (apx is None or s[2] < apx)]   # the appendix is not a body section
    rank = {t: k for k, t in enumerate(norms["order"])}
    seq = [t for k, t in enumerate(typed) if k == 0 or t != typed[k - 1]]
    bad = [f"{x} before {y}" for x, y in zip(seq, seq[1:]) if rank[x] > rank[y]]
    lines.append(("WARN section-order: " + "; ".join(bad) + f" (journal order: {', '.join(norms['order'])})") if bad
                 else f"PASS section-order: {', '.join(seq) or 'no classified section'}")
    fails = sum(1 for ln in lines if ln.startswith("FAIL"))
    lines.insert(0, f"# journal-form: {ms.name} against {npath.relative_to(root)} ({j})")
    lines.append(f"journal-form: {'FAIL' if fails else 'ok'} — {fails} FAIL, {sum(1 for ln in lines if ln.startswith('WARN'))} WARN")
    return lines, 1 if fails else 0

def main() -> int:
    ap = argparse.ArgumentParser(); ap.add_argument("manuscript"); ap.add_argument("--root", default=".")
    ap.add_argument("--pdf")
    a = ap.parse_args(); root = Path(a.root).resolve(); ms = (root / a.manuscript) if not Path(a.manuscript).is_absolute() else Path(a.manuscript)
    if not ms.is_file(): print(f"journal_form_check: {a.manuscript} not found"); return 2
    lines, rc = check(root, ms, Path(a.pdf) if a.pdf else None)
    print("\n".join(lines)); return rc

if __name__ == "__main__":
    sys.exit(main())
