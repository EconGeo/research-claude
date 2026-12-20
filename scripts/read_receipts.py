#!/usr/bin/env python3
"""read_receipts.py — critics read the whole paper, in order (plan 2026-12-18, item E).

Two halves.

1. Recording (called from hooks/read-gate.py on every PostToolUse Read). When a subagent whose
   type is a reader (a `*-critic` or `*-referee`) reads a file inside the project, one event is
   appended to `quality_reports/reads/<agent_type>/<agent_id>.json`, keyed by the file's sha256 at
   that moment: the PDF pages it read, or the line range of a text file. A file that changes
   starts a new key, so a read of an earlier version never counts for a later one.
   tested 2026-12-18: inside a subagent the PostToolUse payload carries `agent_id` and
   `agent_type` (the subagent's name); a PDF read carries `tool_input.pages` and
   `tool_response.file.count`; a text read carries `file.startLine/numLines`.

2. Checking (`pipeline.py state record-score`). For the components below, a score is refused
   unless the component's reader(s) read every page of the rendered PDF (or, when the paper is
   not rendered to PDF, every line of the manuscript source; the strategy memo for strategy),
   of the exact bytes being scored, since that component's previous score, with new pages
   reached in order; and unless the report opens with a reading record — one entry per section,
   in the paper's order, saying what it argues — before any finding. A report that marks a
   category NOT SCORED, or says it searched instead of reading, is refused too (plan A6).

Stdlib only, Python 3.9. Recording fails open (a hook must never break a Read); checking fails closed.
"""
from __future__ import annotations
import datetime as dt, glob, hashlib, json, os, re, subprocess
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

READS_REL = Path("quality_reports") / "reads"
# component -> [(reader agent type, what it must read)]; "paper" = the rendered PDF when the newest
# render is a PDF, else the manuscript source; "source" = the manuscript .qmd; "memo" = the newest memo.
READERS: Dict[str, List[Tuple[str, str]]] = {
    "manuscript": [("writer-critic", "paper")],
    "code": [("coder-critic", "source")],
    "strategy": [("strategist-critic", "memo")],
    "referees": [("domain-referee", "paper"), ("methods-referee", "paper")],
}
REFEREE_REPORTS = {"domain-referee": "quality_reports/peer_review_*/referee_domain.md",
                   "methods-referee": "quality_reports/peer_review_*/referee_methods.md"}
MEMO_GLOB = "quality_reports/strategy/*/strategy_memo_[0-9]*.md"
BATCH_SECONDS = 15      # reads issued together (parallel calls in one message) are one step for the order check
MIN_ENTRY_WORDS = 25    # a reading-record entry says what the section argues, not just its name
SKIP_SECTIONS = {"references", "bibliography", "works cited"}
NOT_READ = re.compile(r"\bNOT SCORED\b|\b(?:searched|grepped|skimmed|spot[- ]checked|sampled),?\s+(?:but\s+)?not\s+read\b"
                      r"|\bdid not read\b|\bnot read in full\b|\bwithout reading\b", re.I)

def now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="milliseconds")

def is_reader(agent_type: str) -> bool:
    return bool(agent_type) and (agent_type.endswith("-critic") or agent_type.endswith("-referee"))

def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()

def pdf_page_count(p: Path) -> Optional[int]:
    try:
        out = subprocess.run(["pdfinfo", str(p)], capture_output=True, text=True, timeout=20).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.search(r"^Pages:\s+(\d+)", out, re.M)
    return int(m.group(1)) if m else None

def text_line_count(p: Path) -> int:
    lines = p.read_text(errors="ignore").split("\n")
    if lines and lines[-1] == "": lines.pop()
    return len(lines)

def parse_pages(spec: str, count: Optional[int]) -> List[int]:
    """`1-5`, `3`, `1-3,7` → pages. With no spec, a PDF read returns pages 1..count."""
    spec = (spec or "").strip()
    if not spec: return list(range(1, (count or 0) + 1))
    out: List[int] = []
    for part in spec.split(","):
        part = part.strip()
        m = re.match(r"^(\d+)\s*-\s*(\d+)$", part)
        if m: out += list(range(int(m.group(1)), int(m.group(2)) + 1))
        elif part.isdigit(): out.append(int(part))
    return out

