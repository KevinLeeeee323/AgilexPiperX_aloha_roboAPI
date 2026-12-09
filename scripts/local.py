#!/usr/bin/env python3
"""Manage only processes owned by this local RoboAPI installation."""
import argparse
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
RUN = ROOT / 'run'
LOG = ROOT / 'logs'


def listening(port):
    with socket.socket() as sock:
        sock.settimeout(0.3)
        return sock.connect_ex(('127.0.0.1', port)) == 0


def identity(pid):
    try:
        return Path('/proc/' + str(pid) + '/stat').read_text().split(') ', 1)[1].split()[19]
    except OSError:
        return None


def managed(name):
    path = RUN / (name + '.json')
    if not path.exists():
        return None
    record = json.loads(path.read_text())
    return record if identity(record['pid']) == record['starttime'] else None


def launch(name, argv, port=None):
    if managed(name):
        print(name + ': already running (配置未重新加载)')
        return
    if port and listening(port):
        if name == 'roscore':
            print(name + ': using existing ROS Master')
            return
        raise SystemExit('端口已被其他进程占用: ' + str(port))
    with (LOG / (name + '.log')).open('ab') as log:
        proc = subprocess.Popen(argv, cwd=ROOT, stdin=subprocess.DEVNULL,
                                stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    (RUN / (name + '.json')).write_text(json.dumps({'pid': proc.pid, 'starttime': identity(proc.pid)}))
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise SystemExit(name + ' 启动失败，查看 logs/' + name + '.log')
        if not port or listening(port):
            print(name + ': started')
            return
        time.sleep(0.2)
    raise SystemExit(name + ' 启动超时，查看 logs/' + name + '.log')


def ros_nodes():
    try:
        nodes = subprocess.check_output(['bash', '-c', 'source scripts/ros_env.sh; rosnode list'],
                                        cwd=ROOT, timeout=5, text=True)
    except (subprocess.SubprocessError, OSError):
        raise SystemExit('无法读取 ROS 节点；查看日志。')
    return nodes.splitlines()


def check_arm_controllers(nodes):
    # These are the node names used by the installed Piper ROS launch files.
    # Do not start a second controller alongside their SDK/CAN connections.
    prefixes = ('piper_left', 'piper_right', 'piper_start_all_node', 'piper_ctrl_single_node')
    conflicts = [name for name in nodes if name.rsplit('/', 1)[-1].startswith(prefixes)]
    if conflicts:
        raise SystemExit('检测到旧 Piper ROS 节点: ' + ', '.join(conflicts)
                         + '。请先在原终端停止机械臂 ROS launch 和旧推理进程，再启动 RoboAPI；相机节点可保留。')


def configure_can():
    script = str(ROOT / 'scripts/configure_can.sh')
    result = subprocess.run(['bash', script, '--check'], cwd=ROOT, capture_output=True, text=True)
    if result.returncode == 0:
        print('CAN: already configured', flush=True)
        return
    if result.returncode != 1:
        raise SystemExit(result.stderr.strip() or '无法检查双臂 CAN 接口。')
    # Never reconfigure a bus while our own Robot Client is running.
    if managed('robot_client') or listening(8765):
        raise SystemExit('双臂 CAN 配置已改变，但 Robot Client 仍在运行。请先停止机器人及本地服务再重试。')
    print('CAN: configuring both arms (sudo may ask for your password)', flush=True)
    if subprocess.run(['sudo', '--', 'bash', script], cwd=ROOT).returncode:
        raise SystemExit('双臂 CAN 配置失败；未启动 RoboAPI 服务。')


def start():
    # Check for a legacy controller before any privileged bus configuration.
    if listening(11311):
        check_arm_controllers(ros_nodes())
    configure_can()
    launch('roscore', ['bash', '-c', 'source scripts/ros_env.sh; exec roscore'], 11311)
    nodes = ros_nodes()
    check_arm_controllers(nodes)
    camera_nodes = ['/camera_' + view + '/camera' for view in ('f', 'l', 'r')]
    existing = [name for name in camera_nodes if name in nodes]
    if not existing:
        launch('cameras', ['bash', '-c', 'source scripts/ros_env.sh; exec roslaunch astra_camera multi_camera.launch'])
    elif len(existing) != 3:
        raise SystemExit('只有部分相机节点在线；先检查原有 ROS 相机驱动。')
    else:
        print('cameras: using existing ROS camera nodes')
    launch('camera_bridge', ['bash', '-c', 'source scripts/ros_env.sh; exec /usr/bin/python3 adapters/camera_bridge.py'], 8766)
    launch('robot_client', [str(ROOT / '.venv/bin/python'), 'adapters/piperx_client.py'], 8765)
    launch('console', ['bash', 'scripts/console.sh'], 8080)
    print('控制台: http://127.0.0.1:8080/dual/run')
    print('修改密钥、模型或 piperx.json 后，请运行 ./roboapi.sh restart 使配置生效。')
    print('这里只启动服务，不自动使能机械臂。实际推理前仍需按原工位要求拔掉主臂航空插头。')


def stop():
    if managed('robot_client'):
        try:
            with urllib.request.urlopen('http://127.0.0.1:8765/v1/info', timeout=3) as response:
                info = json.load(response)
            if info['control_state'] != 'stopped' or info.get('motor_control_acquired'):
                raise SystemExit('先在控制台点击停止机器人，确认折叠并解除控制后再停止服务。')
        except OSError:
            raise SystemExit('无法确认机器人停止状态；保留服务，请先检查 Robot Client。')
    for name in ('console', 'robot_client', 'camera_bridge', 'cameras', 'roscore'):
        record = managed(name)
        if record:
            os.killpg(record['pid'], signal.SIGTERM)
            print(name + ': stopped')
        (RUN / (name + '.json')).unlink(missing_ok=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['start', 'stop', 'status', 'restart'])
    args = parser.parse_args()
    if args.command in ('start', 'restart') and os.geteuid() == 0:
        raise SystemExit('请以普通用户运行 ./roboapi.sh ' + args.command + '；仅 CAN 配置步骤会调用 sudo。')
    RUN.mkdir(exist_ok=True)
    LOG.mkdir(exist_ok=True)
    if args.command in ('stop', 'restart'):
        stop()
        if args.command == 'restart':
            time.sleep(1)
    if args.command in ('start', 'restart'):
        start()
    if args.command == 'status':
        for port in (11311, 8766, 8765, 8080, 8081):
            print(str(port) + ': ' + ('listening' if listening(port) else 'not listening'))
