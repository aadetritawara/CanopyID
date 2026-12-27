#!/usr/bin/env bash
# Run from any directory with the Python test environment activated.
set -euo pipefail
cd "$(dirname "$0")/.."
project="canopy-test-$$"
stack() {
  docker compose -p "$project" --env-file tests/test.env \
    -f docker-compose.yml -f compose.test.yml "$@"
}
cleanup() {
  if [ "$?" -ne 0 ]; then stack logs --tail 60 --no-color || true; fi
  stack down -v --rmi local
}
trap cleanup EXIT
case "${1:-integration}" in
  integration)
    # No live worker: these tests drive process_job and inspect the queue directly.
    stack up -d --wait db redis
    python3 -m pytest -v
    ;;
  smoke)
    stack up -d --build --wait nginx worker
    python3 -m pytest tests/smoke_test.py -m smoke -v
    ;;
  *) echo "Usage: bash tests/run.sh [integration|smoke]" >&2; exit 2 ;;
esac
