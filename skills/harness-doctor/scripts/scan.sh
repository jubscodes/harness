#!/usr/bin/env bash
# harness-doctor — deterministic inventory of a repo's Claude Code harness.
# Cheap + repeatable: run this first, then read what it can't judge
# (skill descriptions, CLAUDE.md content) and apply references/checklist.md.
#
# Usage: scripts/scan.sh [REPO_DIR]   (defaults to the current directory)
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="${1:-.}"
cd "$ROOT" 2>/dev/null || { echo "scan: cannot enter '$ROOT'" >&2; exit 1; }

lc() { [ -f "$1" ] && wc -l < "$1" | tr -d ' ' || echo 0; }
yn() { [ -e "$1" ] && echo present || echo no; }

echo "# Harness scan — $(basename "$PWD")"

echo; echo "## Contract"
[ -f CLAUDE.md ] && echo "CLAUDE.md: present ($(lc CLAUDE.md) lines)" || echo "CLAUDE.md: MISSING"
[ -f .claude/CLAUDE.md ] && echo ".claude/CLAUDE.md: present ($(lc .claude/CLAUDE.md) lines)"
[ -f AGENTS.md ] && echo "AGENTS.md: present ($(lc AGENTS.md) lines)"
if grep -qiE 'must (always|never)|\bnever\b|\balways\b' CLAUDE.md .claude/CLAUDE.md AGENTS.md 2>/dev/null; then
  echo "always/never rules: found"; else echo "always/never rules: not found"; fi

echo; echo "## Skills (.claude/skills)"
echo "count: $(find .claude/skills -maxdepth 2 -name SKILL.md 2>/dev/null | wc -l | tr -d ' ')"
find .claude/skills -maxdepth 2 -name SKILL.md 2>/dev/null | head -8 | while read -r s; do
  echo "  · $(basename "$(dirname "$s")"): $(grep -m1 '^description:' "$s" 2>/dev/null | sed 's/description: *//' | cut -c1-86)"
done

echo; echo "## Other harness pieces"
for d in .claude/commands .claude/agents .claude/hooks .claude/rules rules; do
  [ -d "$d" ] && echo "$d: present ($(find "$d" -type f 2>/dev/null | wc -l | tr -d ' ') files)"
done
echo ".mcp.json: $(yn .mcp.json)"
if grep -ql '"hooks"' .claude/settings.json .claude/settings.local.json 2>/dev/null; then
  echo "hooks in settings.json: yes"; else echo "hooks in settings.json: no"; fi

echo; echo "## Sensors (feedback)"
for f in package.json pyproject.toml Cargo.toml go.mod tsconfig.json biome.json .eslintrc.json eslint.config.js ruff.toml .prettierrc; do
  [ -f "$f" ] && echo "$f: present"
done
[ -d .github/workflows ] && echo "CI: $(find .github/workflows -type f 2>/dev/null | wc -l | tr -d ' ') workflow(s)" || echo "CI: none"
if find . -path ./node_modules -prune -o \( -name '*.test.*' -o -name '*.spec.*' -o -name '*_test.*' \) -print 2>/dev/null | grep . >/dev/null; then
  echo "test files: found"; else echo "test files: none"; fi
[ -f package.json ] && command -v node >/dev/null && \
  echo "package.json scripts: $(node -e "try{process.stdout.write(Object.keys(require('./package.json').scripts||{}).join(', ')||'-')}catch(e){process.stdout.write('-')}" 2>/dev/null)"

echo; echo "## Enforcement"
echo ".claude/hooks/: $(yn .claude/hooks)"
if grep -rql 'PreToolUse' .claude 2>/dev/null; then echo "PreToolUse hooks: referenced"; else echo "PreToolUse hooks: none"; fi
if command -v python3 >/dev/null; then
  echo; echo "## Do the guards block when they fail?"
  python3 "$HERE/check_guards.py" .
else echo "guard check: skipped, needs python3"; fi

echo; echo "## Memory & state"
echo "MEMORY.md: $(yn MEMORY.md)"; echo "STATE.md: $(yn STATE.md)"
[ -d logs ] && echo "logs/: present"
[ -d docs/decisions ] && echo "docs/decisions (ADRs): present"

echo; echo "## Could an agent work here alone, from a fresh clone?"
if command -v python3 >/dev/null; then python3 "$HERE/check_readiness.py" .
else echo "readiness check: skipped, needs python3"; fi

echo; echo "# end scan — apply references/checklist.md against this inventory."
