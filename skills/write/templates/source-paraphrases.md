# Sourcing paraphrases of cited work (plan 2026-12-18, A5)

A claim about what a source says is written only after reading that source in this session. A sentence
copied from a plan, memo, handoff, verifier summary or earlier prose is not a reading. This is what went
wrong in the forensics record (citation paraphrases taken from verifier summaries, theory with no source).

**What is checked.** In every section whose heading names the literature, related or prior work,
hypotheses, theory, a conceptual framework or a framework — and every section under one — each sentence
that cites a work (`@key`, `[@key]`) must carry its source in one of two forms. `@tbl-`, `@fig-`, `@sec-`
and `@eq-` are cross-references, not citations. A project can replace the section list with
`paraphrase-sections: <name>, <name>` in its `CLAUDE.md`.

1. **A `.src` span** — the passage is a local file listed in `quality_reports/sources.csv` (id, file,
   sentence, page or label):

   ```markdown
   [Jones finds that listing prices fell after the rule [@jones2020]]{.src ref="jones-p4" id="lit-1"}.
   ```

   `source_check` matches the registry's sentence word for word in the file, and the sourced Word build
   shows the paragraph as a comment.

2. **A ZotPilot passage id** — the passage you read through `mcp__zotpilot__search_papers` or
   `mcp__zotpilot__get_passage_context`, as an HTML comment in the same sentence (it does not render):

   ```markdown
   Lee shows that commissions are sticky [@lee2021] <!-- zp:ABCD1234:12 -->.
   ```

   `<doc_id>:<chunk>` are the values the tool returned for the passage.

One tag may cover several sentences; a sentence that cites two works needs a source for each claim it
makes. Never tag a sentence with a passage that does not say what the sentence says — rewrite the
sentence to what the passage says.

**Check before handing back:**

```bash
python3 .claude/scripts/citation_source_check.py <manuscript>.qmd
```

**Then `/verify-claims`.** Before `post writer`, the session runs `/verify-claims` on the manuscript (the
claim-verifier reads the cited works in a fresh context), saves its report, and records it:

```bash
python3 .claude/scripts/pipeline.py state record-verify-claims --report quality_reports/verify_claims_<date>.md --result pass|fail
```

`post writer` refuses unless the recorded run passed, claim-verifier completed after the writer's last
completion, and the manuscript has not changed since the run was recorded. A fix after the run means a
fresh run.
