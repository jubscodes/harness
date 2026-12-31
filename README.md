# harness

My agent harness: the skills, agents and scripts I use with Claude Code and other coding agents. Nothing to install as a whole. **Copy the tool you want.**

```bash
git clone --depth 1 https://github.com/jubscodes/harness ~/.harness
cp -r ~/.harness/skills/<name> ~/.claude/skills/
```

For one project only, copy into the project's `.claude/skills/` instead. Every skill is a folder with a `SKILL.md`, so it also works with any agent that reads [Agent Skills](https://agentskills.io).

## Skills

| Skill | What it does |
|---|---|
| [harness-doctor](skills/harness-doctor) | Audits a repo's agent harness: CLAUDE.md, skills, hooks, memory, guides and sensors. |
| [harness-compare](skills/harness-compare) | Runs the same tasks on two versions of your harness and says whether the difference could be chance. |
| [claude-memory-graph](skills/claude-memory-graph) | Turns every Claude Code memory into one offline, interactive HTML graph. [Live demo](https://jubs.studio/claude-memory-graph/). |
| [housekeeping](skills/housekeeping) | Evidence-based git and machine cleanup: proves what's merged before removing worktrees and branches. |
| [design-inspiration](skills/design-inspiration) | Finds visual references (Awwwards, Pinterest, Dribbble, Mobbin and more) and builds a self-contained moodboard. |

### Design expertise (from [get-shit-pretty](https://github.com/jubscodes/get-shit-pretty))

Standalone design skills. They work on their own and get sharper inside a GSP project.

| Skill | What it does |
|---|---|
| [gsp-color](skills/gsp-color) | Color systems: palettes, contrast, semantic mapping, dark mode. |
| [gsp-typography](skills/gsp-typography) | Type systems: scale, pairing, fluid type, vertical rhythm. |
| [gsp-visuals](skills/gsp-visuals) | Visual direction: imagery, 3D, video, textures. |
| [gsp-icons](skills/gsp-icons) | Icon systems: library, sizing, containers, custom SVG. |
| [gsp-logo](skills/gsp-logo) | Logo directions: concepts, variations, usage rules. |
| [gsp-accessibility](skills/gsp-accessibility) | Accessibility audits: contrast, tokens, screens, code, compliance statement. Uses the [auditor agent](agents/gsp-accessibility-auditor.md). |
| [gsp-style](skills/gsp-style) | Applies a design style preset: tokens and foundations without the full branding pipeline. |

Source of truth for these is get-shit-pretty; `scripts/sync-gsp.sh` refreshes them.

## Layout

```
skills/<name>/SKILL.md   one folder per skill
agents/                  subagents some skills use
scripts/                 maintenance scripts for this repo
```

More kinds of tools (commands, hooks, CLAUDE.md patterns) land here as they're ready.

## License

MIT
