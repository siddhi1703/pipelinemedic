#!/bin/sh
set -eu
PROJECT_ROOT=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
cd "$PROJECT_ROOT"
# Make the bundled DuckDB (if present) importable without installation.
export PYTHONPATH="$PROJECT_ROOT/.deps${PYTHONPATH:+:$PYTHONPATH}"

# Pick the first interpreter that can import duckdb: $PIPELINEMEDIC_PYTHON, the
# project's .venv, or a python3 on PATH (the bundled .deps copy, if present, is on
# PYTHONPATH).
RUNTIME_PYTHON=""
for cand in "${PIPELINEMEDIC_PYTHON:-}" "$PROJECT_ROOT/.venv/bin/python" python3.12 python3 python3.11; do
    [ -n "$cand" ] || continue
    if command -v "$cand" >/dev/null 2>&1 || [ -x "$cand" ]; then
        if "$cand" -c "import duckdb" >/dev/null 2>&1; then
            RUNTIME_PYTHON="$cand"
            break
        fi
    fi
done

if [ -z "$RUNTIME_PYTHON" ]; then
    echo "run_local.sh: no Python with duckdb found." >&2
    echo "  Fix: python3 -m venv .venv && .venv/bin/pip install -r requirements.txt" >&2
    RUNTIME_PYTHON="${PIPELINEMEDIC_PYTHON:-python3}"
fi

exec "$RUNTIME_PYTHON" -m pipelinemedic "$@"
