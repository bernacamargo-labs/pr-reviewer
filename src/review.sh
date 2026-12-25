#!/usr/bin/env bash
# Run Claude over ctx/ (cwd) and pr/ with read-only tools. No GitHub token here.
set -euo pipefail
src="$(cd "$(dirname "$0")" && pwd)"
cd ctx
"${CLAUDE_BIN:-claude}" -p \
  --restricted --safe-mode --strict-mcp-config --no-session-persistence \
  --tools "Read,Grep,Glob" --permission-mode dontAsk --add-dir ../pr \
  --model "$MODEL" --output-format json --json-schema "$(cat "$src/schema.json")" \
  < "$src/prompt.md" > ../claude.json || { jq -r '.result // "no result"' ../claude.json >&2; exit 1; }
jq -e '.is_error == false and (.structured_output | type == "object")' ../claude.json >/dev/null \
  || { jq -r '.subtype, .result' ../claude.json >&2; exit 1; }
echo "result=$(jq -c .structured_output ../claude.json)" >> "$GITHUB_OUTPUT"
