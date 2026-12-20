#!/usr/bin/env python3
"""pipeline.py — executable lifecycle for the research pipeline (stdlib, Python 3.9).

Reads .claude/rules/registry.yaml (the same file at the repo root, without the .claude/
prefix, when --root is the research-claude checkout itself), the project's CLAUDE.md
`manuscript:` declaration, quality_reports/pipeline_state.json and
quality_reports/agent_dispatch.jsonl. See .claude/rules/lifecycle.md for the contract.

`next` is where the driver starts: it reads the state file and the dispatch log together and
names the first component stage that is ready, treating a scored stage with no logged creator
completion as adopted work (see next_report).
"""
from __future__ import annotations
import argparse, csv, datetime as dt, difflib, fnmatch, glob, hashlib, json, math, os, re, shutil, subprocess, sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
sys.path.insert(0, str(Path(__file__).resolve().parent))
import registry_lib as rl
import design_block as dsb
import author_token as tok
import qmd_chunks
import source_check
import premise_registry as prem
import read_receipts as rr
import journal_norms as jn

STATE_REL = Path("quality_reports") / "pipeline_state.json"
LOG_REL = Path("quality_reports") / "agent_dispatch.jsonl"
RECEIPTS_REL = Path("quality_reports") / "receipts.jsonl"
FINGERPRINT_REL = Path("quality_reports") / "render_fingerprint.json"
STALE_ON_CHANGE = {"strategy", "manuscript", "referees"}
GATES = {"commit": (80, None), "pr": (90, None), "submission": (95, 80)}

def now() -> str:
    """UTC with an explicit offset, fixed width, millisecond precision.

    `critic-ran` compares an `at` in pipeline_state.json (COMMITTED, shared across machines)
    against one in agent_dispatch.jsonl (gitignored, local). A local-time string with no offset
    would compare wrong across machines and would go backwards for an hour at every DST
    fall-back. Uniform width and a constant `+00:00` suffix keep lexicographic order == chronological order.

    What this does NOT fix: clock skew. Two machines disagreeing about `now` can still order
    a local dispatch-log entry against a committed state-file score wrongly, and in the
    fail-OPEN direction — a creator run on a slow clock can stamp earlier than an older
    committed score. UTC removes the timezone and DST halves of the problem, not that one.
    """
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="milliseconds")

# ── registry & manuscript ───────────────────────────────────────────────────
def find_registry(root: Path) -> Path:
    for c in (root / ".claude" / "rules" / "registry.yaml", root / "rules" / "registry.yaml"):
        if c.exists(): return c
    sys.exit("pipeline.py: no registry.yaml under .claude/rules/ or rules/")

def load_reg(root: Path) -> Dict[str, Any]:
    p = find_registry(root); return rl.load_yaml_subset(p.read_text())

def declared_manuscript(root: Path) -> Path:
    claude = root / "CLAUDE.md"
    if not claude.exists(): sys.exit("pipeline.py: CLAUDE.md not found — declare `manuscript: <file>.qmd` in it (D-8)")
    hits = re.findall(r"^manuscript:\s*(\S+\.qmd)\s*$", claude.read_text(), re.M)
    if len(hits) != 1:
        sys.exit(f"pipeline.py: CLAUDE.md must declare exactly one `manuscript: <file>.qmd` line (found {len(hits)})")
    m = root / hits[0]
    if not m.exists(): sys.exit(f"pipeline.py: declared manuscript {hits[0]} does not exist")
    return m

def rendered_output(ms: Path) -> Optional[Path]:
    cands = [ms.with_suffix(".pdf"), ms.with_suffix(".docx"), ms.with_suffix(".html")]
    ex = [c for c in cands if c.exists()]
    return max(ex, key=lambda p: p.stat().st_mtime) if ex else None

# ── state ───────────────────────────────────────────────────────────────────
def state_path(root: Path) -> Path: return root / STATE_REL

def empty_state(root: Path, ms: Path) -> Dict[str, Any]:
    return {"schema_version": 2, "project": root.name, "manuscript": str(ms.relative_to(root)), "updated": now(),
            "components": {}, "sections": {}, "strikes": {}, "blocked_by": None, "overall": None,
            "verify_claims": None, "deposit": None}

def load_state(root: Path) -> Dict[str, Any]:
    p = state_path(root)
    if not p.exists(): sys.exit("pipeline.py: no pipeline_state.json — run `pipeline.py state init`")
    return json.loads(p.read_text())

def save_state(root: Path, st: Dict[str, Any]) -> None:
    st["updated"] = now(); state_path(root).parent.mkdir(parents=True, exist_ok=True)
    state_path(root).write_text(json.dumps(st, indent=2) + "\n")

def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()

def append_receipt(root: Path, entry: Dict[str, Any]) -> None:
    """One JSON line per recorded score, binding the verdict to the exact bytes it scored.

    COMMITTED, like pipeline_state.json (`.claude/rules/logging.md`: "replication
    provenance") — unlike agent_dispatch.jsonl, this is not session mechanics, it is the
    audit trail a later reader needs to know a recorded PASS was about the manuscript as it
    stood at record time, not as it stands now. Append-only: never rewritten, never pruned.
    """
    p = root / RECEIPTS_REL
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a") as f:
        f.write(json.dumps(entry) + "\n")

# ── results fingerprint & staleness ─────────────────────────────────────────
def read_fingerprint(root: Path) -> Optional[Dict[str, Any]]:
    p = root / FINGERPRINT_REL
    return json.loads(p.read_text()) if p.exists() else None

def current_fingerprint(root: Path, ms: Path) -> Dict[str, Optional[str]]:
    fp = read_fingerprint(root) or {}
    return {"estimates": fp.get("estimates_hash"), "design": dsb.design_hash(ms.read_text())}

def git_head(root: Path) -> Optional[str]:
    try:
        r = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True)
    except OSError:
        return None
    return r.stdout.strip() if r.returncode == 0 else None

def stale_reason(root: Path, ms: Path, comp: str, entry: Dict[str, Any]) -> Optional[str]:
    """Why a strategy/manuscript/referees score no longer stands, or None.

    Off for a paper that is not retrofitted: no lock file and no fingerprint file. A lock FILE
    counts as locked even if corrupt (fail closed, as design_state does)."""
    if comp not in STALE_ON_CHANGE or not entry: return None
    cur = current_fingerprint(root, ms); locked = (root / dsb.LOCK_REL).exists()
    if cur["estimates"] is None:
        return ("no render_fingerprint.json — render the manuscript (its fingerprint chunk writes it)"
                if locked else None)
    fp = entry.get("fingerprint") or {}
    if fp.get("estimates") != cur["estimates"] or fp.get("design") != cur["design"]:
        clears = {"manuscript": "a whole-manuscript writer-critic round", "strategy": "a strategist-critic round",
                  "referees": "a new referee round"}[comp]
        return f"STALE: {comp} score earned under an older fingerprint — re-score with {clears}"
    return None

def stale_components(root: Path) -> Dict[str, str]:
    if not state_path(root).exists(): return {}
    ms = declared_manuscript(root); comps = (load_state(root).get("components") or {})
    return {c: r for c, e in comps.items() if (r := stale_reason(root, ms, c, e))}

def stale_cmd(root: Path) -> int:
    bad = stale_components(root)
    for c, r in bad.items(): print(f"STALE {c}: {r}")
    if not bad: print("stale: none")
    return 1 if bad else 0

def entry_stale(root: Path, ms: Path, st: Dict[str, Any], comp: str) -> Optional[str]:
    return stale_reason(root, ms, comp, (st.get("components") or {}).get(comp) or {})

def validate_state(st: Dict[str, Any], reg: Dict[str, Any]) -> List[str]:
    p: List[str] = []
    if st.get("schema_version") != 2: p.append("schema_version must be 2 (legacy clo-author shape is not accepted)")
    for k, t in [("project", str), ("manuscript", str), ("updated", str), ("components", dict), ("sections", dict), ("strikes", dict)]:
        if not isinstance(st.get(k), t): p.append(f"{k} must be {t.__name__}")
    comps = set(reg["components"])
    for c, e in (st.get("components") or {}).items():
        if c not in comps: p.append(f"components.{c}: not a registry component")
        if not isinstance(e, dict) or not isinstance(e.get("score"), (int, float)) or not 0 <= e["score"] <= 100:
            p.append(f"components.{c}: score must be a number in 0..100")
        for k in ("critic", "report", "at"):
            if not isinstance((e or {}).get(k), str): p.append(f"components.{c}: {k} must be a string")
        d = (e or {}).get("deductions")
        if d is not None and (isinstance(d, bool) or not isinstance(d, (int, float)) or d < 0):
            p.append(f"components.{c}: deductions must be a non-negative number when present")
    for a in (st.get("strikes") or {}):
        if a not in reg["agents"]: p.append(f"strikes.{a}: not a registry agent")
    vc = st.get("verify_claims")
    if vc is not None:
        if not isinstance(vc, dict) or vc.get("result") not in ("pass", "fail") \
                or not isinstance(vc.get("report"), str) or not isinstance(vc.get("at"), str):
            p.append("verify_claims: must be null or {result: pass|fail, report: str, at: str}")
    dep = st.get("deposit")
    if dep is not None:
        if not isinstance(dep, dict) or not all(isinstance(dep.get(k), str) for k in ("repository", "url", "report", "at")):
            p.append("deposit: must be null or {repository: str, url: str, report: str, at: str}")
    return p

# ── score ───────────────────────────────────────────────────────────────────
def compute_overall(st, reg) -> Tuple[Optional[float], Dict[str, float]]:
    w = rl.component_weights(reg); scored = {c: e["score"] for c, e in st.get("components", {}).items()}
    used = {c: w[c] for c in scored if c in w}
    if not used: return None, {}
    tot = sum(used.values()); return round(sum(scored[c] * used[c] for c in used) / tot, 2), used

def deduction_note(entry: Dict[str, Any]) -> str:
    """What stands behind a score, for `score` and `next`.

    Critics start at 100, deduct per rubric and floor at 0 — so 185 points of deductions and
    817 both record as 0, and two floored papers read as equally far from 80 (observed on two
    adoptions, 2026-09-13). The unfloored total is the only thing that still ranks them. A
    floored score with no total is flagged rather than left silent: it is exactly the case
    where the ranking was lost."""
    d = entry.get("deductions")
    if d is None:
        return "  (floored — deductions not recorded)" if entry.get("score") == 0 else ""
    return f"  ({'floored; ' if entry.get('score') == 0 else ''}{d:g} deducted)"

# ── dispatch log ────────────────────────────────────────────────────────────
def read_log(root: Path) -> List[Dict[str, Any]]:
    p = root / LOG_REL
    if not p.exists(): return []
    out = []
    for ln in p.read_text().splitlines():
        try: out.append(json.loads(ln))
        except json.JSONDecodeError: continue
    return out

def append_log(root: Path, agent: str, source: str = "pipeline.py") -> None:
    p = root / LOG_REL; p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a") as f: f.write(json.dumps({"at": now(), "agent": agent, "source": source}) + "\n")

def last_completion(log, agent) -> Optional[str]:
    ats = [e["at"] for e in log
           if isinstance(e, dict) and e.get("agent") == agent and isinstance(e.get("at"), str)]
    return max(ats) if ats else None

# ── predicates ──────────────────────────────────────────────────────────────
class Ctx:
    def __init__(self, root: Path, reg, agent: Optional[str]):
        self.root, self.reg, self.agent = root, reg, agent
        self._ms: Optional[Path] = None
    @property
    def ms(self) -> Path:
        if self._ms is None: self._ms = declared_manuscript(self.root)
        return self._ms

HASH_LABEL_RE = re.compile(r"^#\|\s*label:\s*([A-Za-z0-9_-]+)", re.M)
BRACE_NAMED_LABEL_RE = re.compile(r'^```\{[a-zA-Z]+[^}\n]*?\blabel\s*=\s*["\']([A-Za-z0-9_-]+)["\']', re.M)
BRACE_POSITIONAL_LABEL_RE = re.compile(r"^```\{[a-zA-Z]+[ \t]+([A-Za-z0-9_-]+)\s*[,}]", re.M)

def chunk_labels(ms: Path) -> List[str]:
    """Every chunk label in the manuscript, in whichever of Quarto's three spellings a chunk
    uses: a `#\\| label:` option line, the brace-header positional form (`{r foo, ...}`), or the
    brace-header named form (`{r, label="foo"}`). `#\\| label:` alone undercounts by
    construction: tested against a real 80-chunk manuscript, 79 chunks carried their label in
    the brace header and only one (`setup`) used `#\\| label:` — so the pre-fix version returned
    a single label for the whole document (Phase 1.1)."""
    text = ms.read_text()
    return HASH_LABEL_RE.findall(text) + BRACE_NAMED_LABEL_RE.findall(text) + BRACE_POSITIONAL_LABEL_RE.findall(text)

# The subset of quarto_structure_check.py's finding kinds decidable from chunk code alone —
# label prefix, caption placement, the obsolete quarto.version hack — independent of whether
# prose or a render exist yet. `typed-ref`, `orphan-label` and `dangling-ref` are excluded: they
# depend on prose the writer has not drafted at `post coder` / `pre writer` time, so gating on
# them here would couple the coder stage to work that is not the coder's to close.
CHUNK_STRUCTURE_KINDS = {"label-prefix", "caption-in-r", "quarto-version-hack"}
CHUNK_FINDING_RE = re.compile(r":\d+: \[(" + "|".join(CHUNK_STRUCTURE_KINDS) + r")\] (.+)$")

def chunk_structure_findings(root: Path, ms: Path) -> List[str]:
    """The `chunk` predicate's `n >= min` count cannot fail on prefix correctness — a manuscript
    with 34 correct `tbl-*` chunks and one stray `tab-*` chunk still has ≥ 1 `tbl-*` label
    (Phase 1.2). This asks the linked project's own quarto_structure_check.py instead, the same
    script `/tools commit` already runs, so the two never disagree about what native Quarto
    structure means."""
    script = root / ".claude" / "scripts" / "quarto_structure_check.py"
    if not script.exists(): return ["quarto_structure_check.py: .claude/scripts/quarto_structure_check.py not linked"]
    p = subprocess.run([sys.executable, str(script), str(ms.relative_to(root))], cwd=root, capture_output=True, text=True)
    return [f"[{m.group(1)}] {m.group(2)}" for ln in p.stdout.splitlines() if (m := CHUNK_FINDING_RE.search(ln))]

SOURCE_CALL_RE = re.compile(r"(?<![.\w])source\s*\(")

