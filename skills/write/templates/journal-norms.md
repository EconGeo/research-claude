# `/write norms` — the target journal's norms, measured from eight exemplars

Plan 2026-12-18 item B2 (author decisions D3, D3b, D4). Run once per target journal, before the first
draft; `pre writer` refuses without the result (`pipeline.py norms status` says why). Re-run when the
target journal changes or the norms file is over 12 months old.

## 1. The target journal

The project `CLAUDE.md` carries one line `target-journal: <name>`. If it is missing, ask the author and
add it. The norms file is `quality_reports/references/<slug>_section_norms.md`, where `<slug>` is the
name lowercased with every run of other characters replaced by `_` (`pipeline.py norms status` prints the
exact path).

## 2. Choose eight exemplars — the author approves the list

- Same journal, same topic first: papers from that journal in the paper's own citation list
  (`references.bib`), then in the Zotero library (ZotPilot `advanced_search` by publication, then
  `search_topic` on the paper's topic), then recent research articles from the journal. Research
  articles only: no editorials, comments or reviews.
- Write the file's header and Exemplars table (section 5 below), one row per paper; `key` is one word
  (the bib key or the Zotero key), `why chosen` says same topic / in our citations / recent, `depth` is
  left as `unread`.
- Propose one to three **model papers** from the list (same topic, same journal, likely in the paper's
  own citation list), each with a one-line reason.
- Ask the author in one question dialog per approval, with no answers filled in (core rule 13):
  1. the list, as a table in the question; options `Approve exemplars` and `Change the list`;
  2. the model paper; one option per candidate, labelled `Model paper: <key>`.
- After each approval: `pipeline.py norms approve-exemplars`, then `pipeline.py norms approve-model <key>`.
  Changing the list after approval voids it: the author approves again.

## 3. Read each one to the end, and record what you read

Read every page of every exemplar, in order (PDF: 20 pages per Read call). Set `depth` to `full` only for
a paper read to its last page; otherwise `partial: <what was not read>`. A partial paper fails the gate —
read the rest. Never write "nothing was skipped" above a list of what was skipped.

## 4. Measure

One column per exemplar key in the Measures table; a cell is a number or `n/a` (with the reason in a
note below the table). Each measure needs a number for at least six papers. Do not type ranges or
medians: `journal_form_check.py` computes them from the cells.

| measure | how to count |
|---|---|
| total_pages | pages of the published PDF, cover page excluded; `n/a` for an author manuscript (double-spaced, tables at the end) |
| appendix_pages | pages from the first appendix heading to the end; 0 if there is none; `n/a` for an online-only supplement |
| abstract_words | words in the abstract |
| intro_words | words in the introduction, tables and footnotes excluded |
| intro_numbers | numbers stated in the introduction (results, sample sizes, magnitudes), years excluded |
| body_exhibits | tables and figures before the appendix |
| appendix_exhibits | tables and figures in the appendix |

Also record, per paper, in section 6's prose: paragraphs in the introduction and the order of its moves
(hook, gap, question, design, results, contribution, roadmap; where results first appear relative to any
hypotheses), the section headings in order, data-section words, displayed equations, voice, and whether
paraphrases carry page numbers.

**Section order.** Classify each paper's top-level sections into the types `introduction, literature,
theory, context, data, method, results, robustness, discussion, conclusion`, and write the journal's usual
order on one `order:` line (the order most exemplars follow; a type most of them lack is left out).

## 5. The file

```
# <Journal>: section norms from eight exemplars

journal: <exactly as on the target-journal line>
measured: <YYYY-MM-DD>
model paper: <key> (approved <date>)

## Exemplars
| key | citation | why chosen | depth |
|---|---|---|---|
| <key> | <Author (year), title> | same topic; in our citations | full |

## Measures
| measure | <key> | <key> | … |
|---|---|---|---|
| total_pages | … |
| appendix_pages | … |
| abstract_words | … |
| intro_words | … |
| intro_numbers | … |
| body_exhibits | … |
| appendix_exhibits | … |

## Section order
order: introduction, literature, data, method, results, robustness, conclusion

## Per paper
<one short entry per exemplar: its moves section by section, as measured in section 4>

## Guidance by section
<Abstract, Introduction, Literature, Hypotheses, Data, Method, Results, Robustness, Conclusion, Appendix:
what the exemplars do, with the paper numbers that show it, and how the model paper does it>
```

## 6. Check

`pipeline.py norms status` must print PASS. Then `pipeline.py norms form` measures the current draft
against the norms (PASS / WARN / FAIL per measure); a FAIL is beyond 1.5× the exemplars' range and fails
`post writer` (D4). The writer drafts to the model paper and the norms; writer-critic receives the same
log through `critic-inputs`.
