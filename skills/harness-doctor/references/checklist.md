# Harness Audit Checklist

Score each dimension: **✓ good · ⚠ weak · ✗ missing**. Tag fixes **[cheap]** (deterministic, do first) or **[deeper]**.
For the *why* behind every criterion, read `references/principles.md`.

## 1. The Contract — `CLAUDE.md`
- CLAUDE.md exists at repo root (and loads — not empty)
- Contains **hard constraints** — explicit *always / never* rules
- **Under ~200 lines** (always-on; every line taxes every turn)
- Holds *facts and rules*, not long how-to procedures (those belong in skills)
- Build / test / run commands are stated
- **Smell:** a section that's grown into a multi-step procedure → should be a skill
Fixes: scaffold a 6-line Must-always / Must-never contract [cheap]; move how-to into a skill [deeper]; split language/dir rules into `.claude/rules/*.md` with `paths` frontmatter — "specific overrides general, like CSS" [deeper].

## 2. Skills — `.claude/skills/`
- At least one skill captures a repeated expertise (explained twice → it should exist)
- Each `description` says **WHEN to use** (third person, triggers/symptoms) — NOT what it does
- Names are gerund / verb-first, lowercase-hyphen, no "claude"/"anthropic"
- No duplicated/overlapping descriptions (Claude can't pick the right one)
- **Robust anatomy** for non-trivial skills (progressive disclosure): lean `SKILL.md` orchestrator + `references/` (the dominant pattern across the most-installed skills.sh skills) + `scripts/` (deterministic steps), `templates/` (starters), `rules/` (one file per rule) as needed; **keep the checklist inline** in SKILL.md
- SKILL.md body roughly < 500 lines (split into references/ past that)
Fixes: rewrite a what-it-does description into when-to-use [cheap]; split a monolith SKILL.md into references/ [deeper]; move exact/repeatable steps into `scripts/` [deeper].

## 3. Guides — feedforward (steer *before*)
- Conventions / style documented (in CLAUDE.md or rules)
- Specs or task docs for non-trivial work
- Architecture notes the agent can follow
Fixes: add a short conventions block [cheap].

## 4. Sensors — feedback (check *after*)
- Tests exist and run with **one command**
- Linter + formatter configured · type-checker (if typed language)
- CI runs the checks (`.github/workflows/`)
- **Computational present, not only inferential** — fast deterministic controls (tests, linters, type-checkers) before slow/expensive ones (LLM-as-judge, review agents). *Start cheap.*
- **Shift-left ("keep quality left")** — cheap controls run pre-commit / before the agent acts; expensive ones (mutation testing, deep review) post-integration in CI
- **Coverage across the three regulation categories** (Böckeler):
  - *Maintainability* — style, complexity, duplication, coverage
  - *Architecture fitness* — fitness functions / structural tests (ArchUnit, dep-cruiser) enforcing module boundaries
  - *Behaviour / correctness* — the hardest; don't blindly trust AI-generated tests
- **Agent-friendly output** — error/CI messages tell the agent how to fix it ("a positive kind of prompt injection")
- **Balance** — not feedforward-only (rules, never verified) nor feedback-only (checks, no guidance)
Fixes: state the lint/test command in CLAUDE.md so the agent self-checks [cheap]; make a key error message instruct the fix [cheap]; add structural tests for module boundaries [deeper]; add a CI workflow [deeper].

## 5. Enforcement — hooks
- `PreToolUse` hook(s) for hard guarantees — block secrets, block edits to `.env`, lint-on-edit
- Guardrails are **hooks, not just prose** ("a rule is only hard if a hook blocks it")
- **The guard blocks when it fails, not only when it works.** `scan.sh` lists each `PreToolUse` guard (or run `scripts/check_guards.py`). Two separate ways to let the action through:
  - *It fails*: a crash, timeout, missing script or exit 1 does not block. Only exit 2 or a `deny` does, unless the hook sets `"onFailure": "block"` (Claude Code 2.1.295 or later; no effect on `async` hooks)
  - *It handles its own error and exits 0*: `|| exit 0`, `except: sys.exit(0)`, `catch {}`, or `CMD=$(jq …)` with no check. `onFailure` can't catch this, because nothing failed
- **Reading the scan** — *FAILS OPEN* names what lets the action through. *CHECK BY HAND* is a line that may be fine: read it before reporting it. *OPENS IF IT CRASHES* means `onFailure` is missing and no risky line was found: add it where the guard must hold. Neither that nor *No problem found* is proof
- **Proof** — with the user's OK, feed the guard an event it can't read: `echo '{not json' | .claude/hooks/guard.sh; echo $?` should print 2 (any non-zero code will do if `onFailure` is `"block"`). Read the script first, since this runs it
- Some guards fail open on purpose, so work never stops on a broken hook. Fine for a style nudge. For money, secrets or production, ask
- **Config-protection** — the agent can't quietly weaken linter/formatter configs to make a check pass
Fixes: add `"onFailure": "block"` to each guard that must hold [cheap]; make unreadable input refuse, as in `CMD=$(jq -er '.tool_input.command // ""') || exit 2` [cheap]; add a pre-commit secret-scan / lint hook in `.claude/settings.json` or `.claude/hooks/` [cheap–ish].

## 6. Memory & State
- **Memory** — durable decisions/progress (`MEMORY.md`, decision logs, ADRs) that survive context resets
- **State** — long-task progress tracked (plan mode + a `STATE.md`/progress file); guards against "starts too much / stops too early / loses context between sessions"
- Bonus: `SessionStart` / `PreCompact` hooks save & restore state across compaction
Fixes: add a `MEMORY.md` the agent reads/writes [cheap]; add a progress/STATE file for long work [cheap].

## 7. Improvement loop — does the harness get better?
- A **ritual to encode fixes**: when the agent fails, the gap becomes a CLAUDE.md rule, a new skill, or a hook (*fail → fix the file → never again*)
- Skills have **evals** (scenarios that prove they work) — or at least the author tests them (Claude-A writes / Claude-B uses)
- **Drift monitoring** — recurring checks for dead code, stale tests, dependency vulns *outside* the change lifecycle
- The harness is treated as an **ongoing engineering practice**, not a one-time config
Fixes: add a "learnings"/decisions log the agent updates after mistakes [cheap]; add 2–3 eval scenarios for a key skill [deeper]; schedule a drift scan [deeper].

## 8. Ready to work alone — what a fresh clone gives an agent
A cloud session or a scheduled run starts from a fresh clone: no `.env`, no login, nobody to ask. `scan.sh` ends with seven answers. **YES** means a file is there, not that it works. **LOOK** is yours to settle. **NO** goes by file names, so check that the thing isn't there under another name:
- **Told the command** — only in the README? Claude Code loads `CLAUDE.md`, not the README. One line pointing to it is enough
- **A way to open the app** — tests prove the code, not the screen. If browser tests need a login, find out which screens work without one, and say so in the recipe
- **Private accounts** — for each blank key: is there a local stand-in, a test account, or a part of the app that runs without it? Never put a production key in the environment to turn this into a YES
- **Principles** — read what exists first, it may have another name (a rulebook, ADRs, a design contract). A small or static repo may need none. Useful ones record choices ("we lose precision before we ask for more data"), not descriptions
- **Upkeep** — a schedule helps only if someone reads its output. Ask about Claude scheduled tasks, they are not in the repo
- **Proof** — with the user's OK, clone the repo to an empty folder and follow its own instructions. What breaks there breaks for the agent
Fixes: name the test command in `CLAUDE.md` [cheap]; run `/run-skill-generator`, built into Claude Code, to record how to start the app [cheap]; run the tests on pull requests [cheap]; write the threat model, including the risks you accept [deeper]; schedule upkeep, after the recipe works [deeper].

## Right tool for the job — flag misplacements
| If the repo… | it should use… |
|---|---|
| has "always do X" rules | CLAUDE.md |
| repeats a prompt / playbook | a skill (`/command`) |
| floods context with side-task output | a subagent |
| needs something every time, no judgment | a hook |
| needs to reach an external system | MCP |
| shares the same setup across repos | a plugin |
(Source: Claude Code docs — features-overview.)

## Scoring & output
- Per dimension: **✓✓ strong / ✓ ok / ⚠ weak / ✗ missing**.
- Lead the fix list with the **Top 3 cheapest, highest-impact** moves (start cheap).
- Be honest: if the repo has almost no harness, say so plainly and give the 3 first steps.
