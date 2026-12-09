#!/usr/bin/env python3
"""Discover models and robot IDs without inference or hardware motion."""
import json
from pathlib import Path
import subprocess
from urllib.parse import quote
import httpx

root = Path(__file__).resolve().parents[1]
token = (root / 'config/dual-model.key').read_text().strip()
if not token:
    raise SystemExit('API Key 留空；先运行 bash scripts/set_api_key.sh')
base = subprocess.check_output(['bash', '-c', 'source "$1"; printf "%s" "$PLATFORM_BASE_URL"',
                                'bash', str(root / 'config/platform.env')], text=True)
with httpx.Client(headers={'Authorization': 'Bearer ' + token}, timeout=30) as client:
    response = client.get(base.rstrip('/') + '/models')
    if response.is_error:
        raise SystemExit('列出模型失败，HTTP ' + str(response.status_code))
    results = []
    for model in response.json().get('data', []):
        model_id = model['id']
        robots = client.get(base.rstrip('/') + '/models/' + quote(model_id, safe='') + '/robots')
        results.append({'model': model_id, 'robots_http_status': robots.status_code,
                        'robots': robots.json().get('data', []) if robots.is_success else []})
print(json.dumps(results, ensure_ascii=False, indent=2))
print('将模型 ID 和对应本体 ID 填入 config/platform.env，然后重启本地服务。')