def source_calls(ms: Path) -> List[int]:
    """INV-19b: no `source()` call inside any chunk — the one construct
    content-invariants.md attributed to the lint hook although the lint hook never checked
    for it (tested: seven prohibited constructs planted in one chunk, `source()` was the only
    one of seven the since-deleted lint hook missed). Reuses qmd_chunks.py's own chunk-body extraction —
    its stated purpose is exactly this: line numbers identical to the .qmd source (Phase 1.4).
    Comment-only lines are skipped, matching the old lint hook's convention for the sibling
    INV-19a checks."""
    import qmd_chunks
    lines = qmd_chunks.extract(ms.read_text().split("\n"))
    return [i + 1 for i, l in enumerate(lines) if not l.lstrip().startswith("#") and SOURCE_CALL_RE.search(l)]

HEADING_RE = re.compile(r"^#{1,6}\s+(.+?)\s*(?:\{[^}]*\})?\s*$")
FENCE_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")

def headings(path: Path) -> List[str]:
    """ATX headings outside fenced code. A `#` comment in a memo's pseudo-code or a manuscript's
    R chunk is code, not a section, and must not satisfy a `section` predicate. Fences follow
    CommonMark: a fence closes only on a run of the same character at least as long, with
    nothing after it — so ```` survives a nested ```r block and ``` is not closed by ~~~."""
    out: List[str] = []; fence: Optional[str] = None
    for ln in path.read_text().splitlines():
        m = FENCE_RE.match(ln)
        if fence is None:
            if m and not (m.group(1)[0] == "`" and "`" in m.group(2)): fence = m.group(1); continue
            h = HEADING_RE.match(ln)
            if h: out.append(h.group(1).strip())
        elif m and m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence) and not m.group(2).strip():
            fence = None
    return out

SECTION_NUMBER_RE = re.compile(r"^(?:section\s+)?\d+(?:\.\d+)*[.:)]?\s+", re.I)
TRAILING_QUALIFIER_RE = re.compile(r"\s*\([^()]*\)\s*$")

def section_key(heading: str) -> str:
    """A heading reduced to the section NAME it declares, for the `section` predicate.

    Exact text comparison failed every real strategy memo (verified 2026-09-25 on four
    projects): the shipped template itself writes `## 1. Estimand`, and authors add
    `Section 2:` prefixes, trailing qualifiers like `(C1)` or `(short)`, and change case. Those
    are typography. What remains must EQUAL the name — `Key Assumptions and Threats` is not
    the Threats section — so the tolerance cannot turn into substring matching."""
    h = SECTION_NUMBER_RE.sub("", heading.strip())
    while TRAILING_QUALIFIER_RE.search(h): h = TRAILING_QUALIFIER_RE.sub("", h)
    return " ".join(h.split()).casefold()

def is_fresh(root: Path, ms: Path) -> Tuple[bool, str]:
    """Every rendered output must be at least as new as every input.

    Deliberately checks the OLDEST output, not the newest. `rendered_output()`
    returns the newest of .pdf/.docx/.html for reporting, and freshness once used
    it — so a stale .docx passed as long as a newer .html sat beside it, and the
    `render` predicate then skipped rendering entirely. A gate whose job is to
    prove the manuscript still compiles was satisfied by an artifact of a format
    the project may not even publish.

    Failing closed costs a re-render when a leftover artifact from another format
    lingers; the message names the stale file so the fix is obvious (re-render, or
    delete the leftover). The alternative — trusting whichever file happens to be
    newest — silently certifies a deliverable nobody rebuilt.
    """
    outs = [c for c in (ms.with_suffix(".pdf"), ms.with_suffix(".docx"), ms.with_suffix(".html")) if c.exists()]
    if not outs: return False, "no rendered output"
    newest = ms.stat().st_mtime
    for f in (root / "data" / "raw").rglob("*"):
        if f.is_file(): newest = max(newest, f.stat().st_mtime)
    stale = [o for o in outs if o.stat().st_mtime < newest]
    if stale:
        return False, f"{', '.join(s.name for s in stale)} older than newest input"
    return True, f"{', '.join(o.name for o in outs)} vs newest input"

RENDER_WARNING_RE = re.compile(r"WARNING.*?(?:crossref|cross-reference)", re.I)

