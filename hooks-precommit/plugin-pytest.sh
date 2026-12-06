#!/usr/bin/env bash
# pre-commit hook: run the plugin's pytest suite (`-m pytest tests`, followed
# by the hook's `args:`) with the first Python that can import pytest. The
# system python3 often has no pytest and may refuse `pip install` (PEP 668),
# so explicit choices and project venvs are tried first. Order:
#   1. $PLUGIN_CI_PYTHON
#   2. .plugin-ci-python at the repo root: one line holding the path of a
#      Python executable (absolute, `~/...`, or relative to the repo root)
#   3. .venv/bin/python, venv/bin/python
#   4. python3, python3.13, python3.12, python3.11, python3.10 on PATH
# Written for /bin/bash 3.2 (macOS) and current Linux bash.
set -euo pipefail

config_file=".plugin-ci-python"

if [ ! -d tests ]; then
	echo "plugin-pytest: no tests/ directory; nothing to run."
	exit 0
fi

candidates=()
if [ -n "${PLUGIN_CI_PYTHON:-}" ]; then
	candidates+=("$PLUGIN_CI_PYTHON")
fi

from_file=""
if [ -e "$config_file" ] || [ -L "$config_file" ]; then
	if [ ! -f "$config_file" ]; then
		echo "plugin-pytest: ${config_file} is not a regular file." >&2
		exit 1
	fi
	# wc -l counts newline characters: one trailing newline is fine, a
	# second line is not.
	newlines="$(wc -l <"$config_file" | tr -d '[:space:]')"
	from_file="$(cat "$config_file")"
	if [ "$newlines" -gt 1 ] || [ -z "$from_file" ]; then
		echo "plugin-pytest: ${config_file} must hold exactly one line, the path of a Python with pytest." >&2
		exit 1
	fi
	case "$from_file" in
	\~/*) from_file="${HOME}/${from_file#\~/}" ;;
	esac
	if [ ! -f "$from_file" ] || [ ! -x "$from_file" ]; then
		echo "plugin-pytest: ${config_file} names ${from_file}, which is not an executable file." >&2
		exit 1
	fi
	candidates+=("$from_file")
fi

candidates+=(.venv/bin/python venv/bin/python python3 python3.13 python3.12 python3.11 python3.10)

for candidate in "${candidates[@]}"; do
	case "$candidate" in
	*/*)
		if [ ! -x "$candidate" ]; then
			if [ "$candidate" = "${PLUGIN_CI_PYTHON:-}" ]; then
				echo "plugin-pytest: PLUGIN_CI_PYTHON=${PLUGIN_CI_PYTHON} is not executable; trying the others."
			fi
			continue
		fi
		;;
	*)
		if ! command -v "$candidate" >/dev/null 2>&1; then
			if [ "$candidate" = "${PLUGIN_CI_PYTHON:-}" ]; then
				echo "plugin-pytest: PLUGIN_CI_PYTHON=${PLUGIN_CI_PYTHON} is not on PATH; trying the others."
			fi
			continue
		fi
		;;
	esac
	if "$candidate" -c 'import pytest' >/dev/null 2>&1; then
		version="$("$candidate" -c 'import sys, pytest; print(sys.version.split()[0], "with pytest", pytest.__version__)')"
		echo "plugin-pytest: using ${candidate} (Python ${version})"
		exec "$candidate" -m pytest tests "$@"
	fi
	if [ "$candidate" = "${PLUGIN_CI_PYTHON:-}" ]; then
		echo "plugin-pytest: PLUGIN_CI_PYTHON=${PLUGIN_CI_PYTHON} cannot import pytest; trying the others."
	elif [ -n "$from_file" ] && [ "$candidate" = "$from_file" ]; then
		echo "plugin-pytest: ${from_file} (from ${config_file}) cannot import pytest; trying the others."
	fi
done

cat >&2 <<'EOF'
plugin-pytest: no Python that can import pytest was found. Tried, in order:
  $PLUGIN_CI_PYTHON (when set), the path in .plugin-ci-python (when present),
  .venv/bin/python, venv/bin/python, python3, python3.13, python3.12,
  python3.11, python3.10.
Fix it with one of:
  export PLUGIN_CI_PYTHON=/path/to/a/python/with/pytest
  echo /path/to/a/python/with/pytest > .plugin-ci-python   (one line; keep it out of git)
  python3 -m venv .venv && .venv/bin/python -m pip install pytest
  SKIP=plugin-pytest git commit ...   (CI still runs the tests)
A venv outside the checkout (PLUGIN_CI_PYTHON or .plugin-ci-python) keeps
tests that walk the repo tree from finding the venv's files.
EOF
exit 1
