#!/usr/bin/env bash
# pre-commit hook: run the plugin's hook case tables when the repo has them.
# The runner is started with /bin/bash when present, which is bash 3.2 on
# macOS, so the tables also exercise the oldest bash the hooks must support.
set -euo pipefail

runner="tests/run_hook_cases.sh"
if [ ! -f "$runner" ]; then
	echo "hook-case-tables: ${runner} not found; nothing to run."
	exit 0
fi

if [ -x /bin/bash ]; then
	exec /bin/bash "$runner"
fi
exec bash "$runner"
