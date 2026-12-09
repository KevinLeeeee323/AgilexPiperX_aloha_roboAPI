#!/usr/bin/env python3
"""Save a manually positioned pose from measured feedback; sends no motion."""
import argparse
import json
from pathlib import Path
import httpx

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('pose', choices=['home', 'folded'])
args = parser.parse_args()
root = Path(__file__).resolve().parents[1]
path = root / 'config/piperx.json'
with httpx.Client(trust_env=False, timeout=5) as client:
    info = client.get('http://127.0.0.1:8765/v1/info').raise_for_status().json()
    if info['control_state'] != 'stopped' or info.get('motor_control_acquired'):
        raise SystemExit('先停止 RoboAPI 机器人，再用原生示教摆位。')
    measured = client.get('http://127.0.0.1:8765/diagnostics').raise_for_status().json()
config = json.loads(path.read_text())
if config['motion_enabled']:
    raise SystemExit('先将 motion_enabled 改为 false，再记录示教位置。')
config[args.pose + '_joints_deg'] = measured['joints_deg']
path.write_text(json.dumps(config, indent=2) + '\n')
print('已记录实测 ' + args.pose + ' 关节位置；未发送运动命令。重启服务后生效。')
