#!/usr/bin/env bash
# check_install.sh — the project-side gate, counterpart to check_fork.sh.
#
#   check_fork.sh     guards the TEMPLATE: nothing project-specific ships.
#   check_install.sh  guards an INSTALL:   the link tree in one paper repo is
#                     complete, current, resolving, and not committed.
#
# Run it from a paper repo, or point it anywhere:
#   ./check_install.sh                       # $PWD
#   ./check_install.sh --project-dir ~/path/to/<project>
#   ./check_install.sh --all                 # every project under $RESEARCH_DIR
#
# Exit 0 = this project's pipeline is correctly installed.
#
# Why this exists. Per-item symlinks (D9) propagate EDITS instantly but not
# MEMBERSHIP: a file added upstream gets no link here until apply.sh runs again.
# Nothing surfaced that, and one project silently sat without rules/session-handoff.md
# for a day. Separately, five of six repos had their symlinks committed — gitignore
# does not untrack what is already in the index — which hands a coauthor a clone
# full of dangling machine-specific links. Both are invisible in normal use and
# both are mechanical to detect, which is exactly what belongs in a script.
set -uo pipefail

PROJECT_DIR="$PWD"; ALL=false
while [[ $# -gt 0 ]]; do
  case "$1" in
    --project-dir) PROJECT_DIR="$2"; shift 2 ;;
    --all)         ALL=true; shift ;;
    -h|--help)     sed -n '2,17p' "$0"; exit 0 ;;
    *)             echo "unknown argument: $1" >&2; exit 2 ;;
  esac
done

# Linked dirs the pipeline owns. settings.json and state/ are project-owned.
# references/ joined this list (D-26): it used to be copy_seed scaffolding, and
# copies rot -- see the apply.sh comment. References have TWO legitimate sources,
# so link-target below accepts either: research-claude (coding standards,
# discipline cards) and the author's shared voice-profile dir, linked by
# --link-references (personal-style-guide, domain-profile, journal-profiles).
LINKED=(skills agents rules hooks scripts templates references)

fail=0

# Every symlink under a dir the pipeline owns, one per line. Deliberately not
# all of .claude: references/ is linked by a separate mechanism at a separate
# source, and state/ and logs/ are project-owned.
pipeline_links() {
  local P="$1" d
  for d in "${LINKED[@]}"; do
    [[ -d "$P/.claude/$d" ]] || continue
    find "$P/.claude/$d" -maxdepth 1 -type l 2>/dev/null
  done
}

ok()   { echo "PASS [$1]${2:+ $2}"; }
bad()  { echo "FAIL [$1] $2"; fail=1; }
warn() { echo "WARN [$1] $2"; }

