#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
source config/platform.env
args=(dual-console --robot-client http://127.0.0.1:8765
  --base-url "$PLATFORM_BASE_URL" --model "${PLATFORM_MODEL:-UNCONFIGURED}"
  --token-file "$PWD/config/dual-model.key" --data-dir "$PWD/data/dual"
  --port 8080 --policy-port 8081)
[[ -z ${PLATFORM_ROBOT:-} ]] || args+=(--robot "$PLATFORM_ROBOT")
exec .venv/bin/roboapi "${args[@]}"
