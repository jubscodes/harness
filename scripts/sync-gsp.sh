#!/bin/sh
# Refresh the GSP expertise skills from their source of truth: get-shit-pretty main, gsp/skills.
# Usage: scripts/sync-gsp.sh [path-to-get-shit-pretty]   (default: sibling ../get-shit-pretty)
set -eu
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
GSP="$(cd "${1:-$ROOT/../get-shit-pretty}" && pwd)"
REF="${GSP_REF:-main}"
cd "$ROOT"
for s in color typography visuals icons logo accessibility style; do
  rm -rf "skills/gsp-$s"
  git -C "$GSP" archive "$REF" "gsp/skills/gsp-$s" | tar -x --strip-components=2 -C skills
done
git -C "$GSP" show "$REF:gsp/agents/gsp-accessibility-auditor.md" > agents/gsp-accessibility-auditor.md
echo "synced from $GSP@$REF"