# ── recording ───────────────────────────────────────────────────────────────
def _project_root(payload: dict) -> Optional[Path]:
    r = os.environ.get("CLAUDE_PROJECT_DIR") or payload.get("cwd")
    return Path(r).resolve() if r else None

def record(payload: dict) -> None:
    if payload.get("hook_event_name") != "PostToolUse" or payload.get("tool_name") != "Read": return
    agent_type, agent_id = payload.get("agent_type") or "", payload.get("agent_id") or ""
    if not agent_id or not is_reader(agent_type): return
    root = _project_root(payload)
    ti = payload.get("tool_input") or {}; tr = payload.get("tool_response") or {}
    if root is None or not ti.get("file_path"): return
    f = Path(ti["file_path"]).resolve()
    try: rel = f.relative_to(root).as_posix()
    except ValueError: return
    if not f.is_file() or rel.startswith(READS_REL.as_posix()): return
    info = tr.get("file") if isinstance(tr, dict) else None
    info = info if isinstance(info, dict) else {}
    if f.suffix.lower() == ".pdf":
        ev = {"at": now(), "pages": parse_pages(str(ti.get("pages") or ""), info.get("count"))}
        if not ev["pages"]: return
    else:
        if "startLine" in info and "numLines" in info:
            lo = int(info["startLine"]); hi = lo + max(int(info["numLines"]), 1) - 1
        else:
            lo = max(int(ti.get("offset") or 1), 1); hi = lo + int(ti.get("limit") or 2000) - 1
        ev = {"at": now(), "lines": [lo, hi]}
    safe = lambda s: re.sub(r"[^A-Za-z0-9_.-]", "_", s)
    path = root / READS_REL / safe(agent_type) / f"{safe(agent_id)}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    lock = path.with_suffix(".lock")
    try:
        import fcntl
        fh = open(lock, "a"); fcntl.flock(fh, fcntl.LOCK_EX)
    except ImportError:
        fh = None
    try:
        try: rec = json.loads(path.read_text())
        except (OSError, ValueError): rec = {"agent_type": agent_type, "agent_id": agent_id,
                                             "session_id": payload.get("session_id", ""), "files": {}}
        entry = rec["files"].setdefault(rel, {}).setdefault(sha256(f), {"kind": "pdf" if f.suffix.lower() == ".pdf" else "text", "events": []})
        entry["events"].append(ev)
        tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp"); tmp.write_text(json.dumps(rec)); os.replace(tmp, path)
    finally:
        if fh: fh.close()

# ── checking ────────────────────────────────────────────────────────────────
def _events(root: Path, reader: str, rel: str, digest: str, since: str) -> List[dict]:
    evs = []
    for p in glob.glob(str(root / READS_REL / reader / "*.json")):
        try: rec = json.loads(Path(p).read_text())
        except (OSError, ValueError): continue
        for ev in ((rec.get("files") or {}).get(rel) or {}).get(digest, {}).get("events", []):
            if ev.get("at", "") > since: evs.append(ev)
    return sorted(evs, key=lambda e: e["at"])

def _units(ev: dict) -> List[int]:
    if "pages" in ev: return list(ev["pages"])
    lo, hi = ev["lines"]; return list(range(lo, hi + 1))

def _secs(a: str, b: str) -> float:
    return (dt.datetime.fromisoformat(b) - dt.datetime.fromisoformat(a)).total_seconds()

def _spans(nums: List[int]) -> str:
    out = []; nums = sorted(set(nums))
    for n in nums:
        if out and n == out[-1][1] + 1: out[-1][1] = n
        else: out.append([n, n])
    return ", ".join(f"{a}" if a == b else f"{a}–{b}" for a, b in out[:8]) + (" …" if len(out) > 8 else "")

