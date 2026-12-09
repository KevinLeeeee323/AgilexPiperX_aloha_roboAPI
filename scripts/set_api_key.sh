#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
umask 077
read -r -s -p 'Pokebot API Key: ' roboapi_key
printf '\n'
[[ -n $roboapi_key ]] || { echo 'API Key 不能为空' >&2; exit 1; }
printf '%s\n' "$roboapi_key" > config/dual-model.key
unset roboapi_key
chmod 600 config/dual-model.key
echo '已保存密钥。运行 .venv/bin/python scripts/list_models.py 查询模型和本体。'
