# 🩺 Harness Doctor

A Claude Code **skill that audits your agent harness** — and tells you what's good, what's missing, and what to fix first.

> **Agent = Model + Harness.** The model is one box. *Everything else* — your `CLAUDE.md` contract, your skills, your tests and linters, your hooks — is the harness, and it's the part you build. Harness Doctor grades it.
> Framing after Birgitta Böckeler, [*Harness Engineering*](https://martinfowler.com/articles/harness-engineering.html) (martinfowler.com).

It's also a worked example of a **robust skill**: a lean `SKILL.md` orchestrator that loads `references/checklist.md` on demand (progressive disclosure). It audits the very thing it's made of.

## What it checks

| Dimension | It looks for |
|---|---|
| **Contract** | `CLAUDE.md` exists, has hard *always/never* rules, is **< ~200 lines**, holds facts not how-to |
| **Skills** | descriptions written **WHEN-not-WHAT**, gerund names, progressive disclosure, no overlaps |
| **Guides** *(feedforward)* | conventions, specs, architecture docs that steer *before* the agent acts |
| **Sensors** *(feedback)* | tests, linter, type-checker, CI that check *after* — and the feedforward/feedback balance |
| **Enforcement** | `PreToolUse` **hooks** for hard guarantees (a rule is only hard if a hook blocks it), and whether each guard **still blocks when it fails** |
| **Memory & State** | durable decisions/progress that survive context resets; long-task state |
| **Improvement loop** | the harness *gets better* — evals, fail→fix→encode, drift monitoring |
| **Ready to work alone** | what an agent finds in a **fresh clone**: a test command it is told about, a way to open the app, no private accounts, checks on every PR, written principles, scheduled upkeep |

Output is a scannable **scorecard + prioritized fixes** (cheapest, most deterministic first — *start cheap*), then it offers to apply the easy ones.

## Install

```bash
git clone --depth 1 https://github.com/jubscodes/harness ~/.harness
cp -r ~/.harness/skills/harness-doctor ~/.claude/skills/
```

More tools: [jubscodes/harness](https://github.com/jubscodes/harness).

## Use

In any repo:
```
/harness-doctor
```
or just ask: *"audit this repo's harness."* It scans, scores, reports, and offers fixes.

## How it's built

```
harness-doctor/
├── SKILL.md              # the orchestrator — process + "load X when Y"
├── references/
│   ├── checklist.md      # the audit criteria, loaded on demand
│   └── principles.md     # the why + sources (Böckeler · ECC · Anthropic · skills.sh)
├── scripts/
│   ├── scan.sh           # read-only inventory, run first
│   └── check_guards.py   # do the PreToolUse guards block when they fail?
└── tests/                # python3 tests/test_check_guards.py
```

That's the anatomy of a strong skill: the orchestrator stays lean; the depth lives one hop away.

## Credits

- **Harness Engineering** framing — Birgitta Böckeler / Thoughtworks · https://martinfowler.com/articles/harness-engineering.html
- **When to use what / skill best practices** — Claude Code docs · https://code.claude.com/docs
- Built by [Julia Buratto](https://juliaburatto.com), `get-shit-pretty` author and software engineer.

## License

MIT © Julia Hoffmann Buratto