check_project() {
  local P; P="$(cd "$1" 2>/dev/null && pwd -P)" || { echo "no such directory: $1" >&2; return 2; }
  echo "══ $P"

  [[ -d "$P/.claude" ]] || { bad structure ".claude/ does not exist — not a converted project"; return; }

  # ── Resolve the canonical checkout from the links themselves ───────────────
  # The links are the ground truth, not the lock and not an env var: whatever
  # they point at IS what this project loads.
  #
  # Only the dirs the pipeline owns. .claude/references/ is also symlinked, but
  # by --link-references into a shared reference dir that is not a checkout —
  # resolving from one of those lands on .claude itself.
  local RC="" l cand
  while IFS= read -r l; do
    cand="$(cd "$(dirname "$l")" && cd "$(dirname "$(readlink "$l")")/.." 2>/dev/null && pwd -P)" || continue
    [[ -d "$cand/agents" && -d "$cand/skills" ]] || continue
    RC="$cand"; break
  done < <(pipeline_links "$P")
  if [[ -z "$RC" || ! -d "$RC/agents" ]]; then
    bad checkout "cannot resolve the research-claude checkout from any link"; return
  fi
  ok checkout "$RC"

  # ── 0. The shared checkout is on main or a detached lock SHA ─────────────
  # Any `git checkout <branch>` in the shared tree re-points all six papers at once.
  # Set RESEARCH_CLAUDE_ALLOW_BRANCH=1 only while a named canary is deliberately linked
  # to a worktree; that downgrades the FAIL to a named WARN.
  local br_rc; br_rc="$(git -C "$RC" symbolic-ref -q --short HEAD 2>/dev/null || echo DETACHED)"
  if [[ "$br_rc" == "main" ]]; then ok branch "checkout on main"
  elif [[ "$br_rc" == "DETACHED" && "$(git -C "$RC" rev-parse HEAD)" == "$(sed -n 's/^commit=//p' "$P/.claude/pipeline.lock" 2>/dev/null)" ]]; then ok branch "detached at the lock SHA"
  elif [[ "${RESEARCH_CLAUDE_ALLOW_BRANCH:-0}" == "1" ]]; then warn branch "checkout on '$br_rc' — allowed by RESEARCH_CLAUDE_ALLOW_BRANCH=1"
  else bad branch "checkout is on '$br_rc', not main and not the lock SHA"; fi

  # ── 1. No dangling links ──────────────────────────────────────────────────
  local dangling
  dangling="$(find "$P/.claude" -maxdepth 2 -type l ! -exec test -e {} \; -print 2>/dev/null)"
  if [[ -n "$dangling" ]]; then
    bad dangling "links resolve to nothing:"; printf '%s\n' "$dangling" | sed "s|$P/|    |"
  else ok dangling "every link resolves"; fi

  # ── 2. No committed symlinks ──────────────────────────────────────────────
  # Mode 120000 in the index under a linked dir. gitignore cannot untrack these;
  # only `git rm --cached` can. Their targets are machine-specific, so a clone
  # dangles before bootstrap and stays dirty after.
  if git -C "$P" rev-parse --git-dir >/dev/null 2>&1; then
    local br tracked paths=()
    br="$(git -C "$P" rev-parse --abbrev-ref HEAD)"
    local d; for d in "${LINKED[@]}"; do paths+=(".claude/$d"); done
    tracked="$(git -C "$P" ls-tree -r "$br" --format='%(objectmode) %(path)' -- "${paths[@]}" 2>/dev/null \
               | awk '$1=="120000"{print $2}')"
    if [[ -n "$tracked" ]]; then
      bad tracked-links "$(printf '%s\n' "$tracked" | wc -l | tr -d ' ') symlinks are committed — run:"
      echo "    git -C $P rm -r --cached <them>   # see docs; files stay on disk"
      printf '%s\n' "$tracked" | head -5 | sed 's/^/    /'
      [[ $(printf '%s\n' "$tracked" | wc -l) -gt 5 ]] && echo "    …"
    else ok tracked-links "no symlink is committed"; fi

    # ── 2b. No committed link leaves the repo ───────────────────────────────
    # `dangling` resolves links on THIS machine, so a committed link into a shared
    # directory outside the repo (e.g. .claude/references/ -> ../../../.claude/references/)
    # passes here and is dead in every coauthor's clone. Read the committed target
    # itself, so the answer does not depend on what exists on the machine running this.
    # Links under the pipeline-owned dirs are already reported by tracked-links.
    local escapes
    escapes="$(git -C "$P" ls-tree -r "$br" --format='%(objectmode) %(objectname) %(path)' 2>/dev/null \
      | awk '$1=="120000"' | while read -r _ oid path; do
          case "$path" in .claude/skills/*|.claude/agents/*|.claude/rules/*|.claude/hooks/*|.claude/scripts/*|.claude/templates/*|.claude/references/*) continue ;; esac
          tgt="$(git -C "$P" cat-file blob "$oid")"
          python3 -c 'import os,sys; t=sys.argv[2]; r=os.path.normpath(os.path.join(os.path.dirname(sys.argv[1]), t)); sys.exit(0 if os.path.isabs(t) or r == ".." or r.startswith("../") else 1)' \
            "$path" "$tgt" && echo "$path -> $tgt"
        done)"
    if [[ -n "$escapes" ]]; then
      bad clone-links "$(printf '%s\n' "$escapes" | wc -l | tr -d ' ') committed link(s) point outside the repo — dead in every clone; commit real copies:"
      printf '%s\n' "$escapes" | sed 's/^/    /'
    else ok clone-links "no committed link leaves the repo"; fi
  else
    warn git "not a git repository — skipping index checks"
  fi

  # ── 3. Membership is current ──────────────────────────────────────────────
  # Every item apply.sh would link must be present here, as a link or as a
  # deliberate real override. Anything missing means this project has not been
  # re-linked since that item was added upstream.
  local missing=()
  want() {  # want <src-dir> <dest-subdir> [dirs-only]
    local src="$1" dest="$P/.claude/$2" dirs_only="${3:-false}" item name
    [[ -d "$src" ]] || return 0
    for item in "$src"/*; do
      [[ -e "$item" ]] || continue
      [[ "$dirs_only" == true && ! -d "$item" ]] && continue
      name="$(basename "$item")"
      # Generated bytecode is not an upstream ITEM. Running a hook straight out of the
      # checkout writes hooks/__pycache__, which apply.sh never links and .gitignore already
      # excludes — so membership reported "1 upstream item never linked" in all six repos
      # for a directory that must never be linked. scripts/ was immune only because its
      # membership reads the SHIPPED manifest rather than globbing the directory. Same
      # exclusion the residue find at the bottom of this file already makes.
      [[ "$name" == "__pycache__" ]] && continue
      [[ -e "$dest/$name" || -L "$dest/$name" ]] || missing+=("$2/$name")
    done
  }
  local d; for d in skills agents rules hooks templates references; do want "$RC/$d" "$d"; done
  want "$RC/ai-audit/skills" skills
  want "$RC/ai-audit/agents" agents
  want "$RC/zotpilot-skills" skills true
  if [[ -f "$RC/scripts/SHIPPED" ]]; then
    while IFS= read -r s; do [[ -z "$s" || ! -f "$RC/scripts/$s" ]] && continue
      [[ -e "$P/.claude/scripts/$s" || -L "$P/.claude/scripts/$s" ]] || missing+=("scripts/$s"); done < "$RC/scripts/SHIPPED"
  fi

  if [[ ${#missing[@]} -gt 0 ]]; then
    bad membership "${#missing[@]} upstream item(s) never linked here — run ./bootstrap-pipeline.sh --tip"
    printf '    %s\n' "${missing[@]}"
  else ok membership "every upstream item is present"; fi

  # ── 4. Every link points into THIS checkout ───────────────────────────────
  # A link into some other clone would load a different pipeline than the one
  # the lock and /promote name, and edits through it would land nowhere visible.
  local stray=() t
  while IFS= read -r l; do
    t="$(cd "$(dirname "$l")" && cd "$(dirname "$(readlink "$l")")" 2>/dev/null && pwd -P)" || continue
    # A reference may legitimately point at the author's shared voice-profile dir
    # instead of the checkout -- that is what --link-references installs, and that
    # dir is not a research-claude clone. Everything else must be in $RC.
    [[ "$l" == "$P/.claude/references/"* && "$t" != "$RC"/* ]] && continue
    [[ "$t" == "$RC"/* || "$t" == "$RC" ]] || stray+=("${l#"$P"/} -> $(readlink "$l")")
  done < <(pipeline_links "$P")
  if [[ ${#stray[@]} -gt 0 ]]; then
    bad link-target "${#stray[@]} link(s) point outside $RC"; printf '    %s\n' "${stray[@]}"
  else ok link-target "all links point into the resolved checkout"; fi

  # ── 4b. No personal skill shadows a project skill ─────────────────────────
  # Claude Code runs ~/.claude/skills/<name> INSTEAD of .claude/skills/<name> when both
  # exist ("personal over project", code.claude.com/docs/en/skills). `zotpilot register`
  # deployed exactly that for every ztp-* skill until deploy_skills=false (2026-09-29):
  # every paper silently ran the fork's user-level copies, not zotpilot-skills/.
  # A personal entry resolving to the same directory loads once and is not a shadow.
  local HOME_SKILLS="${CLAUDE_PERSONAL_SKILLS_DIR:-$HOME/.claude/skills}" shadow=() n
  if [[ -d "$P/.claude/skills" && -d "$HOME_SKILLS" ]]; then
    for l in "$P/.claude/skills"/*; do
      [[ -e "$l" || -L "$l" ]] || continue
      n="$(basename "$l")"
      [[ -e "$HOME_SKILLS/$n" || -L "$HOME_SKILLS/$n" ]] || continue
      # A regular file is not a loadable skill; a (possibly broken) symlink still counts.
      [[ -f "$HOME_SKILLS/$n" && ! -L "$HOME_SKILLS/$n" ]] && continue
      [[ "$(cd "$HOME_SKILLS/$n" 2>/dev/null && pwd -P)" == "$(cd "$l" 2>/dev/null && pwd -P)" ]] && continue
      shadow+=("$n")
    done
  fi
  if [[ ${#shadow[@]} -gt 0 ]]; then
    bad personal-shadow "${#shadow[@]} skill(s) in $HOME_SKILLS run instead of this project's: ${shadow[*]}"
    echo "    (ZotPilot: zotpilot config set deploy_skills false && zotpilot register)"
  else ok personal-shadow "no personal skill overrides a project skill"; fi

  # ── 5. Real overrides survive a clone ─────────────────────────────────────
  # A real file inside a gitignored directory needs an explicit !negation, and
  # the `/*` form to negate into at all. Without it the override is in nobody's
  # clone but this machine's — the failure Task 18 caught in the template.
  if git -C "$P" rev-parse --git-dir >/dev/null 2>&1; then
    local lost=() f
    while IFS= read -r f; do
      git -C "$P" ls-files --error-unmatch "${f#"$P"/}" >/dev/null 2>&1 || lost+=("${f#"$P"/}")
    done < <(for d in "${LINKED[@]}"; do
               [[ -d "$P/.claude/$d" ]] || continue
               # ! -name, not ! -path '*/.*': every path here is under .claude,
               # so a path test excludes the entire tree.
               # -path '*/__pycache__/*': running pipeline.py writes bytecode into the
               # LINKED .claude/scripts/, so every project grows a .pyc the first time
               # the pipeline runs. It is generated, never a project override, and a
               # coauthor's clone neither needs nor should receive it. Excluded here
               # rather than by a !negation, which would be asking each project to
               # commit a build artifact.
               find "$P/.claude/$d" -maxdepth 2 -type f ! -name '.*' \
                    ! -path '*/__pycache__/*' 2>/dev/null
             done)
    if [[ ${#lost[@]} -gt 0 ]]; then
      bad override-tracked "${#lost[@]} real file(s) under a linked dir are untracked — add a !negation to .gitignore"
      printf '    %s\n' "${lost[@]}" | head -8
    else ok override-tracked "every project override is committed"; fi
  fi

  # ── 5b. No project-local tooling ──────────────────────────────────────────
  # Skills, agents, rules and commands are PIPELINE LOGIC. They live upstream and
  # reach a project by symlink; a paper repo holds project-specific data and
  # decisions, not tooling. Check 5 above already finds real files under linked
  # dirs, but it only asks whether they are COMMITTED — it treats a real override
  # as legitimate. That is the hole this closes.
  #
  # Why it is not a style rule. One project carried a project-local skill for a
  # flextable caption workaround, kept as a deliberate carve-out by the very
  # commit that aligned the project to the canonical set. Its fix went obsolete
  # with a flextable release and nothing re-checked it, so it silently forced
  # tab- chunk labels — which Quarto does not register as crossref targets —
  # producing 158 typed table references and a rendered exhibit order that drifted
  # from the numbers the captions claimed. Worse, it functioned as a standing
  # WAIVER: two successive coder-critics declined to deduct for the defect
  # *because the local skill documented the deviation*, overriding the shared rule
  # rules/quarto-word.md, which had the correct pattern the whole time. A real
  # directory sitting among symlinks is invisible to every other gate here.
  local TOOLING=(skills agents rules commands) local_tooling=() f d2
  for d2 in "${TOOLING[@]}"; do
    [[ -d "$P/.claude/$d2" ]] || continue
    while IFS= read -r f; do local_tooling+=("${f#"$P"/}"); done \
      < <(find "$P/.claude/$d2" -maxdepth 1 -mindepth 1 ! -type l ! -name '.*' ! -name '__pycache__' 2>/dev/null | sort)
  done
  if [[ ${#local_tooling[@]} -gt 0 ]]; then
    bad local-tooling "${#local_tooling[@]} project-local tooling item(s) — promote upstream, then delete here:"
    printf '    %s\n' "${local_tooling[@]}" | head -10
    [[ ${#local_tooling[@]} -gt 10 ]] && echo "    …"
    echo "    (skills/agents/rules/commands belong in research-claude; use /promote)"
  else ok local-tooling "no skills, agents, rules or commands are project-local"; fi

  # Softer sibling: hooks/, scripts/ and templates/ may legitimately hold a
  # project-owned file (a statusline, a journal-specific template), so a real
  # file there is reported but does not fail.
  local soft=() d3
  for d3 in hooks scripts templates references; do
    [[ -d "$P/.claude/$d3" ]] || continue
    while IFS= read -r f; do soft+=("${f#"$P"/}"); done \
      < <(find "$P/.claude/$d3" -maxdepth 1 -mindepth 1 ! -type l ! -name '.*' ! -name '__pycache__' 2>/dev/null | sort)
  done
  [[ ${#soft[@]} -gt 0 ]] && warn local-support "${#soft[@]} real file(s) under hooks/scripts/templates: ${soft[*]}"

  # ── 6. Lock provenance ────────────────────────────────────────────────────
  # In --tip mode the lock is an install-time stamp, so it goes stale as the
  # pipeline advances. That is not an error; it is only wrong at submission,
  # when the lock is supposed to say which pipeline wrote the manuscript.
  local lock="$P/.claude/pipeline.lock"
  if [[ ! -f "$lock" ]]; then
    bad lock "pipeline.lock missing — a coauthor has nothing to bootstrap from"
  else
    local locked head
    locked="$(sed -n 's/^commit=//p' "$lock")"
    head="$(git -C "$RC" rev-parse HEAD 2>/dev/null)"
    if [[ "$locked" == "$head" ]]; then
      ok lock "${locked:0:7} == checkout HEAD"
    else
      local behind; behind="$(git -C "$RC" rev-list --count "$locked..$head" 2>/dev/null)"
      warn lock "records ${locked:0:7}, checkout is at ${head:0:7} (${behind:-?} commits later) — refresh before submission"
    fi
  fi
  # ── 7. Manuscript declared (D-8) ──────────────────────────────────────────
  # Every predicate, hook and skill resolves the manuscript through CLAUDE.md.
  local decl mf=""; decl="$(grep -cE '^manuscript:\s*\S+\.qmd\s*$' "$P/CLAUDE.md" 2>/dev/null || true)"; decl="${decl:-0}"
  if [[ "$decl" -eq 1 ]]; then
    mf="$(sed -nE 's/^manuscript:[[:space:]]*([^[:space:]]+\.qmd)[[:space:]]*$/\1/p' "$P/CLAUDE.md")"
    # Declared ahead of time with no .qmd anywhere yet is the pre-results state (the commit gate
    # checks the manuscript only once it is staged); a missing file beside other .qmd files is a typo.
    if [[ -f "$P/$mf" ]]; then ok manuscript-declared "$mf"
    elif [[ -z "$(find "$P" -maxdepth 2 -name '*.qmd' -not -path '*/talks/*' -not -path '*/explorations/*' -not -path '*/.claude/*' -print -quit)" ]]; then
      warn manuscript-declared "CLAUDE.md declares $mf, not written yet — /pipeline refuses until it exists"
    else bad manuscript-declared "CLAUDE.md declares $mf but it does not exist"; fi
  elif [[ "$decl" -eq 0 ]]; then
    if [[ -n "$(find "$P" -maxdepth 2 -name '*.qmd' -not -path '*/talks/*' -not -path '*/explorations/*' -print -quit)" ]]; then
      bad manuscript-declared "no 'manuscript: <file>.qmd' line in CLAUDE.md"
    else warn manuscript-declared "no manuscript yet — /pipeline refuses until one is declared"; fi
  else bad manuscript-declared "CLAUDE.md declares $decl manuscripts; exactly one is required"; fi
  # Plan 2026-12-18 B1: the target journal is declared, so /write norms and `pre writer` know which norms apply.
  local tj; tj="$(grep -cE '^target-journal:[[:space:]]*[^[:space:]]' "$P/CLAUDE.md" 2>/dev/null || true)"; tj="${tj:-0}"
  if [[ "$tj" -eq 1 ]]; then ok target-journal "$(sed -nE 's/^target-journal:[[:space:]]*(.*[^[:space:]])[[:space:]]*$/\1/p' "$P/CLAUDE.md")"
  elif [[ "$tj" -eq 0 ]]; then warn target-journal "no 'target-journal: <name>' line in CLAUDE.md — \`pre writer\` refuses until one is declared and /write norms has run"
  else warn target-journal "CLAUDE.md declares $tj target journals; exactly one is required"; fi
  # CLAUDE.md loads into every session; dated history in it gets asserted as current fact
  # (rules diet, docs/plans/2026-10-12_rule-diet.md). History belongs in the project's own docs history file.
  local cl; cl="$(wc -l < "$P/CLAUDE.md" 2>/dev/null | tr -d ' ')"; cl="${cl:-0}"
  # Both CLAUDE.md caps FAIL for any paper with a manuscript (author ruling 2026-12-11: a manuscript
  # with no `design:` block fails the gates; the facts live in that block). Only a paper with no
  # manuscript yet still WARNs. `retro` records whether the block is present, for helpers-current.
  local retro=warn cap=bad
  [[ "$decl" -eq 1 && -f "$P/$mf" ]] || cap=warn
  if [[ "$decl" -eq 1 && -f "$P/$mf" ]] && python3 -c '
import sys; sys.path.insert(0, sys.argv[1]); import design_block as d
sys.exit(0 if d.design_block(open(sys.argv[2], encoding="utf-8", errors="ignore").read()) is not None else 1)' "$RC/scripts" "$P/$mf" 2>/dev/null; then retro=bad; fi
  local tail_note=""
  [[ "$cap" == warn ]] && tail_note=" (fails once the paper has a manuscript)"
  # A paper the author exempted from the design block (`design-exempt:` in CLAUDE.md, ruling
  # 2026-12-11) keeps its design record in CLAUDE.md, so with no block there both caps only WARN.
  local exempt=0; grep -qE '^design-exempt:[[:space:]]*[^[:space:]]' "$P/CLAUDE.md" 2>/dev/null && exempt=1
  [[ "$exempt" -eq 1 && "$cap" == bad && "$retro" == warn ]] && { cap=warn; tail_note=" (design-exempt: the design record is CLAUDE.md)"; }
  [[ "$exempt" -eq 0 && "$cap" == bad && "$retro" == warn ]] && tail_note=" — design: NOT-RETROFITTED: add a design: block to the manuscript front matter and have the author sign it in chat (\`approve design sign\`, core rule 13)"
  if [[ "$cl" -le 60 ]]; then ok claude-md-size "$cl lines"
  else "$cap" claude-md-size "CLAUDE.md is $cl lines (cap 60) — move dated status and history to a history file under the project docs folder$tail_note"; fi
  # A dated treatment/event or a hypothesis line in CLAUDE.md is a second, unsigned copy of the design.
  local facts; facts="$(grep -nEi '(treat(ment|ed)|event)[^.]{0,40}(19|20)[0-9]{2}-[0-9]{2}(-[0-9]{2})?|^[[:space:]]*[-*]?[[:space:]]*\**H[0-9]+\**[[:space:]]*[:.)]' "$P/CLAUDE.md" 2>/dev/null || true)"
  [[ -z "$facts" ]] && ok claude-md-design-facts "none" || "$cap" claude-md-design-facts "design facts belong in the manuscript's design: block$tail_note: $(echo "$facts" | head -2 | tr '\n' ' ')"

  # The claim helpers are PASTED into the setup chunk (core rule 1: nothing sourced), so a fix to
  # templates/claims-helpers.R.txt reaches a paper only when it re-pastes. The block between the
  # start and end markers must equal the template byte for byte; a paper with no block is not retrofitted.
  if [[ "$decl" -eq 1 && -f "$P/$mf" && -f "$RC/templates/claims-helpers.R.txt" ]]; then
    local hv; hv="$(python3 - "$P/$mf" "$RC/templates/claims-helpers.R.txt" <<'PY'
import re, sys
ms, tpl = open(sys.argv[1], encoding="utf-8", errors="ignore").read(), open(sys.argv[2], encoding="utf-8").read()
block = re.compile(r"^# ---- claims helpers.*?^# ---- end claims helpers ----$", re.S | re.M)
m = block.search(ms); t = block.search(tpl)
if not m: print("absent")
elif not t: print("template-unmarked")
elif m.group(0) == t.group(0): print("current")
else:
    v = re.search(r'rc_helpers_version <- "([^"]+)"', m.group(0)); print("stale " + (v.group(1) if v else "(no version line)"))
PY
)"
    case "$hv" in
      current) ok helpers-current "pasted block equals the template" ;;
      absent) [[ "$retro" == bad ]] && warn helpers-current "manuscript has a design: block but no pasted claims helpers (retrofit Task 17 Step 4)" || ok helpers-current "not retrofitted" ;;
      *) bad helpers-current "pasted claims helpers differ from the template ($hv) — re-paste from .claude/templates/claims-helpers.R.txt" ;;
    esac
  fi

  # The models helpers (templates/models-helpers.R.txt) are pasted the same way, and are needed only
  # once the design: block carries a `models:` map (author ruling 2026-12-11): from then on the block
  # between the markers must equal the template byte for byte.
  if [[ "$decl" -eq 1 && -f "$P/$mf" && -f "$RC/templates/models-helpers.R.txt" ]]; then
    local mh; mh="$(python3 - "$RC/scripts" "$P/$mf" "$RC/templates/models-helpers.R.txt" <<'PY'
import re, sys
sys.path.insert(0, sys.argv[1]); import design_block as d
ms, tpl = open(sys.argv[2], encoding="utf-8", errors="ignore").read(), open(sys.argv[3], encoding="utf-8").read()
dd = d.design_dict(ms) or {}
if not dd.get("models"): print("not-needed"); sys.exit()
block = re.compile(r"^# ---- models helpers.*?^# ---- end models helpers ----$", re.S | re.M)
m = block.search(ms); t = block.search(tpl)
print("absent" if not m else "current" if m.group(0) == t.group(0) else "stale")
PY
)"
    case "$mh" in
      current) ok models-helpers-current "pasted block equals the template" ;;
      not-needed) ok models-helpers-current "design: block has no models: map yet" ;;
      absent) bad models-helpers-current "design: block has a models: map but the manuscript has no pasted models helpers — paste .claude/templates/models-helpers.R.txt below the claims helpers and call rc_assert_windows() in each model chunk" ;;
      *) bad models-helpers-current "pasted models helpers differ from the template — re-paste from .claude/templates/models-helpers.R.txt" ;;
    esac
  fi

  # The pre-commit gate is a git hook, installed by apply.sh as core.hooksPath. A hooksPath that names
  # a missing directory runs no hook and the commit still succeeds — which is exactly what a fresh
  # git worktree without the links gets, so the link must be checked, not just the config.
  if git -C "$P" rev-parse --git-dir >/dev/null 2>&1; then
    local hp; hp="$(git -C "$P" config --get core.hooksPath 2>/dev/null || true)"
    if [[ "$hp" == ".claude/hooks/git" && -x "$P/.claude/hooks/git/pre-commit" ]]; then ok git-hooks-path ".claude/hooks/git"
    else bad git-hooks-path "pre-commit gate not installed here — run apply.sh --project-dir <this checkout> --link"; fi
  fi

  # ── 8. gitignore covers the linked dirs ───────────────────────────────────
  local gi_missing=() pat
  for pat in '.claude/skills/*' '.claude/agents/*' '.claude/rules/*' '.claude/hooks/*' '.claude/scripts/*' '.claude/templates/*' '.claude/references/*' 'quality_reports/agent_dispatch.jsonl' '.claude/state/design_token.json'; do
    grep -qxF "$pat" "$P/.gitignore" 2>/dev/null || gi_missing+=("$pat")
  done
  [[ ${#gi_missing[@]} -eq 0 ]] && ok gitignore-covers || bad gitignore-covers "missing lines: ${gi_missing[*]}"

  # ── 9. State file is schema-valid when present ────────────────────────────
  if [[ -f "$P/quality_reports/pipeline_state.json" ]]; then
    if python3 "$RC/scripts/pipeline.py" --root "$P" state validate >/dev/null 2>&1; then ok state-valid
    else bad state-valid "quality_reports/pipeline_state.json fails pipeline.py state validate"; fi
  else warn state-valid "no pipeline_state.json yet"; fi

  # -- 10. Hooks the shipped skills depend on are wired ----------------------
  # A linked hook does nothing until settings.json names it, so membership is not
  # enough: dispatch-log.py feeds the log that pipeline.py's `critic-ran` reads, and
  # critic-pairing.py is what makes a session notice it skipped a critic.
  # The required set is DERIVED from seeds/settings.json, never hardcoded here. It was a
  # hardcoded trio, and that is exactly how two hooks went unwired in all six repos without
  # this check noticing (two hooks seeded 2026-09-10 and 2026-09-23, both since deleted). Seeding a hook only affects NEW projects --
  # settings.json is project-owned and copy_seed never overwrites -- so an existing repo
  # silently never gets it. Deriving the list means a newly seeded hook is required
  # everywhere the moment it is seeded. protect-files.sh joined the seed 2026-09-24
  # (Phase 4.1, divergence D-3) -- the 2026-09-08 "opt-in per project" ruling (design
  # spec R-7, a different document's numbering than this repo's rulings appendix, which
  # has its own, unrelated R-7 -- the two were conflated in one 2026-09-23 audit note)
  # left every generated evidence file unprotected in all six repos, and `/review` had
  # already bolted on its own `git status --porcelain` check for exactly the failure this
  # hook exists to prevent.
  local sj="$P/.claude/settings.json" hw_missing=() h seed_hooks
  seed_hooks="$(jq -r '[.hooks[]?[]?.hooks[]?.command // empty] | .[]' \
                 "$RC/seeds/settings.json" 2>/dev/null | sed 's|.*/||' | sort -u)"
  if [[ -f "$sj" ]] && command -v jq >/dev/null 2>&1; then
    for h in $seed_hooks; do
      jq -e --arg h "$h" '[.hooks[]?[]?.hooks[]?.command // empty] | map(select(contains($h))) | length > 0' \
        "$sj" >/dev/null 2>&1 || hw_missing+=("$h")
    done
    if jq -e '[.hooks[]?[]?.hooks[]?.command // empty] | map(select(contains("post-merge") or contains("hooks/git/"))) | length > 0' \
      "$sj" >/dev/null 2>&1; then hw_missing+=("settings.json wires a git hook (post-merge / hooks/git/) as a Claude hook"); fi
    [[ ${#hw_missing[@]} -eq 0 ]] && ok hooks-wired || bad hooks-wired "${hw_missing[*]}"
  else warn hooks-wired "no settings.json or no jq"; fi

  [[ -f "$P/bootstrap-pipeline.sh" ]] && ok bootstrap || bad bootstrap "bootstrap-pipeline.sh missing"
}

if [[ "$ALL" == true ]]; then
  RESEARCH_DIR="${RESEARCH_DIR:-$HOME/Research}"
  for p in "$RESEARCH_DIR"/*/; do
    [[ -d "$p/.claude" && -f "$p/bootstrap-pipeline.sh" ]] || continue
    check_project "$p"; echo
  done

  # Vendored ZotPilot skills vs the fork. Network, so WARN-only; exit 1 = differs.
  # Resolve through a symlinked invocation to the real scripts/ dir. No set -e here, but
  # the rc is captured explicitly anyway.
  sync_dir="$(cd "$(dirname "$(python3 -c 'import os,sys; print(os.path.realpath(sys.argv[1]))' "$0")")" && pwd -P)"
  zp_rc=0; zp_out="$("$sync_dir/sync-zotpilot-skills.sh" --check 2>&1)" || zp_rc=$?
  case $zp_rc in
    0) ok zotpilot-vendored "zotpilot-skills/ matches the fork" ;;
    1) warn zotpilot-vendored "zotpilot-skills/ is behind the fork — run scripts/sync-zotpilot-skills.sh"
       printf '%s\n' "$zp_out" | sed -n '2,6p' ;;
    *) warn zotpilot-vendored "could not reach the fork (offline?) — freshness not checked"
       printf '%s\n' "$zp_out" | sed -n '1,2p' ;;
  esac
else
  check_project "$PROJECT_DIR"
fi

[[ $fail -eq 0 ]] && echo "✓ check_install: PASS" || echo "✗ check_install: FAIL"
exit $fail
