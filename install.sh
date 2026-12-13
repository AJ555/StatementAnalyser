#!/usr/bin/env bash
# Installs the statement-analyser skill for Claude Code (macOS / Linux).
# Usage: bash install.sh            -> personal skill, all projects (~/.claude/skills)
#        bash install.sh --project  -> this project only (./.claude/skills)
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
if [ "${1:-}" = "--project" ]; then DEST="$PWD/.claude/skills"; else DEST="$HOME/.claude/skills"; fi
command -v python3 >/dev/null || { echo "python3 not found. Install Python 3.8+ first."; exit 1; }
mkdir -p "$DEST"
rm -rf "$DEST/statement-analyser"
cp -R "$HERE/skills/statement-analyser" "$DEST/statement-analyser"
find "$DEST/statement-analyser" -name __pycache__ -type d -prune -exec rm -rf {} +
echo "Installed to $DEST/statement-analyser"
python3 -B "$DEST/statement-analyser/scripts/finance.py" check "$DEST/statement-analyser/assets/sample_bank_statement.json" >/dev/null \
  && echo "Self-check passed. Restart Claude Code to pick up the skill."