def coverage(root: Path, reader: str, target: Path, kind: str, since: str,
             need: Optional[Tuple[int, int]] = None) -> Tuple[List[str], Dict[str, object]]:
    """(problems, summary): every page/line of `target` (or of `need`, a line span) read by `reader`
    since `since`, of the target's current bytes, new material reached in order."""
    rel = target.relative_to(root).as_posix(); unit = "page" if kind == "pdf" else "line"
    total = pdf_page_count(target) if kind == "pdf" else text_line_count(target)
    if total is None: return [f"cannot count the pages of {rel} (pdfinfo missing?) — the read cannot be checked"], {}
    lo, hi = need or (1, total)
    evs = _events(root, reader, rel, sha256(target), since)
    seen: set = set(); probs: List[str] = []; batch_start = None; batch_max = 0; max_before = 0
    for ev in evs:
        if batch_start is None or _secs(batch_start, ev["at"]) > BATCH_SECONDS:
            batch_start, max_before = ev["at"], max([max_before, batch_max]); batch_max = max_before
        new = [u for u in _units(ev) if lo <= u <= hi and u not in seen]
        if new and min(new) < max_before and not probs:
            probs.append(f"{reader} read {rel} out of order: {unit} {min(new)} first read after {unit} {max_before} "
                         "— read the paper from the start to the end, as a reader does")
        seen.update(new); batch_max = max([batch_max] + new)
    missing = [u for u in range(lo, hi + 1) if u not in seen]
    if missing:
        where = "since the previous score" if since else ""
        probs.insert(0, f"{reader} has not read {unit}s {_spans(missing)} of {rel} ({hi - lo + 1 - len(missing)} of "
                        f"{hi - lo + 1} read{', ' + where if where else ''}, current version) — the score waits for a full read; "
                        "re-dispatch the critic on the unread part with its notes so far")
    return probs, {"reader": reader, "file": rel, "kind": kind, "read": hi - lo + 1 - len(missing), "of": hi - lo + 1}

def _strip_attrs(h: str) -> str:
    return re.sub(r"\s*\{[^{}]*\}\s*$", "", h).strip()

def section_headings(path: Path, levels: int) -> List[Tuple[str, int]]:
    """(heading, line) for level ≤ `levels` ATX headings outside the YAML header and fenced code."""
    lines = path.read_text(errors="ignore").split("\n"); out = []; i = 0; fence = None
    if lines and lines[0].strip() == "---":
        for j in range(1, len(lines)):
            if lines[j].strip() in ("---", "..."): i = j + 1; break
    for n in range(i, len(lines)):
        ln = lines[n]; m = re.match(r"^\s*(`{3,}|~{3,})", ln)
        if fence is None and m: fence = m.group(1); continue
        if fence is not None:
            if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence): fence = None
            continue
        h = re.match(r"^(#{1,6})\s+(.+?)\s*#*\s*$", ln)
        if h and len(h.group(1)) <= levels: out.append((_strip_attrs(h.group(2)), n + 1))
    return out

def section_span(path: Path, name: str, key: Callable[[str], str]) -> Optional[Tuple[int, int]]:
    hs = section_headings(path, 2); total = text_line_count(path)
    for k, (h, ln) in enumerate(hs):
        if key(h) == key(name):
            return ln, (hs[k + 1][1] - 1 if k + 1 < len(hs) else total)
    return None

