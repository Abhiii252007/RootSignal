#!/bin/sh
set -eu

# Explicit CLI commands are useful for migrations, seeding and analysis jobs.
if [ "$#" -eq 0 ]; then
    set -- serve
fi
if [ "$1" != serve ]; then
    exec python -m backend.app "$@"
fi

# Bind the web process to the platform-provided port on every interface.
export HOST=0.0.0.0
export PORT="${PORT:-8080}"

case "${SEED_ON_STARTUP:-0}" in
    0|1) ;;
    *) echo 'SEED_ON_STARTUP must be 0 or 1.' >&2; exit 2 ;;
esac

python -m backend.app migrate
if [ "${SEED_ON_STARTUP:-0}" = 1 ]; then
    python -m backend.app seed
fi
exec python -m backend.app "$@"
