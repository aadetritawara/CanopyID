#!/usr/bin/env bash
# Run from any directory with the Python test environment activated.
set -euo pipefail
cd "$(dirname "$0")/.."
project="canopy-test-$$"
files=(-f docker-compose.yml)
if [ "${1:-}" = production ]; then files+=(-f compose.prod.yml); fi
files+=(-f compose.test.yml)
stack() {
  docker compose -p "$project" --env-file tests/test.env "${files[@]}" "$@"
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
  production)
    # The images and settings that get deployed, including the browser test.
    stack up -d --build --wait nginx worker
    python3 -m pytest tests/smoke_test.py tests/browser_test.py -m smoke -v
    ;;
  *) echo "Usage: bash tests/run.sh [integration|smoke|production]" >&2; exit 2 ;;
esac
