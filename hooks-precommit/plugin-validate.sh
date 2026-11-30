#!/usr/bin/env bash
# pre-commit hook: validate the plugin at the repository root.
# Skips (exit 0) when the claude CLI is not installed, so contributors without
# Claude Code can still commit; CI runs the same check with a pinned CLI.
set -euo pipefail

if ! command -v claude >/dev/null 2>&1; then
	echo "plugin-validate: claude CLI not found on PATH; skipping (CI still validates)."
	exit 0
fi

export DISABLE_AUTOUPDATER=1
exec claude plugin validate . --strict
