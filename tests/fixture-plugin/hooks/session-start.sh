#!/bin/bash
# Harmless fixture hook: reads and discards stdin, prints nothing, exits 0.
# Written for /bin/bash 3.2 (macOS) and current Linux bash.
set -u

cat >/dev/null
exit 0