def run_render(root: Path, target: Path) -> Tuple[int, str]:
    """`quarto render <target>` from the project root: (exit code, stdout + stderr)."""
    p = subprocess.run(["quarto", "render", str(target.relative_to(root))], cwd=root, capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr

def do_render(root: Path, target: Path) -> Tuple[bool, str]:
    """`returncode == 0` is not "the render is clean": tested on Quarto 1.9.37, a dangling
    `@tbl-`/`@fig-` produces `WARNING … Unable to resolve crossref @tbl-x` and still exits 0.
    Raw LaTeX citation/reference macros produce no warning at all — that case is not caught
    here; it needs quarto_structure_check.py's source-level `dangling-ref`/`label-prefix` checks, which the
    `chunk` predicate already wires in (Phase 1.2). This function closes the half the exit code
    silently passed: an unresolved cross-reference that DOES surface, in the log, as a warning
    quarto itself chose not to fail on (Phase 1.3)."""
    rc, out = run_render(root, target)
    lines = out.strip().splitlines()
    if rc != 0:
        return False, lines[-1] if lines else ""
    warn = RENDER_WARNING_RE.search(out)
    if warn:
        return False, f"exit 0 but {warn.group(0).strip()}"
    return True, ""

def run_script(root: Path, name: str, *args: str) -> Tuple[Optional[int], str]:
    """A linked `.claude/scripts/<name>` run from the project root: (exit code, stdout + stderr),
    or (None, why) when the project does not link it."""
    script = root / ".claude" / "scripts" / name
    if not script.exists(): return None, f".claude/scripts/{name} not linked"
    p = subprocess.run([sys.executable, str(script), *args], cwd=root, capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr

CRITIC_INPUTS_REL = Path("quality_reports") / "critic_inputs"

def critic_inputs(root: Path) -> int:
    """The mechanical half of writer-critic's Render category (ledger L-005). The critic has no
    Bash — `.claude/rules/agents.md` §2 removed it on purpose — so the dispatching skill runs
    this and names the log in the dispatch. Always renders: the category counts WARNINGs, and a
    render skipped as fresh leaves nothing to count. Exit 0 whenever the log is written: a
    failing render or a typed number is a finding for the critic to score, not a reason to
    withhold the log. `*.log` is gitignored by the seeded .gitignore — session mechanics."""
    ms = declared_manuscript(root); rel = str(ms.relative_to(root))
    d = root / CRITIC_INPUTS_REL; d.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d_%H%M%S")
    log = d / f"writer-critic_{stamp}.log"; n = 2
    while log.exists(): log = d / f"writer-critic_{stamp}_{n}.log"; n += 1
    parts = [f"# critic-inputs: {rel} at {now()}"]; summary = []
    rrc, out = run_render(root, ms)
    parts.append(f"## quarto render {rel} — exit {rrc}\n{out.rstrip()}"); summary.append(f"render exit {rrc}")
    prc, out = run_script(root, "prose_number_check.py", rel)
    parts.append(f"## prose_number_check.py {rel} — " + (f"skipped: {out}" if prc is None else f"exit {prc}\n{out.rstrip()}"))
    summary.append("prose-check " + ("skipped" if prc is None else f"exit {prc}"))
    src_rc, out = run_script(root, "source_check.py", rel, "--root", str(root))
    if src_rc is None:
        parts.append(f"## source_check.py {rel} — skipped: {out}")
        summary.append("source-check skipped")
    else:
        parts.append(f"## source_check.py {rel} — exit {src_rc}\n{out.rstrip()}")
        n_warnings = sum(1 for line in out.splitlines() if line.startswith("source-check:"))
        summary.append(f"source-check {n_warnings} warnings")
    pdf = ms.with_suffix(".pdf")
    if rrc != 0:
        why = "render failed — any PDF on disk predates this run"
    elif not pdf.exists():
        why = f"no {pdf.name} (not a PDF render)"
    else:
        why = None
    if why:
        parts.append(f"## check_render.py — skipped: {why}"); summary.append("check_render skipped")
    else:
        tex_log = pdf.with_suffix(".log")  # Quarto removes it after a successful render (tested)
        extra = ["--latex-log", str(tex_log.relative_to(root))] if tex_log.exists() else []
        crc, out = run_script(root, "check_render.py", str(pdf.relative_to(root)), *extra)
        parts.append(f"## check_render.py {pdf.name} — " + (f"skipped: {out}" if crc is None else f"exit {crc}\n{out.rstrip()}"))
        summary.append("check_render " + ("skipped" if crc is None else f"exit {crc}"))
        parts.append("latex log: " + (f"passed {tex_log.name}" if extra else "absent"))
    # plan 2026-12-18 B4: the form against the target journal's norms; writer-critic scores Journal form from it.
    jrc, out = run_script(root, "journal_form_check.py", rel, "--root", str(root))
    parts.append(f"## journal_form_check.py {rel} — " + (f"skipped: {out}" if jrc is None else f"exit {jrc}\n{out.rstrip()}"))
    summary.append("journal-form " + ("skipped" if jrc is None else f"exit {jrc}"))
    log.write_text("\n\n".join(parts) + "\n")
    print(" · ".join(summary)); print(f"critic-inputs: {log.relative_to(root)}"); return 0


def _scored_component(reg, critic: str) -> Optional[str]:
    for c, e in reg["components"].items():
        if e.get("scored_by") == critic: return c
    return None

def dispatch_ok(root: Path, reg, critic: str, author_request: bool) -> int:
    """Exit 1 (PASSED-UNCHANGED) only when the critic's component passed the commit gate, is not
    stale, and the manuscript's bytes equal those the latest whole-component receipt scored.
    Anything uncertain exits 0: this never prevents a needed review."""
    try:
        if author_request: return 0
        comp = _scored_component(reg, critic)
        if not comp or not state_path(root).exists(): return 0
        entry = load_state(root)["components"].get(comp)
        if not entry or entry.get("score") is None or entry["score"] < GATES["commit"][0]: return 0
        ms = declared_manuscript(root)
        if stale_reason(root, ms, comp, entry): return 0
        rp = root / RECEIPTS_REL
        if not rp.exists(): return 0
        last = None
        for ln in rp.read_text().splitlines():
            try: r = json.loads(ln)
            except ValueError: continue
            if r.get("component") == comp and not r.get("scope"): last = r
        if not last or last.get("manuscript_sha256") != sha256_file(ms): return 0
    except Exception:
        return 0
    print(f"PASSED-UNCHANGED: {comp} scored {entry['score']:g} on these exact manuscript bytes "
          f"— do not re-dispatch {critic} (pass --author-request if the author asked for a re-review)")
    return 1

def critic_context(root: Path, reg, critic: str) -> int:
    """Round 2+ context for a critic: the ledger rows for the creators it reviews, and the
    manuscript diff since the last scored round."""
    import findings_ledger as fl
    creators = [a for a, e in reg["agents"].items() if e.get("critic") == critic]
    comp = _scored_component(reg, critic); ms = declared_manuscript(root); rel = ms.relative_to(root).as_posix()
    parts = [f"# critic-context: {critic} at {now()}"]
    cols = fl.LEDGER_COLS
    lines = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for r in fl.rows(root / fl.LEDGER_REL):
        if r["creator"] in creators: lines.append("| " + " | ".join(r[c] for c in cols) + " |")
    parts.append(f"## Findings ledger — creators: {', '.join(creators) or 'none'}\n" + "\n".join(lines))
    head = None
    try:
        if comp and state_path(root).exists(): head = (load_state(root)["components"].get(comp) or {}).get("head")
    except Exception: head = None
    diff = None
    if head:
        try:
            r = subprocess.run(["git", "diff", head, "--", rel], cwd=root, capture_output=True, text=True)
            if r.returncode == 0: diff = r.stdout
        except OSError: pass
    parts.append(f"## Manuscript diff since the last scored round ({rel})\n" +
                 (("```diff\n" + diff.rstrip() + "\n```" if diff.strip() else "no changes since the last scored round")
                  if diff is not None else "no prior scored round"))
    d = root / CRITIC_INPUTS_REL; d.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d_%H%M%S")
    f = d / f"{critic}_context_{stamp}.md"; n = 2
    while f.exists(): f = d / f"{critic}_context_{stamp}_{n}.md"; n += 1
    f.write_text("\n\n".join(parts) + "\n")
    print(f"critic-context: {f.relative_to(root)}"); return 0


NOT_RETRO_FIX = ("add a design: block to the manuscript front matter and have the author sign it in chat "
                 "(`Sign design` in a dialog or `approve design sign`, core rule 13)")

# Author ruling 2026-12-11 (amends the same day's NOT-RETROFITTED ruling): a paper begun before the
# pipeline may carry a project CLAUDE.md line `design-exempt: <the author's reason>`. With no design:
# block and no lock its state is EXEMPT, which passes design status, the design-lock predicate and
# commit-check's design line; every other gate (prose, cold-render receipt, structure, sweep, ledger)
# applies in full. A paper with a block or a lock is never exempt: the line is ignored there.
DESIGN_OK = ("SIGNED", "EXEMPT")

def design_exempt(root: Path) -> Optional[str]:
    claude = root / "CLAUDE.md"
    if not claude.exists(): return None
    hits = re.findall(r"^design-exempt:[ \t]*(\S.*?)[ \t]*$", claude.read_text(errors="ignore"), re.M)
    return hits[0] if hits else None

def design_state(root: Path, ms: Path, text: Optional[str] = None) -> Tuple[str, str]:
    h = dsb.design_hash(ms.read_text() if text is None else text)
    bad = ("CHANGED", "design_lock.json unreadable — restore it from git or ask the author")
    lock = None
    if (root / dsb.LOCK_REL).exists():          # existence, not the parsed value, decides "a lock exists"
        try: lock = dsb.read_lock(root)
        except (ValueError, OSError): return bad
        need = ("hash", "block") + (("reason",) if isinstance(lock, dict) and lock.get("status") == "unlocked" else ())
        if not isinstance(lock, dict) or any(k not in lock for k in need): return bad
    if lock is None and h is None and design_exempt(root):
        return "EXEMPT", f"no design: block; author exemption in CLAUDE.md: {design_exempt(root)}"
    if lock is None:
        return ("NOT-RETROFITTED", "no design: block and no lock") if h is None else \
               ("UNSIGNED", "design: block present, never signed — the author approves (`Sign design` in a dialog, or `approve design sign`)")
    if h is None:
        return "CHANGED", "design_lock.json exists but the manuscript has no design: block"
    if lock.get("status") == "unlocked":
        return "UNLOCKED", f"amendment open since {lock.get('unlocked_at')}: {lock.get('reason')}"
    if h != lock.get("hash"):
        return "CHANGED", "design: block differs from the signed lock — restore it, or the author approves `design unlock` in chat first"
    return "SIGNED", f"signed {lock.get('signed_at')} by {lock.get('signer')}"

def design_check_problems(root: Path, text: str) -> List[str]:
    """What blocks `design sign`. Power and size are INFORMATION ONLY (author ruling 2026-12-11): what is
    still required is that each check is recorded and names an existing file under explorations/; the
    MDE-vs-target and 0.07-0.13 size refusals are gone (see dsb.power_size_notes, printed at sign and
    status). The models: map (every model's comparison windows vs the headline's) is validated here."""
    probs: List[str] = []
    for name in ("power", "size"):
        if not dsb.has_check(text, name):
            probs.append(f"design.checks.{name} missing — run it in explorations/ and record the result"); continue
        f = dsb.check_field(text, name, "file")
        if not f: probs.append(f"design.checks.{name} names no file:")
        elif not f.startswith("explorations/"): probs.append(f"design.checks.{name}.file {f} is not under explorations/")
        elif not (root / f).is_file(): probs.append(f"design.checks.{name}.file {f} does not exist")
    labels = [lab for lab, _ in r_chunks(text) if lab]
    probs += dsb.models_problems(text, labels)
    return probs

def design_cmd(root: Path, a) -> int:
    ms = declared_manuscript(root); text = ms.read_text(); st, why = design_state(root, ms)
    if a.op == "status":
        print(f"design: {st} — {why}" + (f" — {NOT_RETRO_FIX}" if st == "NOT-RETROFITTED" else ""))
        for n in dsb.power_size_notes(text): print("  " + n)
        return 0 if st in DESIGN_OK else 1
    if a.op == "seed-amendment":
        if not all((a.date, a.field, a.old, a.new, a.reason)):
            sys.exit("usage: design seed-amendment --date YYYY-MM-DD --field F --old O --new N --reason R")
        if st != "UNSIGNED": print(f"design seed-amendment: refused — only before the first signing (status {st})"); return 1
        dsb.append_amendments(root, [{"date": a.date, "field": a.field, "old": a.old, "new": a.new, "reason": a.reason}],
                              heading=f"Amendment (seeded at retrofit) — {a.date}")
        print("design: amendment seeded"); return 0
    if a.op == "sign":
        if not a.signer: sys.exit("usage: design sign --signer NAME")
        new_block = dsb.design_block(text)
        if new_block is None: print("design sign: no design: block in the manuscript front matter"); return 1
        probs = design_check_problems(root, text) + premise_gate(root, ms, text)
        if probs: print("design sign: refused — " + "; ".join(probs)); return 1
        if st == "SIGNED": print("design sign: already signed and unchanged"); return 0
        if st == "CHANGED":
            print("design sign: refused — " + (why if "unreadable" in why else "the block changed without `design unlock`")); return 1
        lock = dsb.read_lock(root) or {}; rows: List[Dict[str, str]] = []
        if st == "UNLOCKED":
            rows = dsb.amendment_rows(lock["block"], new_block, now()[:10], lock["reason"])
            if dsb.needs_rerun(rows, lock["block"], new_block) and not dsb.checks_changed(rows):
                print("design sign: note — the amendment touches the inference rule, sample, treatment or an outcome; "
                      "re-run the power and size explorations and record the new results in design.checks (information only, not a refusal)")
        ok, msg = tok.consume(root, "sign", dsb.design_hash(text))
        if not ok: print(f"design sign: refused — {msg}"); return 1
        if rows:
            diff = "\n".join(difflib.unified_diff(dsb._normalise(lock["block"]), dsb._normalise(new_block),
                                                  "signed", "amended", lineterm="", n=0))
            dsb.append_amendments(root, rows, heading=f"Amendment — {now()[:10]} (re-signed by {a.signer})", diff=diff)
        dsb.write_lock(root, {"status": "signed", "hash": dsb.design_hash(text), "block": new_block,
                              "signed_at": now(), "signer": a.signer, "approved_at": msg})
        for n in dsb.power_size_notes(text): print("  " + n)
        print("design: SIGNED" + (f" — {len(rows)} amendment row(s) recorded" if rows else "")); return 0
    if a.op == "unlock":
        if not a.reason: sys.exit("usage: design unlock --reason TEXT (the author's reason, verbatim)")
        if st != "SIGNED": print(f"design unlock: refused — status is {st}"); return 1
        ok, msg = tok.consume(root, "unlock", dsb.design_hash(text), reason=a.reason)
        if not ok: print(f"design unlock: refused — {msg}"); return 1
        lock = dsb.read_lock(root); lock.update({"status": "unlocked", "reason": a.reason, "unlocked_at": now()})
        dsb.write_lock(root, lock)
        print("design: UNLOCKED — edit the design: block, show it to the author, who approves `design sign` in chat"); return 0
    return 2

# ── premises (plan 2026-12-18, A1–A3) ─────────────────────────────────────────
def premise_gate(root: Path, ms: Path, text: Optional[str] = None) -> List[str]:
    """Why the premises the design rests on do not stand (empty = pass); see premise_registry.gate_problems."""
    prem.label_fn = chunk_labels
    text = ms.read_text() if text is None else text
    exempt = dsb.design_block(text) is None and bool(design_exempt(root))
    return prem.gate_problems(root, ms, text, exempt=exempt)

def premise_cmd(root: Path, a) -> int:
    import findings_ledger as fl
    prem.label_fn = chunk_labels
    path = root / prem.PREMISES_REL; op = a.op
    try: ms: Optional[Path] = declared_manuscript(root)
    except SystemExit: ms = None
    if op == "add":
        if not a.kind or not a.claim: print("premise add: requires --kind " + "|".join(prem.KINDS) + " and --claim TEXT"); return 2
        try: pid = prem.add(path, a.kind, a.claim)
        except ValueError as e: print(f"premise add: {e}"); return 2
        print(f"premise: added {pid} (UNVERIFIED)" + (" — needs a challenge before verify" if prem.needs_challenge(prem.by_id(path)[pid]) else "")); return 0
    if op == "show":
        for r in prem.rows(path):
            print(f"{r['id']}  {r['kind']}  {r['status']}  {r['claim']}" + (f"\n    evidence: {r['evidence']}" if r['evidence'] else "")
                  + (f"\n    challenge: {r['challenge']}" if r['challenge'] else ""))
        return 0
    if op == "review":
        if not a.report: print("premise review: requires --report quality_reports/reviews/premise-critic_<YYYY-MM-DD>.md"); return 2
        probs, rec = prem.review_record_problems(root, ms, a.report)
        if probs: print("premise review: refused — " + "; ".join(probs)); return 1
        (root / prem.REVIEW_REL).write_text(json.dumps(rec, indent=2) + "\n")
        counts = {v: sum(1 for x in rec["verdicts"].values() if x == v) for v in prem.REVIEW_VERDICTS}
        print("premise review: recorded " + rec["report"] + " — " + ", ".join(f"{n} {v}" for v, n in counts.items())
              + f", {len(rec['unregistered'])} unregistered")
        for p in prem.review_problems(root, ms.read_text() if ms else None): print("TODO " + p)
        return 0
    if op == "gate":
        if ms is None: print("premise gate: no declared manuscript"); return 1
        probs = premise_gate(root, ms)
        for p in probs: print("MISSING " + p)
        print("premise gate: " + ("PASS" if not probs else "FAIL")); return 1 if probs else 0
    row = prem.by_id(path).get(a.id or "")
    if row is None: print(f"premise {op}: no such premise {a.id!r}"); return 1
    if op == "challenge":
        searches = [tuple(s) for s in (a.search or [])]
        probs = prem.challenge_problems(searches, a.verdict or "")
        if row["status"] == "CONTRADICTED": probs.append(f"{a.id} is already CONTRADICTED")
        if probs: print(f"premise challenge: refused — " + "; ".join(probs)); return 1
        fields = {"challenge": prem.challenge_text(searches, a.verdict), "checked": prem.today()}
        if a.verdict == "contradicted":
            fields["status"] = "CONTRADICTED"
            found = "; ".join(f"{p}: {q} → {f}" for p, q, f in searches)
            fl.add_question(root / fl.QUESTIONS_REL,
                            f"Premise {a.id} is contradicted: \"{row['claim']}\". What the searches found: {found}. "
                            "Every model resting on it is stopped. How should the design change (drop or replace the unit, "
                            "date or rule)? This is a model-specification question, not a wording one.",
                            f"design sign and every model resting on {a.id}")
        prem.update(path, a.id, **fields)
        print(f"premise: {a.id} challenge recorded, verdict {a.verdict}" + (" — CONTRADICTED; question filed for the author" if a.verdict == "contradicted" else ""))
        return 0
    if op == "verify":
        probs = prem.verify_problems(root, ms, row, a.evidence or "")
        if probs: print("premise verify: refused — " + "; ".join(probs)); return 1
        prem.update(path, a.id, status="VERIFIED", evidence=a.evidence, checked=prem.today())
        print(f"premise: {a.id} VERIFIED"); return 0
    return 2

def producer_hint(pred: Dict[str, Any], ok: bool) -> str:
    """The `— run `/skill`` tail on a failing predicate. Shared by run_preds() and the
    `any_of` branch of evaluate(): `producer` is declared PER PREDICATE, and an any_of's
    branches carry their own, so composing a description without consulting each branch's
    key silently drops exactly the hint the user needs (strategist declared /lit-position
    and /discover data on its two branches and printed neither)."""
    return f" — run `{pred['producer']}`" if (not ok and pred.get("producer")) else ""

def evaluate(pred: Dict[str, Any], ctx: Ctx, post: bool = False) -> Tuple[bool, str]:
    t = pred["type"]; root = ctx.root
    if t == "path":
        n = len(glob.glob(str(root / pred["glob"]), recursive=True)); need = int(pred.get("min", 1))
        return n >= need, f"path {pred['glob']} ({n} found, need {need})"
    if t == "section":
        files = [ctx.ms] if pred["file"] == "manuscript" else [Path(p) for p in glob.glob(str(root / pred["file"]))]
        where = pred["file"]
        if pred.get("select") == "newest" and files:
            # One file per round, never overwritten (strategy memos): `any` would let a complete
            # earlier round mask a newer one missing a required section. The newest is the one
            # whose name sorts last — see registry_lib._check_pred on names versus mtimes.
            files = [max(files, key=lambda f: f.name)]; where = str(files[0].relative_to(root))
        want = section_key(pred["heading"])
        ok = any(want in map(section_key, headings(f)) for f in files if f.exists())
        return ok, f"heading '{pred['heading']}' in {where}"
    if t == "score":
        st = json.loads(state_path(root).read_text()) if state_path(root).exists() else {"components": {}}
        if pred["component"] == "overall":
            ov, _ = compute_overall(st, ctx.reg); val = ov
        else:
            val = st.get("components", {}).get(pred["component"], {}).get("score")
        ok = val is not None and val >= float(pred["min"])
        desc = f"{pred['component']} score ≥ {pred['min']} (have {val})"
        # A stale score fails a `post` gate (the stage reopens) and a `pre` gate only for the
        # manuscript component: a stale strategy or referee score reopens its own stage but never
        # blocks the next creator (author ruling 2026-10-17).
        why = entry_stale(root, ctx.ms, st, pred["component"]) if pred["component"] != "overall" else None
        if why and (post or pred["component"] == "manuscript"): return False, desc + " — " + why
        return ok, desc + (f" ({why})" if why else "")
    if t == "score-if-scored":
        # A component that HAS been scored must clear `min`; one never scored is ignored.
        # A MISSING state file is not "never scored" — defaulting to {} here would make the
        # predicate pass vacuously on any project that never ran `state init` (fail-open).
        desc = f"{pred['component']} score ≥ {pred['min']} if scored"
        sp = state_path(root)
        if not sp.exists():
            return False, desc + " — no pipeline_state.json (run `pipeline.py state init`)"
        st = json.loads(sp.read_text())
        val = st.get("components", {}).get(pred["component"], {}).get("score")
        if val is None:                                   # `is None`, never truthiness: 0.0 is a score
            return True, desc + " (never scored — not required yet)"
        why = entry_stale(root, ctx.ms, st, pred["component"])
        if why and (post or pred["component"] == "manuscript"): return False, desc + f" (have {val}) — " + why
        return val >= float(pred["min"]), desc + f" (have {val})" + (f" ({why})" if why else "")
    if t == "fresh":
        ok, why = is_fresh(root, ctx.ms); return ok, f"fresh: {why}"
    if t == "render":
        targets = [ctx.ms] if not pred.get("file") else [Path(p) for p in glob.glob(str(root / pred["file"]))]
        if not targets: return False, f"render: nothing matches {pred.get('file')}"
        for tg in targets:
            if tg == ctx.ms and is_fresh(root, ctx.ms)[0]: continue          # render only when stale
            ok, why = do_render(root, tg)
            if not ok: return False, f"render {tg.name} failed: {why}"
        return True, "render exit 0"
    if t == "critic-ran":
        # Both halves of the lifecycle contract live here, because run_preds() AUTO-APPENDS this
        # predicate for every agent with a critic. A hand-maintained `score` entry in `produces`
        # can be forgotten for one agent; this cannot. The score half requires a score that
        # POSTDATES the creator — a score from an earlier round reviewed earlier work.
        crit = rl.critic_of(ctx.reg, ctx.agent or "")
        if not crit: return True, "no critic declared"
        log = read_log(root); a, c = last_completion(log, ctx.agent), last_completion(log, crit)
        if a is None or c is None or c <= a:
            return False, f"critic-ran: {crit} has not completed after {ctx.agent} (creator {a}, critic {c})"
        ran = f"critic-ran: {crit} after {ctx.agent}"
        comp = (ctx.reg["agents"].get(ctx.agent or "") or {}).get("component")
        if comp in (None, "none"):      # keyed on the COMPONENT, never on the agent's name
            return True, ran + " (component none — nothing to score)"
        sp = state_path(root)
        if not sp.exists():
            return False, ran + f", but there is no pipeline_state.json to carry the {comp} score (run `pipeline.py state init`)"
        st = json.loads(sp.read_text())
        at = ((st.get("components") or {}).get(comp) or {}).get("at")
        if at is None:
            if st.get("sections"):
                return False, (ran + f", but {comp} is unscored: {len(st['sections'])} score(s) are recorded under "
                               "`sections` (a section-scoped critic score), and a section draft does not close the "
                               f"{ctx.agent} stage — record a {comp} score with no --scope")
            return False, ran + f", but recorded no {comp} score"
        if at <= a:
            return False, (ran + f", but the {comp} score is from an earlier round: scored at {at}, "
                           f"{ctx.agent} completed at {a} — re-score after the creator's last completion")
        # record-score refuses a --report path that does not exist (Phase 2.3), so this can only
        # go missing after the fact — moved, cleaned up, or a project gate touched it. Either way
        # the state file's own audit trail would be pointing at nothing.
        report = ((st.get("components") or {}).get(comp) or {}).get("report")
        if report and not (root / report).is_file():
            return False, ran + f", but its recorded report {report} no longer exists on disk"
        why = stale_reason(root, ctx.ms, comp, (st.get("components") or {}).get(comp) or {})
        if why is not None:
            return False, ran + " — " + why
        return True, ran + f", {comp} scored at {at} (creator {a}, critic {c})"
    if t == "prose-check":
        rc, out = run_script(root, "prose_number_check.py", str(ctx.ms.relative_to(root)))
        if rc is None: return False, "prose-check: " + out
        return rc == 0, "prose_number_check.py exit " + str(rc)
    if t == "chunk":
        n = sum(1 for l in chunk_labels(ctx.ms) if fnmatch.fnmatch(l, pred["label_glob"]))
        ok = n >= int(pred["min"])
        desc = f"chunks {pred['label_glob']} ({n} found, need {pred['min']})"
        if not ok: return False, desc
        bad = chunk_structure_findings(root, ctx.ms)
        if bad: return False, desc + f"; but quarto_structure_check.py: {'; '.join(bad[:2])}" + (f" (+{len(bad)-2} more)" if len(bad) > 2 else "")
        return True, desc
    if t == "no-source":
        hits = source_calls(ctx.ms)
        if hits: return False, f"no-source: source() at line(s) {', '.join(str(h) for h in hits)} (INV-19)"
        return True, "no-source: clean (INV-19)"
    if t == "design-lock":
        st, why = design_state(root, ctx.ms)
        return st in DESIGN_OK, f"design-lock: {st} — {why}" + (f" — {NOT_RETRO_FIX}" if st == "NOT-RETROFITTED" else "")
    if t == "model-sweep":
        return sweep_status(root)
    if t == "citation-sources":
        # plan 2026-12-18 A5: a paraphrase of a cited work names the passage the session read.
        rc, out = run_script(root, "citation_source_check.py", str(ctx.ms.relative_to(root)))
        if rc is None: return False, "citation-sources: " + out
        bad = [l for l in out.splitlines() if l.startswith("UNSOURCED")]
        return rc == 0, ("citation-sources: every citing sentence in the literature, hypothesis and theory sections is sourced"
                         if rc == 0 else f"citation-sources: {len(bad)} unsourced citing sentence(s), first {bad[0][10:] if bad else out.strip()[:200]}"
                         " — `python3 .claude/scripts/citation_source_check.py <manuscript>` lists them")
    if t == "verify-claims":
        return verify_claims_status(root, ctx)
    if t == "premises":
        # stage: strategy — before the design: block exists, /strategize's exit needs the premises
        # registered (none CONTRADICTED); once a block exists the full gate applies, as at sign.
        if pred.get("stage") == "strategy" and dsb.design_block(ctx.ms.read_text()) is None and not design_exempt(root):
            prem.label_fn = chunk_labels; probs = prem.registered_problems(root)
        else:
            probs = premise_gate(root, ctx.ms)
        return not probs, ("premises: every premise the design rests on is VERIFIED" if not probs else
                           "premises: " + "; ".join(probs[:4]) + (f" (+{len(probs)-4} more)" if len(probs) > 4 else "")
                           + " — `pipeline.py premise gate` lists them")
    if t == "journal-norms":
        # plan 2026-12-18 B3: no draft before the target journal's norms are measured from approved exemplars.
        probs, warns = jn.gate(root)
        if probs: return False, "journal-norms: " + "; ".join(probs[:4]) + (f" (+{len(probs)-4} more)" if len(probs) > 4 else "") + " — `pipeline.py norms status` lists them"
        return True, "journal-norms: norms measured from the approved exemplars, model paper approved" + "".join(f" (WARN {w})" for w in warns)
    if t == "journal-form":
        # plan 2026-12-18 B4 / D4: a measure beyond 1.5x the exemplars' range fails the writer stage.
        rc, out = run_script(root, "journal_form_check.py", str(ctx.ms.relative_to(root)), "--root", str(root))
        if rc is None: return False, "journal-form: " + out
        fails = [l[5:] for l in out.splitlines() if l.startswith("FAIL ")]
        return rc == 0, ("journal-form: no measure far outside the exemplars' range" if rc == 0 else
                         f"journal-form: {len(fails)} FAIL, first {fails[0] if fails else out.strip()[:200]} — `pipeline.py norms form` lists them")
    if t == "ledger-closed":
        import findings_ledger as fl
        b = fl.blocking(root / fl.LEDGER_REL, ctx.agent or "")
        return not b, ("ledger-closed: no open findings" if not b else
                       f"ledger-closed: {len(b)} open for {ctx.agent}: " + ", ".join(r["id"] for r in b[:5]))
    if t == "any_of":
        results = [(q, evaluate(q, ctx, post)) for q in pred["of"]]
        passed = any(ok for _, (ok, _d) in results)
        return passed, "any of: " + " | ".join(
            d + ("" if passed else producer_hint(q, ok)) for q, (ok, d) in results)
    return False, f"unknown predicate {t}"

def eval_preds(kind: str, agent: str, root: Path, reg) -> List[Tuple[bool, str]]:
    """Every verdict for `pre`/`post <agent>`, as (ok, line). `post` auto-appends `critic-ran`
    for any agent with a critic (see the predicate). Shared by run_preds() and next_report()."""
    e = reg["agents"][agent]; ctx = Ctx(root, reg, agent)
    preds = list(e["requires"] if kind == "pre" else e["produces"])
    if kind == "post" and rl.critic_of(reg, agent) and not any(p["type"] == "critic-ran" for p in preds):
        preds.append({"type": "critic-ran"})
    if kind == "post" and rl.critic_of(reg, agent) and not any(p["type"] == "ledger-closed" for p in preds):
        preds.append({"type": "ledger-closed"})
    out: List[Tuple[bool, str]] = []
    for p in preds:
        ok, desc = evaluate(p, ctx, post=(kind == "post"))
        out.append((ok, desc + producer_hint(p, ok)))
    return out

def run_preds(kind: str, agent: str, root: Path, reg) -> int:
    if agent not in reg["agents"]: sys.exit(f"pipeline.py: {agent!r} is not in the registry")
    rc = 0
    for ok, line in eval_preds(kind, agent, root, reg):
        print(("ok      " if ok else "MISSING ") + line)
        rc |= 0 if ok else 1
    print(f"{kind} {agent}: " + ("PASS" if rc == 0 else "FAIL"))
    return rc

# ── journal norms (plan 2026-12-18, B1–B4) ───────────────────────────────────
def norms_cmd(root: Path, a) -> int:
    if a.op == "status":
        probs, warns = jn.gate(root)
        for w in warns: print("WARN " + w)
        for p in probs: print("MISSING " + p)
        print("norms: " + ("PASS" if not probs else "FAIL")); return 1 if probs else 0
    if a.op == "form":
        rc, out = run_script(root, "journal_form_check.py", str(declared_manuscript(root).relative_to(root)), "--root", str(root))
        print(out.rstrip()); return 1 if rc is None else rc
    j, path, norms, probs = jn.load(root)
    if probs: print(f"norms {a.op}: refused — " + "; ".join(probs)); return 1
    ap = jn.read_approval(root) or {}
    if (ap.get("journal") or "").casefold() != j.casefold(): ap = {"journal": j}
    if a.op == "approve-exemplars":
        lp = jn.list_problems(root, norms)
        if lp: print("norms approve-exemplars: refused — " + "; ".join(lp)); return 1
        keys = jn.exemplar_keys(norms); h = jn.exemplars_hash(keys)
        ok, msg = tok.consume(root, "exemplars", h)
        if not ok: print(f"norms approve-exemplars: refused — {msg}"); return 1
        ap.update({"journal": j, "exemplars": keys, "exemplars_sha256": h, "exemplars_at": now(), "exemplars_token": msg})
        if ap.get("model") and ap["model"] not in keys: ap.pop("model", None); print("norms: the approved model paper is no longer an exemplar — approve a model paper again")
        jn.write_approval(root, ap); print(f"norms: exemplar list approved ({len(keys)} papers, {j})"); return 0
    if a.op == "approve-model":
        if not a.key: print("usage: norms approve-model <key>"); return 2
        keys = jn.exemplar_keys(norms)
        if a.key not in keys: print(f"norms approve-model: refused — {a.key} is not in the Exemplars table ({', '.join(keys)})"); return 1
        if ap.get("exemplars_sha256") != jn.exemplars_hash(keys):
            print("norms approve-model: refused — approve the exemplar list as it stands first"); return 1
        ok, msg = tok.consume(root, "model", None, reason=a.key)
        if not ok: print(f"norms approve-model: refused — {msg}"); return 1
        ap.update({"model": a.key, "model_at": now(), "model_token": msg})
        jn.write_approval(root, ap); print(f"norms: model paper {a.key} approved"); return 0
    return 2

# ── next: where the driver starts ───────────────────────────────────────────
def stage_creators(reg, comp: str) -> List[str]:
    """The agents whose work a component scores — creators and infrastructure, never the critic
    that scores it and never the referees a component aggregates."""
    return [a for a, e in reg["agents"].items()
            if e.get("component") == comp and e.get("role") in ("creator", "infrastructure")]

def next_report(root: Path, reg) -> int:
    """One line per component stage, in the registry's component order, then `next: <stage>`.

    A stage is CLOSED when its component score postdates every completion its creators have in
    the dispatch log — or when it has a score and its creators have NO completion at all. That
    second case is adoption: the work exists, the registry's own critic scored it (record-score
    refuses any other), but it never ran under this driver, or ran on a machine whose gitignored
    log did not travel with the clone. Without it an in-progress paper reads as unstarted and
    `run` restarts at literature. It is a statement about the SCORE, not about the round: `post`
    remains the in-run gate, and a creator completion after the score reopens the stage (OPEN).

    The frontier is the last CLOSED stage. An unscored stage behind it is SKIPPED — reported,
    excluded from `overall` by renormalisation, never suggested and never faked. A conditional
    component is OPTIONAL and never suggested; the user opts in. `pre` is evaluated only until
    the first READY stage, because `pre` can render the manuscript, and a stage after the one
    about to be suggested has no claim on that cost (PENDING).
    """
    st = load_state(root); log = read_log(root)
    comps = list(reg["components"]); info: Dict[str, Tuple[Optional[str], str]] = {}
    for c in comps:
        creators = stage_creators(reg, c)
        entry = (st.get("components") or {}).get(c) or {}
        at = entry.get("at")
        last = {a: last_completion(log, a) for a in creators}
        newest_agent = max((a for a in creators if last[a]), key=lambda a: last[a], default=None)
        newest = last[newest_agent] if newest_agent else None
        if at is not None and (newest is None or at > newest):
            tail = (" (no creator completion logged — adopted or cloned; see "
                    ".claude/skills/pipeline/references/adopt.md)" if newest is None
                    else f" (creator {newest_agent} completed at {newest})")
            info[c] = ("CLOSED", f"{entry.get('score')} by {entry.get('critic')} at {at}" + deduction_note(entry) + tail)
            why = stale_reason(root, declared_manuscript(root), c, entry) if c in STALE_ON_CHANGE else None
            if why: info[c] = ("OPEN", why)
        elif newest is not None:
            scorer = reg["components"][c].get("scored_by")
            d = f"{newest_agent} completed at {newest}; no {c} score after it — dispatch {scorer} and record-score"
            if at is None and st.get("sections") and scorer == (reg["agents"].get("writer") or {}).get("critic"):
                d += f" ({len(st['sections'])} section score(s) exist; a whole-manuscript score is needed)"
            info[c] = ("OPEN", d)
        else:
            info[c] = (None, "")
    # The frontier is the last CLOSED stage — only a score moves it. An OPEN round is
    # unfinished work the user started, so it is suggested ahead of any READY stage and no
    # `pre` is evaluated while one exists; but it does NOT move the frontier: a standalone
    # verifier run in a project with nothing scored would otherwise mark every earlier stage
    # SKIPPED on the strength of a log line (observed on a real project, 2026-09-10).
    closed = [i for i, c in enumerate(comps) if info[c][0] == "CLOSED"]
    frontier = closed[-1] if closed else -1
    opens = [c for c in comps if info[c][0] == "OPEN"]
    rows: List[Tuple[str, str, str]] = []; found: Optional[str] = opens[0] if opens else None; blocked = False
    for i, c in enumerate(comps):
        status, detail = info[c]; cond = bool(reg["components"][c].get("conditional"))
        if status in ("CLOSED", "OPEN"): rows.append((status, c, detail)); continue
        # Conditional first: behind the frontier or ahead of it, it is the user's opt-in, and
        # SKIPPED would present it as a gap to close.
        if cond:
            rows.append(("OPTIONAL", c, "conditional — never suggested; opt in from the driver")); continue
        if i < frontier:
            rows.append(("SKIPPED", c, f"unscored, behind the frontier ({comps[frontier]} is closed) — "
                                       "excluded from overall; run its stage to score it")); continue
        if found is not None:
            rows.append(("PENDING", c, "not evaluated — another stage is suggested first")); continue
        ready: Optional[str] = None; misses: List[str] = []
        for a in stage_creators(reg, c):
            res = eval_preds("pre", a, root, reg)
            if all(ok for ok, _ in res): ready = a; break
            misses.append(f"pre {a}: " + "; ".join(l for ok, l in res if not ok))
        if ready: rows.append(("READY", c, f"pre {ready}: PASS")); found = c
        else: rows.append(("BLOCKED", c, " | ".join(misses) or "no creator declared")); blocked = True
    for status, c, detail in rows: print(f"{status:9s} {c:12s} {detail}")
    if found:
        print(f"next: {found} ({', '.join(stage_creators(reg, found))})"); return 0
    if blocked:
        print("next: none — nothing is ready; see BLOCKED above"); return 1
    print("next: none — every component stage is closed"); return 0

# ── registry check (check_fork criteria) ────────────────────────────────────
AUTH_PAIR = re.compile(r"^\|\s*(lit-position|explorer|strategist|theorist|coder|data-engineer|writer|storyteller)\s*\|\s*[a-z-]+-critic\s*\|", re.M)
AUTH_ARROW = re.compile(r"\b(lit-position|explorer|strategist|theorist|coder|data-engineer|writer|storyteller)\b\s*(\([^)]{0,40}\)\s*)?(→|->|↔)\s*[a-z-]+-critic\b", re.I)
AUTH_WEIGHT = re.compile(r"(QUALITY_WEIGHT|\bweight)\s*[:=|]\s*\d|\b\d+(\.\d+)?%\s*(of\s+)?(weight|\((literature|data|strategy|theory|code|manuscript|replication))", re.I)
AUTH_ALLOW = {"rules/registry.yaml", "rules/permissions.md", "rules/quality.md"}  # <!-- residue:prohibition -->
# The marker above is check_paths.py's convention, reused here (precedent: audit_graph.py's
# AGENT_RE line): these three strings are runtime values compared against
# `str(f.relative_to(root))`, which is repo-root-relative by construction — never `.claude/`-
# prefixed — so D-4's shipped-path-prefix rule does not apply to this set literal.

def registry_check(root: Path) -> int:
    rc = 0; reg = rl.load_registry(root)
    probs = rl.validate_registry(reg)
    roster = rl.agent_roster(root)
    for a, e in reg["agents"].items():
        if e.get("kind") == "agent" and a not in roster:
            probs.append(f"{a}: declared but not found under {'/ or '.join(rl.AGENT_DIRS)}")
    for a, rel in roster.items():
        if a not in reg["agents"]: probs.append(f"{rel} exists but is not declared")
    print("PASS [registry-complete]" if not probs else "FAIL [registry-complete]"); [print(f"    {p}") for p in probs]; rc |= bool(probs)
    hits = []
    for d in ["agents", "skills", "rules", "references", "hooks", "templates", "seeds"]:
        for f in sorted((root / d).rglob("*.md")) if (root / d).is_dir() else []:
            rel = str(f.relative_to(root))
            if rel in AUTH_ALLOW: continue
            for i, ln in enumerate(f.read_text(errors="ignore").splitlines(), 1):
                if "residue:historical" in ln: continue
                if AUTH_PAIR.search(ln) or AUTH_ARROW.search(ln) or AUTH_WEIGHT.search(ln):
                    hits.append(f"{rel}:{i}: {ln.strip()[:100]}")
    print("PASS [registry-authority]" if not hits else "FAIL [registry-authority]"); [print(f"    {h}") for h in hits]; rc |= bool(hits)
    p = subprocess.run([sys.executable, str(root / "scripts" / "render_registry.py"), "--root", str(root), "--check"], capture_output=True, text=True)
    print(p.stdout.strip()); rc |= p.returncode != 0
    wp = rl.weights_report(reg, (root / "rules" / "quality.md").read_text() if (root / "rules" / "quality.md").exists() else "")
    print("PASS [weights-sum]" if not wp else "FAIL [weights-sum]"); [print(f"    {w}") for w in wp]; rc |= bool(wp)
    pa = rl.parse_agree(root); print(f"{pa} [registry-parse-agree]" + (" (PyYAML not importable)" if pa == "SKIP" else "")); rc |= pa == "FAIL"
    return int(rc)

# ── the model sweep: a standing gate (author ruling 2026-12-11) ─────────────
SWEEP_REL = Path("quality_reports") / "model_sweep.json"
SWEEP_DIR_REL = Path("quality_reports") / "audits"

def sweep_status(root: Path) -> Tuple[bool, str]:
    """Passes when a recorded sweep covers the model chunks as they stand now (its recorded sha256 of the
    model-chunk code equals the current one — i.e. it is newer than the last change to any model chunk)
    and the ledger holds no open spec finding. A manuscript with no model chunk has nothing to sweep."""
    import findings_ledger as fl
    ms = declared_manuscript(root); lre = model_label_re(root)
    if not chunk_code(ms.read_text(), label_re=lre): return True, "model-sweep: no model chunks — nothing to sweep"
    try: rec = json.loads((root / SWEEP_REL).read_text())
    except (OSError, ValueError): rec = None
    fix = "run `/review --model-sweep`, then `pipeline.py sweep record --summary <summary file>`"
    if not isinstance(rec, dict): return False, "model-sweep: no model sweep recorded — " + fix
    if rec.get("model_chunks_sha256") != chunk_sha256(ms.read_text(), lre):
        return False, f"model-sweep: a model chunk changed after the sweep of {str(rec.get('at'))[:10]} — " + fix
    if not (root / str(rec.get("summary", ""))).is_file():
        return False, f"model-sweep: the recorded summary {rec.get('summary')} no longer exists — " + fix
    spec = fl.open_spec(root / fl.LEDGER_REL)
    if spec:
        return False, ("model-sweep: open spec defect(s) " + ", ".join(r["id"] for r in spec[:8]) + (f" (+{len(spec) - 8} more)" if len(spec) > 8 else "")
                       + " — fix the model or the author keeps each (`Keep F-NNN` in a dialog, or `approve keep: F-NNN: <words>`, then `ledger keep`)")
    return True, f"model-sweep: swept {str(rec.get('at'))[:10]} ({rec.get('summary')}), no open spec defect"

def verify_claims_status(root: Path, ctx: "Ctx") -> Tuple[bool, str]:
    """plan 2026-12-18 A5: `/verify-claims` runs at `post writer`, not only at `/submit final`. Passes when
    the recorded run passed, its report exists, it was recorded over the manuscript's current bytes, and
    claim-verifier completed after the writer's last completion (the dispatch log) and before the record."""
    fix = "run `/verify-claims` on the manuscript, save the report, then `state record-verify-claims --report P --result pass|fail`"
    try: vc = load_state(root).get("verify_claims")
    except SystemExit: vc = None
    if not isinstance(vc, dict): return False, "verify-claims: never recorded — " + fix
    if vc.get("result") != "pass": return False, f"verify-claims: last result {vc.get('result')!r} ({vc.get('report')}) — resolve each HIGH-WARN claim, then " + fix
    if not (root / str(vc.get("report", ""))).is_file(): return False, f"verify-claims: report {vc.get('report')} no longer exists — " + fix
    if vc.get("ms_sha256") != hashlib.sha256(ctx.ms.read_bytes()).hexdigest():
        return False, f"verify-claims: the manuscript changed after the run recorded {str(vc.get('at'))[:16]} — " + fix
    log = read_log(root); w, v = last_completion(log, "writer"), last_completion(log, "claim-verifier")
    if v is None: return False, "verify-claims: no claim-verifier completion in the dispatch log — " + fix
    if w is not None and v <= w: return False, f"verify-claims: claim-verifier last completed {v[:16]}, before the writer's {w[:16]} — " + fix
    if str(vc.get("at", "")) <= v: return False, "verify-claims: the result was recorded before claim-verifier completed — " + fix
    return True, f"verify-claims: passed on the current manuscript ({vc.get('report')})"

def sweep_cmd(root: Path, a) -> int:
    if a.op == "status":
        ok, why = sweep_status(root); print(("ok: " if ok else "FAIL: ") + why); return 0 if ok else 1
    if not a.summary: print("sweep record: requires --summary quality_reports/audits/model_sweep_<date>_SUMMARY.md"); return 2
    summ = (root / a.summary); m = re.match(r"^model_sweep_(\d{4}-\d{2}-\d{2})_SUMMARY\.md$", summ.name)
    if not summ.is_file() or not m:
        print("sweep record: --summary must be an existing file named model_sweep_<YYYY-MM-DD>_SUMMARY.md"); return 1
    reports = sorted(q.name for q in summ.parent.glob(f"model_sweep_{m.group(1)}_*.md") if not q.name.endswith("_SUMMARY.md"))
    if not reports: print(f"sweep record: no group report model_sweep_{m.group(1)}_<group>.md beside the summary"); return 1
    ms = declared_manuscript(root)
    (root / SWEEP_REL).write_text(json.dumps({"model_chunks_sha256": chunk_sha256(ms.read_text(), model_label_re(root)),
        "summary": summ.relative_to(root).as_posix(), "reports": reports, "at": now()}, indent=2) + "\n")
    print(f"sweep: recorded {summ.name} ({len(reports)} group report(s)); " + sweep_status(root)[1]); return 0

# ── finding ledger, rulings log, questions ──────────────────────────────────
def ledger_cmd(root: Path, a) -> int:
    import findings_ledger as fl
    path = root / fl.LEDGER_REL; op = a.op
    def need(*names):
        miss = [n for n in names if not getattr(a, n)]
        if miss: print(f"ledger {op}: requires " + ", ".join("--" + n for n in miss)); return False
        return True
    def known(fid):
        if not fid or fid not in {r["id"] for r in fl.rows(path)}:
            print(f"ledger {op}: no such finding {fid!r}"); return None
        return next(r for r in fl.rows(path) if r["id"] == fid)
    if op == "add":
        if not need("creator", "report", "location", "finding"): return 2
        if a.kind not in fl.KINDS:
            print("ledger add: requires --kind spec|text — spec: what a model estimates (baseline or reference period, comparison group, "
                  "sample, outcome, estimator, inference, seasonality treatment, windows or dates); text: everything else"); return 2
        agents = sorted(load_reg(root).get("agents") or {})
        if a.creator not in agents:
            print(f"ledger add: unknown creator {a.creator!r} — valid creators (.claude/rules/registry.yaml agents): "
                  + ", ".join(agents)); return 2
        fid = fl.add(path, a.creator, a.report, a.location, a.finding, "proposal: pending" if a.proposal else "open",
                     kind=a.kind, model=a.model or "", base=(git_head(root) or "")[:12])
        print(f"ledger: added {fid}"); return 0
    if op == "show":
        for r in fl.rows(path):
            if a.creator and r["creator"] != a.creator: continue
            if a.open and not fl.BLOCKING.match(r["status"]): continue
            if a.kind and (r.get("kind") or "unclassified") != a.kind: continue
            print(f"{r['id']}  {r.get('kind') or 'UNCLASSIFIED'}  {r['creator']}  {r['status']}  {r['location']}: {r['finding']}"
                  + (f"  [guard: {r['guard']}]" if r["guard"] else ""))
        return 0
    if op == "settle":
        r = subprocess.run(["git", "diff-tree", "--no-commit-id", "--name-only", "-r", "--relative", "HEAD"],
                           cwd=root, capture_output=True, text=True)
        head = git_head(root)
        if r.returncode != 0 or not head: print("ledger settle: no git HEAD — nothing settled"); return 0
        ms = declared_manuscript(root).relative_to(root).as_posix()
        if ms not in r.stdout.split("\n"): print("ledger settle: HEAD did not touch the manuscript — nothing settled"); return 0
        if "manuscript" in stale_components(root): print("ledger settle: manuscript still stale — nothing settled"); return 0
        n = 0
        for row in fl.rows(path):
            if row["status"] == "closed pending": fl.set_status(path, row["id"], "closed " + head[:7]); n += 1
        print(f"ledger settle: {n} row(s) closed at {head[:7]}"); return 0
    if not a.id: print(f"ledger {op}: requires a finding id"); return 2
    if op == "classify":
        if a.value not in fl.KINDS: print("ledger classify: usage `ledger classify ID spec|text`"); return 2
        row = known(a.id)
        if row is None: return 1
        if row.get("kind"):
            print(f"ledger classify: {a.id} is already {row['kind']} — a kind is not changed once set (a spec finding "
                  "is closed by a fix or by the author's `approve keep`, never reclassified)"); return 1
        fl.set_kind(path, a.id, a.value); print(f"ledger: {a.id} -> {a.value}"); return 0
    if op == "keep":
        row = known(a.id)
        if row is None: return 1
        if row.get("kind") != "spec": print(f"ledger keep: {a.id} is {row.get('kind') or 'unclassified'}, not a spec finding"); return 1
        if not fl.BLOCKING.match(row["status"]): print(f"ledger keep: {a.id} has status {row['status']!r} — nothing to keep"); return 1
        ok, msg = tok.check(root, "keep", None, reason=a.id)
        if not ok: print(f"ledger keep: refused — {msg}"); return 1
        words = tok.keep_parts(tok.token_reason(root))[1]
        tok.consume(root, "keep", None, reason=a.id)
        fl.set_status(path, a.id, "kept: " + " ".join(words.split()))
        fl.add_ruling(root / fl.RULINGS_REL, "author", f"{a.id} kept as it stands (spec finding)", "fix the model", words)
        print(f"ledger: {a.id} kept, the author's words recorded verbatim"); return 0
    if op == "close":
        row0 = known(a.id)
        if row0 is None: return 1
        if not row0.get("kind"):
            print(f"ledger close: {a.id} is unclassified — run `ledger classify {a.id} spec|text` first (a legacy row is never treated as text)"); return 1
        if row0["kind"] == "spec": return close_spec(root, path, a, row0)
        if bool(a.sha) == bool(a.pending): print("ledger close: give exactly one of --sha SHA or --pending"); return 2
        row = known(a.id)
        if row is None: return 1
        stt = row["status"]
        if stt == "proposal: pending":
            print(f"ledger close: {a.id} is a pending proposal — decide it first with ledger accept|reject"); return 1
        if not (stt in ("open", "proposal: accepted") or (stt == "closed pending" and a.sha)):
            print(f"ledger close: {a.id} has status {stt!r} — only open, accepted or (with --sha) closed-pending rows can be closed"); return 1
        if a.sha:
            if not re.match(r"^[0-9a-fA-F]{7,40}$", a.sha) or subprocess.run(
                    ["git", "cat-file", "-e", a.sha + "^{commit}"], cwd=root, capture_output=True).returncode != 0:
                print(f"ledger close: {a.sha} is not a commit in this repository"); return 1
            full = subprocess.run(["git", "rev-parse", a.sha + "^{commit}"], cwd=root, capture_output=True, text=True).stdout.strip()
            fl.set_status(path, a.id, "closed " + full[:7], a.guard)
        else:
            if "manuscript" not in stale_components(root):
                print("ledger close --pending: refused — the manuscript score is not stale; close with --sha"); return 1
            fl.set_status(path, a.id, "closed pending", a.guard)
        print(f"ledger: {a.id} -> {fl.rows(path)[[r['id'] for r in fl.rows(path)].index(a.id)]['status']}"); return 0
    if op in ("decline", "accept", "reject"):
        if not a.by: print(f"ledger {op}: requires --by author|session"); return 2
        if op == "decline" and not a.reason: print("ledger decline: requires --reason"); return 2
        if op != "decline" and a.by == "session" and not a.reason: print(f"ledger {op}: --by session requires --reason"); return 2
        row = known(a.id)
        if row is None: return 1
        if op == "decline" and row.get("kind") != "text":
            print(f"ledger decline: {a.id} is {row.get('kind') or 'unclassified'} — a model-specification finding is never declined: fix the model, "
                  "or the author keeps it in their own words (`Keep F-NNN` in a dialog, or `approve keep: F-NNN: <words>`, then `ledger keep`)"); return 1
        if op == "decline" and row["status"] not in ("open", "proposal: accepted"):
            print(f"ledger decline: {a.id} has status {row['status']!r} — only open or accepted rows can be declined"); return 1
        if op != "decline" and row["status"] != "proposal: pending":
            print(f"ledger {op}: {a.id} is not a pending proposal (status {row['status']})"); return 1
        status = {"decline": f"declined: {a.reason}", "accept": "proposal: accepted", "reject": "proposal: rejected"}[op]
        fl.set_status(path, a.id, status)
        alt = {"decline": "fix it", "accept": "reject it", "reject": "accept it"}[op]
        fl.add_ruling(root / fl.RULINGS_REL, a.by, f"{a.id} " + {"decline": "declined", "accept": "accepted", "reject": "rejected"}[op], alt, a.reason or "(none given)")
        print(f"ledger: {a.id} {status}"); return 0
    return 2

def _r_chunk_bodies(text: str) -> Dict[str, List[str]]:
    return {(label or f"#{i}"): lines for i, (label, lines) in enumerate(r_chunks(text))}

def close_spec(root: Path, path: Path, a, row: Dict[str, str]) -> int:
    """A spec finding closes only as fixed — `--sha` of a commit that changes manuscript R-chunk code, or
    `--chunk LABEL` of a chunk whose code changed since the finding was raised — never by a wording
    change, `--pending` or `decline` (core rule 17)."""
    import findings_ledger as fl
    if not fl.BLOCKING.match(row["status"]):
        print(f"ledger close: {a.id} has status {row['status']!r} — nothing to close"); return 1
    if a.pending or bool(a.sha) == bool(a.chunk):
        print(f"ledger close: {a.id} is a spec finding — give exactly one of --sha SHA (the commit that changed the model) or --chunk LABEL "
              "(--pending and a disclosure do not close it); or the author keeps it with `Keep F-NNN` in a dialog, or `approve keep: F-NNN: <words>` then `ledger keep`"); return 2
    ms = declared_manuscript(root); ms_rel = ms.relative_to(root).as_posix()
    if a.sha:
        if not re.match(r"^[0-9a-fA-F]{7,40}$", a.sha) or _git(root, "cat-file", "-e", a.sha + "^{commit}")[0] != 0:
            print(f"ledger close: {a.sha} is not a commit in this repository"); return 1
        full = _git(root, "rev-parse", a.sha + "^{commit}")[1].strip()
        rc_new, new = _git(root, "show", f"{full}:{ms_rel}"); rc_old, old = _git(root, "show", f"{full}^:{ms_rel}")
        # A finding located in an exploration (`explorations/…`) is fixed by a commit that changes that
        # exploration's own code; any other spec finding by a commit that changes manuscript R-chunk code.
        loc = row.get("location", "").strip()
        if loc.startswith("explorations/"):
            top = "/".join(loc.split()[0].rstrip(":,;").split("/")[:2])
            files = _git(root, "diff-tree", "--no-commit-id", "--name-only", "-r", full)[1].split("\n")
            if any(f.startswith(top.rstrip("/")) and f.endswith((".R", ".py", ".jl", ".qmd")) for f in files):
                fl.set_status(path, a.id, "closed " + full[:7], a.guard); print(f"ledger: {a.id} -> closed {full[:7]}"); return 0
            print(f"ledger close: {full[:7]} changes no code under {top} — the finding is located in that exploration"); return 1
        if rc_new != 0 or (rc_old == 0 and _r_chunk_bodies(old) == _r_chunk_bodies(new)):
            print(f"ledger close: {full[:7]} changes no R-chunk code in {ms_rel} — a wording or disclosure change does not close a spec finding; "
                  "change the model, or the author keeps it (`Keep F-NNN` in a dialog, or `approve keep: F-NNN: <words>`)"); return 1
        fl.set_status(path, a.id, "closed " + full[:7], a.guard); print(f"ledger: {a.id} -> closed {full[:7]}"); return 0
    if not re.match(r"^[A-Za-z0-9_-]+$", a.chunk): print("ledger close: --chunk takes one chunk label"); return 2
    now_chunks = _r_chunk_bodies(ms.read_text())
    if a.chunk not in now_chunks: print(f"ledger close: no chunk labelled {a.chunk} in {ms_rel}"); return 1
    # the chunk is compared with the manuscript as it stood when the finding was added (the commit
    # recorded in the row's `base`; a legacy row falls back to the last commit before its date)
    base = row.get("base") or ""
    if not base:
        base = _git(root, "rev-list", "-1", f"--before={row['created']}T00:00:00", "HEAD")[1].strip()
    rc2, old = _git(root, "show", f"{base}:{ms_rel}") if base else (1, "")
    if rc2 == 0 and _r_chunk_bodies(old).get(a.chunk) == now_chunks[a.chunk]:
        print(f"ledger close: chunk {a.chunk} is unchanged since {row['created']}, when the finding was raised — it is not fixed"); return 1
    fl.set_status(path, a.id, f"fixed chunk {a.chunk}", a.guard); print(f"ledger: {a.id} -> fixed chunk {a.chunk}"); return 0

def ruling_cmd(root: Path, a) -> int:
    import findings_ledger as fl
    fl.add_ruling(root / fl.RULINGS_REL, a.by, a.decision, a.alternative, a.reason); print("ruling: logged"); return 0

def question_cmd(root: Path, a) -> int:
    import findings_ledger as fl
    fl.add_question(root / fl.QUESTIONS_REL, a.text, a.blocks); print("question: recorded"); return 0

# ── cold render and the pre-commit check (spec §0.6, §7) ────────────────────
COLD_REL = Path("quality_reports") / "cold_render.json"

def render_cold(root: Path) -> int:
    """Delete the knitr cache, render from nothing, and on success write the receipt commit-check reads."""
    ms = declared_manuscript(root)
    shutil.rmtree(ms.parent / f"{ms.stem}_cache", ignore_errors=True)
    rc, out = run_render(root, ms)
    if rc != 0:
        print("render --cold: quarto failed\n" + "\n".join(out.strip().splitlines()[-15:])); return 1
    (root / COLD_REL).parent.mkdir(parents=True, exist_ok=True)
    (root / COLD_REL).write_text(json.dumps({"manuscript_sha256": sha256_file(ms),
                                             "chunk_sha256": chunk_sha256(ms.read_text(), model_label_re(root)), "at": now()}, indent=2) + "\n")
    print(f"render --cold: ok, wrote {COLD_REL}"); return 0

def _git(root: Path, *args: str) -> Tuple[int, str]:
    p = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True)
    return p.returncode, p.stdout

def reestimation(root: Path) -> Tuple[bool, str]:
    """True when the staged fingerprint differs from HEAD's in estimates, data or design (or HEAD has
    none): this commit is the one that lands the re-estimation. Unreadable JSON is never one."""
    rel = FINGERPRINT_REL.as_posix()
    rc, staged = _git(root, "show", f":{rel}")
    if rc != 0: return False, "no staged fingerprint"
    rc, head = _git(root, "show", f"HEAD:{rel}")
    if rc != 0: return True, "HEAD has no fingerprint"
    try: new, old = json.loads(staged), json.loads(head)
    except ValueError: return False, "fingerprint unreadable"
    moved = [k for k in ("estimates_hash", "data_hash", "design_hash") if new.get(k) != old.get(k)]
    return bool(moved), ("changed: " + ", ".join(moved)) if moved else "fingerprint unchanged"

# The chunks a cold render exists for (spec §7, .claude/rules/quarto-empirical.md "model-chunk change"), and the
# chunks whose change needs the strategy memo amended in the same commit (core rule 18): the
# estimation and robustness chunks named by .claude/skills/analyze/templates/chunk-structure.md.
# A build-* or tbl-* edit is covered by the fingerprint (estimates that move make the scores stale)
# and by the warm render the critic sees; only a model chunk can silently stop running under a
# warm cache.
# Configurable per paper: a CLAUDE.md line `model-chunk-prefixes: estimate-, robustness-, est-, …`
# (comma or space separated) replaces the default. The default is the shipped chunk-structure
# names plus the prefixes papers use for their own model chunks (est-, perm-, boot-, size-, spec-).
DEFAULT_MODEL_PREFIXES = ("estimate-", "robustness-", "est-", "perm-", "boot-", "size-", "spec-")
MODEL_LABEL_RE = re.compile("^(?:" + "|".join(re.escape(p) for p in DEFAULT_MODEL_PREFIXES) + ")")

def model_prefixes(root: Optional[Path]) -> Tuple[str, ...]:
    claude = (root / "CLAUDE.md") if root else None
    if claude is not None and claude.exists():
        hits = re.findall(r"^model-chunk-prefixes:[ \t]*(.+?)[ \t]*$", claude.read_text(errors="ignore"), re.M)
        got = tuple(x for x in re.split(r"[,\s]+", hits[0]) if x) if hits else ()
        if got: return got
    return DEFAULT_MODEL_PREFIXES

def model_label_re(root: Optional[Path]) -> "re.Pattern[str]":
    return re.compile("^(?:" + "|".join(re.escape(p) for p in model_prefixes(root)) + ")")

_CHUNK_LABEL_RES = (re.compile(r"^#\|\s*label:\s*([A-Za-z0-9_-]+)"),
                    re.compile(r'^```\{[a-zA-Z]+[^}\n]*?\blabel\s*=\s*["\']([A-Za-z0-9_-]+)["\']'),
                    re.compile(r"^```\{[a-zA-Z]+[ \t]+([A-Za-z0-9_-]+)\s*[,}]"))

def r_chunks(text: str) -> List[Tuple[Optional[str], List[str]]]:
    """(label, lines) per R chunk: the header line, stripped, then the body verbatim."""
    out: List[Tuple[Optional[str], List[str]]] = []; cur: Optional[List[str]] = None
    for raw in text.split("\n"):
        if cur is None:
            if qmd_chunks.FENCE_OPEN_R.match(raw): cur = ["<chunk>" + raw.strip()]
        elif qmd_chunks.FENCE_CLOSE.match(raw):
            label = next((m.group(1) for ln in cur[1:3] + [cur[0][len("<chunk>"):]]
                          for m in [next((r.match(ln) for r in _CHUNK_LABEL_RES if r.match(ln)), None)] if m), None)
            out.append((label, cur)); cur = None
        else: cur.append(raw)
    return out

def chunk_code(text: str, model_only: bool = True, label_re: Optional["re.Pattern[str]"] = None) -> List[str]:
    """The R chunk bodies of a .qmd, prose removed, so a prose edit that shifts line numbers is not a
    code change. By default only the model chunks (`label_re`, else MODEL_LABEL_RE)."""
    label_re = label_re or MODEL_LABEL_RE
    return [ln for label, lines in r_chunks(text) if not model_only or (label and label_re.match(label))
            for ln in lines]

def chunk_sha256(text: str, label_re: Optional["re.Pattern[str]"] = None) -> str:
    """sha256 of the model-chunk code: the cold-render receipt binds those chunks, so a prose or
    build-chunk edit after it stands."""
    return hashlib.sha256("\n".join(chunk_code(text, label_re=label_re)).encode("utf-8")).hexdigest()

def commit_check(root: Path) -> int:
    claude = root / "CLAUDE.md"
    if not claude.exists(): print("commit-check: no CLAUDE.md — nothing declared"); return 0
    hits = re.findall(r"^manuscript:\s*(\S+\.qmd)\s*$", claude.read_text(errors="ignore"), re.M)
    if not hits: print("commit-check: no manuscript declared"); return 0
    if len(hits) != 1: print("commit-check: FAIL — CLAUDE.md declares more than one manuscript"); return 1
    rc, names = _git(root, "diff", "--cached", "--name-only", "-z")
    if rc != 0: print("commit-check: FAIL — git diff --cached failed"); return 1
    ms = root / hits[0]; ms_rel = ms.relative_to(root).as_posix(); fp_rel = FINGERPRINT_REL.as_posix()
    staged = set(names.split("\0")) - {""}
    oversize = _oversize_staged(root, sorted(staged))
    spec_probs, spec_warns = spec_findings_gate(root, ms, ms_rel, staged)
    prem.label_fn = chunk_labels
    spec_probs = spec_probs + [p + " (premise evidence is blocking: restore the source or re-verify the premise)"
                               for p in prem.evidence_gate(root, ms)]
    if ms_rel not in staged and fp_rel not in staged:
        for w in spec_warns: print(w)
        for p in oversize + spec_probs: print("commit-check: " + p)
        if oversize or spec_probs: print("commit-check: FAIL")
        return 1 if (oversize or spec_probs) else 0
    if not ms.exists(): print(f"commit-check: FAIL — declared manuscript {hits[0]} does not exist"); return 1
    # Every manuscript check reads the STAGED manuscript (`git show :path`), never the working file:
    # a hunk-wise `git add -p` commit is checked on what it commits. The staged bytes go to a
    # sibling temp file so the linked scripts resolve the project root as usual.
    rc, staged_text = _git(root, "show", f":{ms_rel}")
    if rc != 0: staged_text = ms.read_text()
    import tempfile
    fd, tmp = tempfile.mkstemp(prefix=".commit-check-", suffix=".qmd", dir=ms.parent); os.close(fd)
    try:
        Path(tmp).write_text(staged_text)
        return _commit_check_staged(root, ms, ms_rel, fp_rel, staged_text, Path(tmp), oversize, staged, spec_probs, spec_warns)
    finally:
        Path(tmp).unlink(missing_ok=True)

SPEC_MAX_DAYS = 7   # an open model-specification finding blocks commits after this many days (core rule 17)

def strategy_memo_staged(root: Path, staged: Any) -> bool:
    """A strategy memo (quality_reports/strategy/**) or an explicit memo amendment file
    (quality_reports/memo_amendments/**, or any staged `*memo_amendment*` file) is in the index."""
    for p in staged:
        if not (p.startswith("quality_reports/strategy/") or p.startswith("quality_reports/memo_amendments/")
                or "memo_amendment" in Path(p).name): continue
        if _git(root, "cat-file", "-e", f":{p}")[0] == 0: return True   # added or modified, not a deletion
    return False

def model_chunks_changed(root: Path, ms_rel: str, staged_text: str) -> bool:
    """True when the staged manuscript's model-chunk code differs from HEAD's (False with no HEAD copy)."""
    rc, head_text = _git(root, "show", f"HEAD:{ms_rel}")
    if rc != 0: return False
    lre = model_label_re(root)
    return chunk_code(head_text, label_re=lre) != chunk_code(staged_text, label_re=lre)

def spec_findings_gate(root: Path, ms: Path, ms_rel: str, staged: Any) -> Tuple[List[str], List[str]]:
    """(problems, warnings) for the finding ledger: an open spec finding older than SPEC_MAX_DAYS
    fails every commit, except the commit that itself changes model-chunk code (the fix is made
    before `ledger close --sha` can name it); unclassified legacy rows are listed, never blocking."""
    import findings_ledger as fl
    path = root / fl.LEDGER_REL; probs: List[str] = []; warns: List[str] = []
    if not path.exists(): return probs, warns
    overdue = [r for r in fl.open_spec(path) if fl.age_days(r) > SPEC_MAX_DAYS]
    if overdue:
        names = "; ".join(f"{r['id']} ({fl.age_days(r)} days, {r['model'] or r['location']})" for r in overdue)
        fixing = False
        if ms_rel in staged and ms.exists():
            rc, staged_text = _git(root, "show", f":{ms_rel}")
            fixing = rc == 0 and model_chunks_changed(root, ms_rel, staged_text)
        if fixing:
            warns.append(f"WARN open spec finding(s) over {SPEC_MAX_DAYS} days — this commit changes model chunks, so it passes; "
                         f"close each with `ledger close ID --sha <this commit>` or the author's `approve keep`: {names}")
        else:
            probs.append(f"open model-specification finding(s) older than {SPEC_MAX_DAYS} days block commits: {names}. "
                         "Fix the model (a commit that changes the model chunks), or the author keeps it with `Keep F-NNN` in a dialog, or `approve keep: F-NNN: <their words>` "
                         "then `pipeline.py ledger keep F-NNN` (core rule 17)")
    unc = fl.unclassified(path)
    if unc:
        warns.append("WARN classify these findings (`ledger classify ID spec|text`): " + ", ".join(r["id"] for r in unc))
    return probs, warns

GITHUB_FILE_LIMIT = 104_857_600   # GitHub refuses a file of 100 MB or more

def _oversize_staged(root: Path, staged: List[str]) -> List[str]:
    """One problem per staged file at or over GitHub's 100 MB limit. The size is the index blob's
    (`git cat-file -s :path`); a path that is not in the index (a deletion) is skipped."""
    problems: List[str] = []
    for path in staged:
        rc, size_text = _git(root, "cat-file", "-s", f":{path}")
        if rc != 0 or not size_text.strip().isdigit(): continue
        size = int(size_text.strip())
        if size >= GITHUB_FILE_LIMIT:
            problems.append(f"staged file {path} is {size / 1048576:.1f} MB — GitHub refuses files over 100 MB; unstage it and keep it off GitHub")
    return problems

def _commit_check_staged(root: Path, ms: Path, ms_rel: str, fp_rel: str, text: str, tmp: Path,
                         oversize: Optional[List[str]] = None, staged: Any = (),
                         spec_probs: Optional[List[str]] = None, spec_warns: Optional[List[str]] = None) -> int:
    tmp_rel = tmp.relative_to(root).as_posix()
    probs: List[str] = list(oversize or []) + list(spec_probs or []); warns: List[str] = list(spec_warns or [])
    label_re = model_label_re(root)
    st, why = design_state(root, ms, text)
    if st not in DESIGN_OK: probs.append(f"design: {st} — {why}" + (f" — {NOT_RETRO_FIX}" if st == "NOT-RETROFITTED" else ""))
    # A manuscript with no design: block FAILS (author ruling 2026-12-11, superseding the 2026-09-28
    # ruling for the design block): the prose check and the cold-render receipt apply in full.
    if (root / fp_rel).exists() and _git(root, "diff", "--quiet", "--", fp_rel)[0] == 1:
        probs.append(f"unstaged changes to {fp_rel} — stage {fp_rel} (the render wrote it; it is committed with the manuscript)")
    rc, out = run_script(root, "prose_number_check.py", tmp_rel)
    if rc != 0:
        msg = "prose: prose_number_check.py " + ("not linked" if rc is None else f"exit {rc}") + ("" if rc is None else "\n" + out.rstrip().replace(tmp.name, ms.name))
        probs.append(msg)
    rc, out = run_script(root, "quarto_structure_check.py", tmp_rel)
    if rc != 0: probs.append("structure: quarto_structure_check.py " + ("not linked" if rc is None else f"exit {rc}") + ("" if rc is None else "\n" + out.rstrip().replace(tmp.name, ms.name)))
    rc, out = run_script(root, "source_check.py", tmp_rel, "--root", str(root))
    if rc is not None:   # warn only; a check that did not start prints nothing
        for line in out.replace(tmp.name, ms.name).splitlines():
            if line.startswith("source-check:"): warns.append("WARN " + line)
    rc, head_text = _git(root, "show", f"HEAD:{ms_rel}")
    changed = rc != 0 or chunk_code(head_text, label_re=label_re) != chunk_code(text, label_re=label_re)
    if rc == 0 and changed and not strategy_memo_staged(root, staged):
        probs.append("model-chunk code changed since HEAD but no strategy memo is staged — a decision that changes a model "
                     "updates the memo in the same commit: add or change a memo under quality_reports/strategy/ (or a memo "
                     "amendment file, quality_reports/memo_amendments/), then commit both (core rule 18; "
                     f"model chunks here: {', '.join(model_prefixes(root))}*)")
    if changed:
        try: sha = json.loads((root / COLD_REL).read_text()).get("chunk_sha256")   # an old receipt has none: no match
        except (OSError, ValueError, AttributeError): sha = None
        if not sha or sha != chunk_sha256(text, label_re):
            probs.append("model-chunk code (" + ", ".join(p + "*" for p in model_prefixes(root)) + ") changed since HEAD and there is no cold render of it — run `pipeline.py render --cold`")
    try: stale = stale_components(root)
    except (OSError, ValueError, KeyError) as e: stale = {}; probs.append(f"stale: pipeline_state.json unreadable ({e})")
    if "manuscript" in stale:
        re_est, re_why = reestimation(root)
        if re_est: warns.append(f"WARN re-estimation commit — stale: {stale['manuscript']}; every later manuscript commit is refused until the manuscript is re-scored")
        else: probs.append(stale["manuscript"])
    for c, r in stale.items():
        if c != "manuscript": warns.append(f"WARN stale: {c} — {r}")
    for w in warns: print(w)
    for p in probs: print("commit-check: " + p)
    print("commit-check: " + ("FAIL" if probs else "ok")); return 1 if probs else 0

SOURCE_FILTER = Path(__file__).resolve().parent / "source_comments.lua"
_SRC_DESIGN_ANCHOR = re.compile(r"\]\{[^{}]*(?<![\w-])\.src-design(?![\w-])[^{}]*\}")

def expected_comment_count(results: List[Any], qmd_text: str) -> int:
    """Comments the filter writes: one per `.src` tag, plus the design quote's when the
    manuscript has a `[…]{.src-design}` anchor for it."""
    tags = sum(1 for r in results if not r.tag.from_block)
    has_design = any(r.tag.from_block for r in results)
    return tags + (1 if has_design and _SRC_DESIGN_ANCHOR.search(qmd_text) else 0)

def docx_comment_count(path: Path) -> int:
    import zipfile
    with zipfile.ZipFile(path) as zf:
        if "word/comments.xml" not in zf.namelist():
            return 0
        return zf.read("word/comments.xml").decode("utf-8").count("<w:comment ")

def sources_docx(root: Path) -> int:
    """The sourced Word build: `<stem>_sourced.docx` beside the manuscript, with each tagged claim's
    source paragraph as a Word comment. The plain `<stem>.docx` is never touched. Prints the
    source-check warnings, a WARNING if the docx has fewer or more comments than tags, then the
    output path when quarto succeeded; returns quarto's exit code.

    The filter is supplied here (`--lua-filter`, this script's sibling source_comments.lua); the
    project's `_quarto.yml` never names it, so a plain render cannot fail for want of it (tested
    2026-10-26, Quarto 1.9.37: `--lua-filter` with `-M` and `--output` runs the filter with the
    metadata set, and the project post-render still runs).

    Quarto runs from the manuscript's own directory: `--output` takes a bare file name, and from the
    project root a manuscript in a subdirectory would put it in the root instead (tested 2026-10-26,
    Quarto 1.9.37; project filters and post-render still apply from there)."""
    ms = declared_manuscript(root)
    if not SOURCE_FILTER.is_file():
        print(f"sources docx: {SOURCE_FILTER} is missing")
        return 1
    out_path = ms.parent / f"{ms.stem}_sourced.docx"
    cmd = ["quarto", "render", ms.name, "--to", "docx", "-M", "source-comments:true",
           "--output", out_path.name, "--lua-filter", str(SOURCE_FILTER)]
    # Quarto's log is captured so the post-render source check's warnings are not printed twice.
    try:
        done = subprocess.run(cmd, cwd=ms.parent, capture_output=True, text=True)
    except FileNotFoundError:
        print("sources docx: quarto is not on PATH")
        return 1
    if done.returncode != 0:
        tail = (done.stdout + done.stderr).strip().splitlines()[-15:]
        print(f"sources docx: quarto exited {done.returncode}\n" + "\n".join(tail))
    try:
        text = ms.read_text(encoding="utf-8")
        results = source_check.check(root, text)
        for line in source_check.warning_lines(results):
            print(line)
        if done.returncode == 0:
            expected = expected_comment_count(results, text)
            found = docx_comment_count(out_path)
            if found != expected:
                print(f"sources docx: WARNING {out_path.name} has {found} comments; expected {expected} "
                      "(one per .src tag, plus the design quote's on a .src-design span)")
    except Exception as err:  # warn only: the check never changes the exit code
        print(f"source-check: internal error: {err}")
    if done.returncode == 0:
        print(out_path)
    return done.returncode

def sources_approve(root: Path, ids: List[str]) -> int:
    """Record the author's approval of tagged claims: one quality_reports/source_approvals.csv row
    per id, with the claim, registry entry and source file as they stand now. Runs only with a
    fresh `sources` token from the author's line `approve sources: <id>[, <id>…]` whose ids are
    these ids (any order) and whose fingerprints (taken by the design-token hook when the author
    approved) still match: an edit after the author's line is refused, not approved. Refuses,
    writing nothing and leaving the token unspent, on an id the manuscript does not tag, one whose
    claim is FAILED or NOT ON THIS MACHINE, or an approvals file that cannot be read."""
    ids = list(dict.fromkeys(ids))
    ok, why = tok.check(root, "sources", None, reason=",".join(ids))
    if not ok:
        print(f"sources approve: refused — {why}")
        return 1
    text = declared_manuscript(root).read_text(encoding="utf-8")
    results = {r.tag.tag_id: r for r in source_check.check(root, text)}  # the design block's result is last
    unknown = [i for i in ids if i not in results]
    if unknown:
        print("sources approve: refused — the manuscript tags no claim with id " + ", ".join(unknown))
        return 1
    blocked = [f"{i} ({results[i].state}: {results[i].reason})" for i in ids
               if results[i].state in (source_check.FAILED, source_check.NOT_HERE)]
    if blocked:
        print("sources approve: refused — " + "; ".join(blocked))
        return 1
    approved_prints = (tok._read(root) or {}).get("fingerprints")
    if not isinstance(approved_prints, dict):
        print("sources approve: refused — the author token carries no fingerprints of what the author "
              "saw; the author approves again in chat")
        return 1
    try:
        current = source_check.fingerprints(root, text, ids)
    except ValueError as err:
        print(f"sources approve: refused — {err}")
        return 1
    labels = {"claim_sha256": "claim", "entry_sha256": "source entry", "file_sha256": "file"}
    drift = []
    for i in ids:
        seen = approved_prints.get(i) or {}
        changed = [label for key, label in labels.items() if seen.get(key) != current[i][key]]
        if changed:
            drift.append(f"{i} ({' and '.join(changed)})")
    if drift:
        print("sources approve: refused — changed since the author approved: " + "; ".join(drift)
              + ". Show the author the claim and its comment as they stand now and ask again.")
        return 1
    path = root / source_check.APPROVALS_REL
    old_rows, error = source_check._read_rows(path, "tag_id")
    if error:
        print(f"sources approve: refused — {error}; fix or move the approvals file first")
        return 1
    ok, why = tok.consume(root, "sources", None, reason=",".join(ids))
    if not ok:
        print(f"sources approve: refused — {why}")
        return 1
    stamp = now()
    new_rows = []
    for i in ids:
        new_rows.append({"tag_id": i, "ref": results[i].tag.ref, "approved_at": stamp, **current[i]})
    # The whole file is rewritten under the current columns, so a file from before
    # entry_sha256 existed keeps its rows (which read as NEEDS REVIEW: source entry).
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=source_check.APPROVAL_COLS, restval="", extrasaction="ignore")
        writer.writeheader()
        writer.writerows(old_rows + new_rows)
    tmp.replace(path)
    print(f"sources approve: {len(ids)} claim(s) approved — " + ", ".join(ids))
    return 0

