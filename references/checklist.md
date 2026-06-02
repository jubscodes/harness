# Harness Audit Checklist

Score each dimension: **✓ good · ⚠ weak · ✗ missing**. Tag fixes **[cheap]** (deterministic, do first) or **[deeper]**.

## 1. The Contract — `CLAUDE.md`
- CLAUDE.md exists at repo root (and loads — not empty)
- Contains **hard constraints** — explicit *always / never* rules
- **Under ~200 lines** (always-on; every line taxes every turn)
- Holds *facts and rules*, not long how-to procedures (those belong in skills)
- Build / test / run commands are stated
- **Smell:** a section that's grown into a multi-step procedure → should be a skill
Fixes: scaffold a 6-line Must-always / Must-never contract [cheap]; move how-to into a skill [deeper]; split language/dir-specific rules into `.claude/rules/*.md` with `paths` frontmatter [deeper].

## 2. Skills — `.claude/skills/`
- At least one skill captures a repeated expertise (if the user explains the same thing twice, it should exist)
- Each `description` says **WHEN to use** (third person, triggers/symptoms) — NOT what it does
- Names are gerund / verb-first, lowercase-hyphen, no "claude"/"anthropic"
- Large skills use **progressive disclosure**: lean `SKILL.md` orchestrator + `references/` (not a monolith)
- No duplicated/overlapping descriptions (Claude can't pick the right one)
Fixes: rewrite a what-it-does description into when-to-use [cheap]; split a >500-line SKILL.md into references/ [deeper]; capture an obvious repeated playbook as a new skill [deeper].

## 3. Guides — feedforward (steer *before*)
- Conventions / style documented (in CLAUDE.md or rules)
- Specs or task docs for non-trivial work
- Architecture notes the agent can follow
Fixes: add a short conventions block [cheap].

## 4. Sensors — feedback (check *after*)
- Tests exist and run with **one command**
- Linter + formatter configured
- Type-checker present (if a typed language)
- CI runs the checks (`.github/workflows/`)
- Bonus: error/CI output is **agent-friendly** — tells the agent how to fix it ("a positive kind of prompt injection")
- **Balance:** not feedforward-only (rules, never verified) nor feedback-only (checks, no guidance)
Fixes: state the lint/test command in CLAUDE.md so the agent self-checks [cheap]; add a CI workflow [deeper]; make a key error message instruct the fix [cheap].

## 5. Enforcement — hooks
- `PreToolUse` hook(s) for hard guarantees — block secrets, block edits to `.env`, lint-on-edit
- Guardrails are **hooks, not just prose** ("a rule is only hard if a hook blocks it")
- Config-protection: the agent can't quietly weaken linter/formatter configs to pass
Fixes: add a pre-commit secret-scan / lint hook in `.claude/settings.json` or `.claude/hooks/` [cheap–ish].

## 6. Memory & state
- Decisions/progress captured durably (`MEMORY.md`, decision logs, ADRs)
- State survives context resets (handoff notes, a progress/STATE file for long tasks)
Fixes: add a `MEMORY.md` the agent reads/writes [cheap].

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