def reading_record_problems(report: str, expected: List[str], key: Callable[[str], str], who: str) -> List[str]:
    lines = report.split("\n"); start = None; level = 0
    for n, ln in enumerate(lines):
        m = re.match(r"^(#{1,6})\s+reading record\b", ln, re.I)
        if m: start, level = n, len(m.group(1)); break
    if start is None:
        return [f"{who}'s report has no `Reading record` section — before any finding, the critic records each section "
                "in order: what it argues, the numbers it rests on, where it lost the thread"]
    body = []
    for ln in lines[start + 1:]:
        m = re.match(r"^(#{1,6})\s", ln)
        if m and len(m.group(1)) <= level: break
        body.append(ln)
    entries: List[Tuple[str, int]] = []; cur = None; words = 0
    for ln in body:
        m = re.match(r"^#{1,6}\s+(.+?)\s*$", ln)
        if m:
            if cur is not None: entries.append((cur, words))
            cur, words = key(_strip_attrs(m.group(1))), 0
        elif cur is not None: words += len(ln.split())
    if cur is not None: entries.append((cur, words))
    if not entries:
        return [f"{who}'s reading record has no entries — one sub-heading per section of the paper, in order"]
    probs = []; pos = -1; keys = [k for k, _ in entries]
    for h in expected:
        k = key(h)
        if k in SKIP_SECTIONS: continue
        if k not in keys[pos + 1:]:
            probs.append(f"{who}'s reading record " + ("has no entry for" if k not in keys else "is out of order at")
                         + f" section “{h}”"); continue
        pos = keys.index(k, pos + 1)
        if entries[pos][1] < MIN_ENTRY_WORDS:
            probs.append(f"{who}'s reading record entry for “{h}” has {entries[pos][1]} words — say what the section argues "
                         f"and what it rests on (at least {MIN_ENTRY_WORDS} words)")
    return probs

def not_read_problems(report: str, who: str) -> List[str]:
    m = NOT_READ.search(report)
    return [f"{who}'s report says “{m.group(0)}” — a category not scored, or a part searched instead of read, "
            "fails the score (plan A6); re-dispatch the critic to read it"] if m else []

def newest(root: Path, pattern: str) -> Optional[Path]:
    hits = [Path(p) for p in glob.glob(str(root / pattern))]
    return max(hits, key=lambda p: p.name) if hits else None

def score_problems(root: Path, comp: str, scope: Optional[str], report: Path, ms: Path, rendered: Optional[Path],
                   fresh: bool, since: str, key: Callable[[str], str]) -> Tuple[List[str], List[Dict[str, object]]]:
    """Why `record-score <comp>` must be refused for want of a read; empty list = it may be recorded."""
    if comp not in READERS: return [], []
    probs: List[str] = []; summary: List[Dict[str, object]] = []
    section = scope.split(":", 1)[1] if scope and scope.startswith("section:") else None
    for reader, what in READERS[comp]:
        if what == "memo":
            if section: continue    # a scoped strategy score (e.g. the pre-analysis plan) never closes the stage
            target, kind = newest(root, MEMO_GLOB), "text"
            if target is None: probs.append("no strategy memo to have read"); continue
            expected = [h for h, _ in section_headings(target, 2) if h not in {x for x, _ in section_headings(target, 1)}]
            need = None
        else:
            use_pdf = what == "paper" and rendered is not None and rendered.suffix.lower() == ".pdf" and section is None
            if use_pdf and not fresh:
                probs.append(f"the rendered output is older than its inputs (pipeline.py fresh) — render first (`pipeline.py critic-inputs`), "
                             "then the critic reads the new PDF"); continue
            target, kind = (rendered, "pdf") if use_pdf else (ms, "text")
            need = None; expected = [h for h, _ in section_headings(ms, 2)]
            if section:
                need = section_span(ms, section, key)
                # A scope that is not a manuscript section (a pre-analysis plan, a section not drafted into
                # the manuscript yet) is not read-gated here: a section score never closes a stage.
                if need is None: continue
                expected = [section]
        p, s = coverage(root, reader, target, kind, since, need); probs += p
        if s: summary.append(s)
        # the reading record: in the critic's own report; a referee's in its referee report
        rep = report if comp != "referees" else newest(root, REFEREE_REPORTS[reader])
        if rep is None or not rep.is_file(): probs.append(f"no {reader} report to check for a reading record"); continue
        text = rep.read_text(errors="ignore")
        probs += not_read_problems(text, reader) + reading_record_problems(text, expected, key, reader)
    return probs, summary