# ── main ────────────────────────────────────────────────────────────────────
def main() -> int:
    ap = argparse.ArgumentParser(); ap.add_argument("--root", default=".")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("stale"); sub.add_parser("manuscript"); sub.add_parser("fresh"); sub.add_parser("next"); sub.add_parser("critic-inputs")
    dk = sub.add_parser("dispatch-ok"); dk.add_argument("critic"); dk.add_argument("--author-request", action="store_true")
    sub.add_parser("critic-context").add_argument("critic")
    for k in ("pre", "post"): sub.add_parser(k).add_argument("agent")
    sc = sub.add_parser("score"); sc.add_argument("--gate", choices=sorted(GATES))
    st = sub.add_parser("state"); st.add_argument("op", choices=["init", "validate", "show", "record-score", "record-verify-claims", "record-deposit", "strike", "set-blocked", "clear-blocked"])
    st.add_argument("args", nargs="*"); st.add_argument("--critic"); st.add_argument("--report"); st.add_argument("--scope")
    st.add_argument("--result", choices=["pass", "fail"], help="record-verify-claims: the CoVe outcome")
    st.add_argument("--repository", help="record-deposit: the archive name (openICPSR, Dataverse, Zenodo, ...)")
    st.add_argument("--url", help="record-deposit: the deposit's resulting URL or DOI")
    st.add_argument("--deductions", type=float, help="record-score: the critic's unfloored deduction total")
    sub.add_parser("commit-check")
    sub.add_parser("render").add_argument("--cold", action="store_true", required=True)
    sub.add_parser("conflicts").add_argument("agents", nargs="+")
    sub.add_parser("registry").add_argument("op", choices=["check"])
    sw = sub.add_parser("sweep"); sw.add_argument("op", choices=["record", "status"]); sw.add_argument("--summary")
    sp = sub.add_parser("sources"); sp.add_argument("op", choices=["docx", "approve"])
    sp.add_argument("ids", nargs="*", help="approve: the tag ids the author approved")
    ds = sub.add_parser("design"); ds.add_argument("op", choices=["status", "sign", "unlock", "seed-amendment"])
    for flag in ("--signer", "--reason", "--date", "--field", "--old", "--new"): ds.add_argument(flag)
    lp = sub.add_parser("ledger"); lp.add_argument("op", choices=["add", "close", "decline", "accept", "reject", "settle", "show", "classify", "keep"])
    lp.add_argument("id", nargs="?"); lp.add_argument("value", nargs="?", help="classify: spec|text")
    for flag in ("--creator", "--report", "--location", "--finding", "--sha", "--guard", "--reason", "--kind", "--model", "--chunk"): lp.add_argument(flag)
    lp.add_argument("--by", choices=["author", "session"]); lp.add_argument("--proposal", action="store_true")
    lp.add_argument("--pending", action="store_true"); lp.add_argument("--open", action="store_true")
    rp = sub.add_parser("ruling"); rp.add_argument("op", choices=["add"]); rp.add_argument("--decision", required=True)
    rp.add_argument("--alternative", required=True); rp.add_argument("--reason", required=True)
    rp.add_argument("--by", choices=["author", "session"], default="session")
    qp = sub.add_parser("question"); qp.add_argument("op", choices=["add"]); qp.add_argument("--text", required=True)
    qp.add_argument("--blocks", required=True)
    pp = sub.add_parser("premise"); pp.add_argument("op", choices=["add", "challenge", "verify", "review", "show", "gate"])
    pp.add_argument("id", nargs="?"); pp.add_argument("--kind", choices=list(prem.KINDS)); pp.add_argument("--claim")
    pp.add_argument("--evidence"); pp.add_argument("--verdict", choices=list(prem.VERDICTS))
    pp.add_argument("--search", nargs=3, action="append", metavar=("PLACE", "QUERY", "FOUND")); pp.add_argument("--report")
    nm = sub.add_parser("norms"); nm.add_argument("op", choices=["status", "form", "approve-exemplars", "approve-model"]); nm.add_argument("key", nargs="?")
    lg = sub.add_parser("log"); lg.add_argument("agent"); lg.add_argument("--source", default="skill")
    a = ap.parse_args(); root = Path(a.root).resolve()
    if a.cmd == "registry": return registry_check(root)
    if a.cmd == "sources":
        if a.op == "docx":
            if a.ids: sys.exit("usage: sources docx (takes no ids)")
            return sources_docx(root)
        if not a.ids: sys.exit("usage: sources approve <id> [<id> ...]")
        return sources_approve(root, a.ids)
    reg = load_reg(root)
    if a.cmd == "manuscript": print(declared_manuscript(root).relative_to(root)); return 0
    if a.cmd == "fresh":
        ok, why = is_fresh(root, declared_manuscript(root)); print(("fresh: " if ok else "STALE: ") + why); return 0 if ok else 1
    if a.cmd == "critic-inputs": return critic_inputs(root)
    if a.cmd == "dispatch-ok": return dispatch_ok(root, reg, a.critic, a.author_request)
    if a.cmd == "critic-context": return critic_context(root, reg, a.critic)
    if a.cmd == "stale": return stale_cmd(root)
    if a.cmd == "commit-check": return commit_check(root)
    if a.cmd == "render": return render_cold(root)
    if a.cmd == "design": return design_cmd(root, a)
    if a.cmd == "ledger": return ledger_cmd(root, a)
    if a.cmd == "premise": return premise_cmd(root, a)
    if a.cmd == "norms": return norms_cmd(root, a)
    if a.cmd == "sweep": return sweep_cmd(root, a)
    if a.cmd == "ruling": return ruling_cmd(root, a)
    if a.cmd == "question": return question_cmd(root, a)
    if a.cmd in ("pre", "post"): return run_preds(a.cmd, a.agent, root, reg)
    if a.cmd == "next": return next_report(root, reg)
    if a.cmd == "log": append_log(root, a.agent, a.source); return 0
    if a.cmd == "conflicts":
        ws = {}
        for ag in a.agents:
            if ag not in reg["agents"]: sys.exit(f"unknown agent {ag}")
            ws[ag] = set(reg["agents"][ag]["writes"])
        clashes = [(x, y, ws[x] & ws[y]) for i, x in enumerate(a.agents) for y in a.agents[i + 1:] if ws[x] & ws[y]]
        for x, y, s in clashes: print(f"CONFLICT {x} ∩ {y}: {sorted(s)}")
        print("conflicts: " + ("none" if not clashes else f"{len(clashes)}")); return 1 if clashes else 0
    if a.cmd == "score":
        stt = load_state(root); ov, used = compute_overall(stt, reg)
        for c, w in used.items(): print(f"{c:12s} {stt['components'][c]['score']:6.1f}  weight {w:5.1f}" + deduction_note(stt['components'][c]))
        print(f"overall={ov if ov is not None else 'n/a'}")
        if a.gate:
            need, per = GATES[a.gate]; ok = ov is not None and ov >= need and (per is None or all(e["score"] >= per for e in stt["components"].values()))
            for c, why in stale_components(root).items():
                ok = False; print(f"gate {a.gate}: {why}")
            if a.gate == "submission":
                # Phase 3.1: /submit final could pass at >= 95 with `/verify-claims` never having
                # run — a scored 95 says nothing about hallucinated citations or numbers, which
                # is exactly what CoVe (ai-audit's claim-verifier) checks and nothing else does.
                vc = stt.get("verify_claims")
                if not vc:
                    ok = False; print("gate submission: verify_claims: never recorded — run /verify-claims "
                                       "and `state record-verify-claims --report P --result pass|fail`")
                elif vc["result"] != "pass":
                    ok = False; print(f"gate submission: verify_claims: last recorded result was "
                                       f"{vc['result']!r} (report {vc['report']}) — resolve before submitting")
                elif not (root / vc["report"]).is_file():
                    ok = False; print(f"gate submission: verify_claims: its recorded report "
                                       f"{vc['report']} no longer exists on disk")
                # Author ruling 2026-12-11: no submission over a model nobody swept, or an open spec defect.
                sw_ok, sw_why = sweep_status(root)
                if not sw_ok: ok = False; print(f"gate submission: {sw_why}")
            print(f"gate {a.gate}: " + ("PASS" if ok else "FAIL")); return 0 if ok else 1
        return 0
    if a.cmd == "state":
        if a.op == "init":
            ms = declared_manuscript(root)
            if state_path(root).exists(): print("pipeline_state.json already exists — left untouched"); return 0
            save_state(root, empty_state(root, ms)); print(f"wrote {STATE_REL}"); return 0
        stt = load_state(root)
        if a.op == "validate":
            probs = validate_state(stt, reg); [print(f"    {p}") for p in probs]
            print("state: " + ("valid" if not probs else "INVALID")); return 1 if probs else 0
        if a.op == "show": print(json.dumps(stt, indent=2)); return 0
        if a.op == "record-score":
            if len(a.args) != 2 or not a.critic or not a.report: sys.exit("usage: state record-score <component> <score> --critic X --report P [--deductions N] [--scope section:NAME]")
            comp, score = a.args[0], float(a.args[1])
            if comp not in reg["components"] or not 0 <= score <= 100: print("record-score: bad component or score"); return 1
            # The registry already knows which critic owns each component, so honour it.
            # Without this, `record-score code 100 --critic coder` is accepted and `post coder`
            # then passes on a creator that scored itself — the exact thing
            # .claude/rules/agents.md names as an invariant: creators never self-score.
            owner = reg["components"][comp].get("scored_by")
            if owner and a.critic != owner:
                print(f"record-score: {comp} is scored by {owner}, not {a.critic} "
                      f"(see .claude/rules/registry.yaml)"); return 1
            # A critic without Write can only get its report onto disk via the dispatching
            # skill (.claude/rules/agents.md §2). Accepting a --report path that does not exist lets a
            # stage close on a review that exists nowhere but a discarded subagent transcript —
            # the state file's own audit trail would be a lie (Phase 2.3).
            if not (root / a.report).is_file():
                print(f"record-score: --report {a.report} does not exist — save the critic's "
                      f"report before recording its score, not after"); return 1
            if a.deductions is not None:
                # The total must be the score's own arithmetic: a critic starts at 100 and floors at
                # 0. Anything else is a transcription slip between report and command line, and
                # recording it would put two disagreeing numbers in the replication record.
                if a.deductions < 0:
                    print("record-score: --deductions must be ≥ 0 (the total points deducted)"); return 1
                if abs(score - max(0.0, 100.0 - a.deductions)) > 0.05:
                    print(f"record-score: score {score:g} does not match --deductions {a.deductions:g} "
                          f"(expected {max(0.0, 100.0 - a.deductions):g} = max(0, 100 − deductions))"); return 1
            ms = declared_manuscript(root)
            # Plan 2026-12-18 item E: the critic read the whole paper, in order, of these exact bytes,
            # since this component's previous score, and its report opens with a reading record.
            prev = (stt["sections"].get(a.scope.split(":", 1)[1]) if a.scope and a.scope.startswith("section:")
                    else stt["components"].get(comp)) or {}
            read_probs, read_summary = rr.score_problems(root, comp, a.scope, root / a.report, ms, rendered_output(ms),
                                                         is_fresh(root, ms)[0], prev.get("at", ""), section_key)
            if read_probs:
                print("record-score: refused — the critic has not read the paper\n" + "\n".join("  " + p for p in read_probs)); return 1
            entry = {"score": score, "critic": a.critic, "report": a.report, "at": now(),
                     "fingerprint": current_fingerprint(root, ms), "head": git_head(root)}
            if a.deductions is not None: entry["deductions"] = a.deductions
            if a.scope and a.scope.startswith("section:"):
                stt["sections"][a.scope.split(":", 1)[1]] = entry
            else:
                entry["rounds"] = stt["components"].get(comp, {}).get("rounds", 0) + 1; stt["components"][comp] = entry
            # Bind this verdict to the exact bytes it scored — both the manuscript and the
            # report file, at this instant, so the receipt is tied to what was actually
            # reviewed and not to whatever those files happen to contain later.
            receipt = {"at": entry["at"], "agent": a.critic, "component": comp, "score": score,
                       "report": a.report, "manuscript": str(ms.relative_to(root)),
                       "manuscript_sha256": sha256_file(ms), "report_sha256": sha256_file(root / a.report),
                       "fingerprint": entry["fingerprint"], "head": entry["head"]}
            if a.scope: receipt["scope"] = a.scope
            if read_summary: receipt["read"] = read_summary
            # save_state first, append_receipt second: a receipt should never exist for a
            # score that was never actually recorded, e.g. if save_state were to fail.
            stt["overall"], _ = compute_overall(stt, reg); save_state(root, stt)
            append_receipt(root, receipt)
            print(f"recorded {comp}={score}"); return 0
        if a.op == "record-verify-claims":
            # `/submit final` (Phase 3.1) refuses without this: `ai-audit`'s own docs admit
            # "no hook, setting or commit gate reads the report" from /verify-claims — this is
            # that gate. Same report-must-exist contract as record-score (Phase 2.3): a CoVe
            # result is only as good as the report backing it.
            if not a.report or not a.result: sys.exit("usage: state record-verify-claims --report P --result pass|fail")
            if not (root / a.report).is_file():
                print(f"record-verify-claims: --report {a.report} does not exist — save the "
                      f"/verify-claims report before recording its result, not after"); return 1
            # A5: bind the result to the manuscript bytes it checked, so `post writer` can tell a stale run.
            try: ms_sha = hashlib.sha256(declared_manuscript(root).read_bytes()).hexdigest()
            except SystemExit: ms_sha = None
            stt["verify_claims"] = {"result": a.result, "report": a.report, "at": now(), **({"ms_sha256": ms_sha} if ms_sha else {})}
            save_state(root, stt); print(f"recorded verify_claims={a.result}"); return 0
        if a.op == "record-deposit":
            # Phase 3.5: `/submit` claimed to replace `data-deposit` with no step that actually
            # deposits anything. This records that a human completed the (irreversible, external,
            # credentialed) upload — the pipeline prepares the package and the manifest; it never
            # performs the upload itself.
            if not a.repository or not a.url or not a.report:
                sys.exit("usage: state record-deposit --repository NAME --url URL --report P")
            if not (root / a.report).is_file():
                print(f"record-deposit: --report {a.report} does not exist — write the deposit "
                      f"manifest before recording the deposit, not after"); return 1
            stt["deposit"] = {"repository": a.repository, "url": a.url, "report": a.report, "at": now()}
            save_state(root, stt); print(f"recorded deposit at {a.repository}: {a.url}"); return 0
        if a.op == "strike":
            cr = a.args[0]
            if cr not in reg["agents"]:
                print(f"state strike: {cr!r} is not a registry agent"); return 1
            lim = int(reg["limits"]["rounds_per_pair"]); n = stt["strikes"].get(cr, 0)
            if n >= lim:
                print(f"{cr}: already at strike {n} of {lim} — ESCALATE to "
                      f"{reg['agents'][cr]['escalation_target']} (not recorded)"); return 1
            # .claude/rules/agents.md §3: "5 rounds overall; never loop indefinitely". The per-pair cap
            # alone lets a run burn 3 rounds on every creator in turn; the overall cap is the
            # sum of strikes across all creators and is refused, not recorded, once reached.
            lim_all = int(reg["limits"]["rounds_overall"]); total = sum(stt["strikes"].values())
            if total >= lim_all:
                print(f"{cr}: strikes total {total} of {lim_all} overall — the run is out of rounds; "
                      f"stop and report (not recorded)"); return 1
            n += 1; total += 1; stt["strikes"][cr] = n; save_state(root, stt)
            print(f"{cr}: strike {n} of {lim} ({total} of {lim_all} overall)"
                  + (f" — ESCALATE to {reg['agents'][cr]['escalation_target']}" if n >= lim else "")); return 0
        if a.op == "set-blocked": stt["blocked_by"] = " ".join(a.args); save_state(root, stt); return 0
        if a.op == "clear-blocked": stt["blocked_by"] = None; save_state(root, stt); return 0
    return 2

if __name__ == "__main__":
    sys.exit(main())
