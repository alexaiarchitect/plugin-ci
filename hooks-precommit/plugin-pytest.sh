#!/usr/bin/env bash
# pre-commit hook: run the plugin's pytest suite (`-m pytest tests -q`) with
# the first Python that can import pytest. The system python3 often has no
# pytest and may refuse `pip install` (PEP 668), so a project venv is tried
# first. Order: $PLUGIN_CI_PYTHON, .venv/bin/python, venv/bin/python, python3,
# python3.13, python3.12, python3.11, python3.10.
# Written for /bin/bash 3.2 (macOS) and current Linux bash.
set -euo pipefail

if [ ! -d tests ]; then
	echo "plugin-pytest: no tests/ directory; nothing to run."
	exit 0
fi

candidates=()
if [ -n "${PLUGIN_CI_PYTHON:-}" ]; then
	candidates+=("$PLUGIN_CI_PYTHON")
fi
candidates+=(.venv/bin/python venv/bin/python python3 python3.13 python3.12 python3.11 python3.10)

for candidate in "${candidates[@]}"; do
	case "$candidate" in
	*/*)
		if [ ! -x "$candidate" ]; then continue; fi
		;;
	*)
		if ! command -v "$candidate" >/dev/null 2>&1; then continue; fi
		;;
	esac
	if "$candidate" -c 'import pytest' >/dev/null 2>&1; then
		version="$("$candidate" -c 'import sys, pytest; print(sys.version.split()[0], "with pytest", pytest.__version__)')"
		echo "plugin-pytest: using ${candidate} (Python ${version})"
		exec "$candidate" -m pytest tests -q
	fi
	if [ "$candidate" = "${PLUGIN_CI_PYTHON:-}" ]; then
		echo "plugin-pytest: PLUGIN_CI_PYTHON=${PLUGIN_CI_PYTHON} cannot import pytest; trying the others."
	fi
done

cat >&2 <<'EOF'
plugin-pytest: no Python that can import pytest was found. Tried, in order:
  $PLUGIN_CI_PYTHON (when set), .venv/bin/python, venv/bin/python, python3,
  python3.13, python3.12, python3.11, python3.10.
Fix it with one of:
  python3 -m venv .venv && .venv/bin/python -m pip install pytest
  export PLUGIN_CI_PYTHON=/path/to/a/python/with/pytest
  SKIP=plugin-pytest git commit ...   (CI still runs the tests)
EOF
exit 1
