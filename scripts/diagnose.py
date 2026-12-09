#!/usr/bin/env python3
"""Read-only local installation check. Never starts robot control or inference."""
import base64
import json
from pathlib import Path
import time
import httpx

root = Path(__file__).resolve().parents[1]
report = {'checked_at': time.time(), 'robot_motion_tested': False, 'cloud_tested': False}
with httpx.Client(trust_env=False, timeout=5) as client:
    for name, url in {
        'robot_info': 'http://127.0.0.1:8765/v1/info',
        'feedback': 'http://127.0.0.1:8765/diagnostics',
        'policy_config': 'http://127.0.0.1:8080/api/policy/config',
    }.items():
        for attempt in range(4):
            response = client.get(url)
            if response.status_code == 200:
                break
            time.sleep(0.3)
        report[name] = {'http_status': response.status_code, **response.json()}
    response = client.get('http://127.0.0.1:8766/snapshot')
    report['cameras'] = {'http_status': response.status_code}
    if response.status_code == 200:
        for view, frame in response.json().items():
            image_path = root / 'data' / (view + '.jpg')
            image_path.write_bytes(base64.b64decode(frame['image'].split(',', 1)[1]))
            report['cameras'][view] = {key: frame[key] for key in ('width', 'height', 'timestamp')}
            report['cameras'][view]['saved_image'] = str(image_path)
    else:
        report['cameras']['error'] = response.text
    response = client.get('http://127.0.0.1:8080/dual/run')
    report['console_http_status'] = response.status_code
(root / 'data/diagnostics.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
print(json.dumps(report, ensure_ascii=False, indent=2))
if any(report[key]['http_status'] != 200 for key in ('robot_info', 'feedback', 'policy_config', 'cameras')):
    raise SystemExit(1)
