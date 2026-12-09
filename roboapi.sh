#!/usr/bin/env bash
set -euo pipefail
base=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
if (( $# == 0 )); then set -- status; fi
exec "$base/.venv/bin/python" "$base/scripts/local.py" "$@"
