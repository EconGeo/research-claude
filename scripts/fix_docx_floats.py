#!/usr/bin/env python3
"""Repair two schema defects in Quarto's docx float output so Word opens it cleanly.

Run by Quarto as a `post-render` step: the project's `_quarto.yml` (seeded by apply.sh from
seeds/_quarto.yml) names `.claude/scripts/fix_docx_floats.py`. It rewrites each rendered
.docx in place. Without it Word reports "unreadable content" and offers to recover.

Quarto (1.9) wraps every cross-referenced float in a one-cell layout table. Two
defects in that wrapper break the WordprocessingML schema:

1. When the float holds a flextable, the wrapper cell ends with the inner <w:tbl>.
   A <w:tc> must end with a <w:p>, so an empty paragraph is appended.
2. The caption paragraph carries two <w:pPr> blocks: pandoc's own (the cell's
   centre alignment) followed by Quarto's raw caption pPr (ImageCaption style,
   left, spacing). Only the last is kept, as Word would render it, with
   <w:pStyle> moved to first position as the schema requires.

A third change is about layout, not the schema:

3. A one-row wrapper cannot break across pages in LibreOffice, so a float whose table is longer
   than the space left on the page moves whole to the next page and leaves the page before it
   nearly empty. For a float whose table has at least UNWRAP_MIN_ROWS rows, the wrapper is removed:
   the cell's contents (bookmarks, caption, table, closing paragraph) move to the body in
   order, and each caption paragraph before the table gets keepNext so the caption stays with
   the table's first rows. Shorter floats keep the wrapper and move whole, as before. Tested
   2026-12-20 with LibreOffice 26.8 on a paper with two long appendix tables: the two near-empty
   pages before them close and the document is one page shorter; unwrapping every float also
   splits the short regression tables across pages.

As a post-render step it also runs source_check.py, when linked beside it, and prints its
warnings (see source_check_warnings; it never changes this script's exit code).

Verified 2026-10-04 in Word: a docx with both repairs opens in Word without the prompt;
either repair alone does not. Idempotent: a repaired file passes through unchanged.
"""
import os
import subprocess
import sys
import zipfile
from pathlib import Path

from lxml import etree

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
DOC = "word/document.xml"


def repair(root):
    """Apply both repairs to the document tree; return (cells fixed, paragraphs fixed)."""
    n_cells = 0
    for tc in root.iter(W + "tc"):
        blocks = [k for k in tc if k.tag in (W + "p", W + "tbl")]
        if blocks and blocks[-1].tag == W + "tbl":
            tc.append(etree.Element(W + "p"))
            n_cells += 1
    n_paras = 0
    for p in root.iter(W + "p"):
        pprs = p.findall(W + "pPr")
        if len(pprs) > 1:
            for extra in pprs[:-1]:
                p.remove(extra)
            kept = pprs[-1]
            style = kept.find(W + "pStyle")
            if style is not None and kept[0] is not style:
                kept.remove(style)
                kept.insert(0, style)
            n_paras += 1
    return n_cells, n_paras


UNWRAP_MIN_ROWS = 25   # about half a page of a 7-8 pt table: shorter floats stay together


def unwrap_long_floats(root):
    """Repair 3: replace the one-cell wrapper of each long table float by the cell's contents.
    Runs after repair(), so the cell's closing paragraph exists and separates the table from
    whatever follows (two adjacent tables would merge). Returns the number of floats unwrapped."""
    n = 0
    body = root.find(W + "body")
    if body is None:
        return 0
    for t in list(body.iterchildren(W + "tbl")):
        rows = t.findall(W + "tr")
        cells = rows[0].findall(W + "tc") if len(rows) == 1 else []
        inner = cells[0].findall(W + "tbl") if len(cells) == 1 else []
        if len(inner) != 1 or len(inner[0].findall(W + "tr")) < UNWRAP_MIN_ROWS:
            continue
        kids = [k for k in cells[0] if k.tag != W + "tcPr"]
        table_at = kids.index(inner[0])
        for k in kids[:table_at]:
            if k.tag != W + "p":
                continue
            ppr = k.find(W + "pPr")
            if ppr is None:
                ppr = etree.Element(W + "pPr")
                k.insert(0, ppr)
            if ppr.find(W + "keepNext") is None:
                # Schema order: pStyle first, then keepNext.
                ppr.insert(1 if ppr.find(W + "pStyle") is not None else 0, etree.Element(W + "keepNext"))
        at = body.index(t)
        body.remove(t)
        for j, k in enumerate(kids):
            body.insert(at + j, k)
        n += 1
    return n


def fix_docx(path):
    path = Path(path)
    with zipfile.ZipFile(path) as zin:
        root = etree.fromstring(zin.read(DOC))
        n_cells, n_paras = repair(root)
        n_unwrap = unwrap_long_floats(root)
        if not (n_cells or n_paras or n_unwrap):
            print(f"fix_docx_floats: {path.name} already clean")
            return
        tmp = path.with_name(path.name + ".tmp")
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
            for info in zin.infolist():
                data = zin.read(info.filename)
                if info.filename == DOC:
                    data = etree.tostring(root, xml_declaration=True,
                                          encoding="UTF-8", standalone=True)
                zout.writestr(info, data)
    tmp.replace(path)
    print(f"fix_docx_floats: {path.name}: {n_cells} table cells, {n_paras} captions repaired, "
          f"{n_unwrap} long floats unwrapped")


def source_check_warnings():
    """As a post-render step, also run source_check.py when it is linked beside this script and
    print its warning lines. Fail-open: whatever it does, this script's exit code is its own.
    It sits here, not in `_quarto.yml`, so a paper whose links lack it still renders (a missing
    post-render script fails the render)."""
    try:
        script = Path(__file__).parent / "source_check.py"
        if not script.is_file():
            return
        done = subprocess.run([sys.executable, str(script)], capture_output=True, text=True)
        for line in done.stdout.splitlines():
            if line.startswith("source-check:"):
                print(line)
    except Exception:
        pass


def main(argv):
    # Explicit paths win; otherwise the files Quarto just rendered.
    targets = argv or os.environ.get("QUARTO_PROJECT_OUTPUT_FILES", "").split("\n")
    for t in targets:
        if t.strip().endswith(".docx"):
            fix_docx(t.strip())
    if not argv:
        source_check_warnings()


if __name__ == "__main__":
    main(sys.argv[1:])
