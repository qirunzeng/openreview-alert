#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
    python3 -m venv .venv
fi
if ! .venv/bin/python -c 'import openreview' >/dev/null 2>&1; then
    .venv/bin/python -m pip install -r requirements.txt
fi
if [ "$#" -eq 0 ] && [ -f watch.local ]; then
    while IFS= read -r arg || [ -n "$arg" ]; do
        if [ -n "$arg" ]; then set -- "$@" "$arg"; fi
    done < watch.local
fi
if [ "$(uname -s)" = "Darwin" ]; then
    exec caffeinate -i .venv/bin/python watch_decision.py "$@"
else
    exec .venv/bin/python watch_decision.py "$@"
fi
