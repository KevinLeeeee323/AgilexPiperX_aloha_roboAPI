#!/usr/bin/env python3
"""PiperX Robot Client. No motor commands until explicitly configured and started."""
import argparse
import base64
import copy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import threading
import time

import httpx
import numpy as np
from scipy.spatial.transform import Rotation

ROOT = Path(__file__).resolve().parents[1]
SIDES = ('left', 'right')


def pose_to_row(raw, grip, maximum):
    values = np.asarray(raw, dtype=float)
    if values.shape != (6,) or not np.isfinite(values).all():
        raise ValueError('Invalid Piper pose feedback')
    matrix = Rotation.from_euler('xyz', values[3:] / 1000, degrees=True).as_matrix()
    return np.r_[values[:3] / 1e6, matrix[:, 0], matrix[:, 1], np.clip(grip / 1e6 / maximum, 0, 1)]


def row_to_raw(row):
    row = np.asarray(row, dtype=float)
    if row.shape != (9,) or not np.isfinite(row).all():
        raise ValueError('Expected nine finite flange coordinates')
    x, y = row[3:6], row[6:9]
    if abs(np.linalg.norm(x) - 1) > 1e-3 or abs(np.linalg.norm(y) - 1) > 1e-3 or abs(x @ y) > 1e-3:
        raise ValueError('rot6d columns must be orthonormal')
    matrix = np.column_stack((x, y, np.cross(x, y)))
    angles = Rotation.from_matrix(matrix).as_euler('xyz', degrees=True)
    return np.rint(np.r_[row[:3] * 1e6, angles * 1000]).astype(int).tolist()


def validate_actions(body, state, config):
    arrays = {}
    for side in SIDES:
        for kind, columns in (('arm', 9), ('gripper', 1)):
            name = side + '_' + kind
            a = np.asarray(body.get(name), dtype=float)
            if a.ndim != 2 or a.shape[1] != columns or not 1 <= len(a) <= 600 or not np.isfinite(a).all():
                raise ValueError('Invalid action shape or values: ' + name)
            if kind == 'gripper' and np.any((a < 0) | (a > 1)):
                raise ValueError('Gripper openness must be in [0, 1]')
            arrays[name] = a
    if len({len(a) for a in arrays.values()}) != 1:
        raise ValueError('All four action arrays must have the same length')
    for i, side in enumerate(SIDES):
        previous = np.asarray(state[i * 10:i * 10 + 9])
        for row in arrays[side + '_arm']:
            row_to_raw(row)
            if np.linalg.norm(row[:3] - previous[:3]) > config['max_step_m']:
                raise ValueError('Cartesian target step is too large: ' + side)
            r0 = np.column_stack((previous[3:6], previous[6:9], np.cross(previous[3:6], previous[6:9])))
            r1 = np.column_stack((row[3:6], row[6:9], np.cross(row[3:6], row[6:9])))
            if Rotation.from_matrix(r0.T @ r1).magnitude() > config['max_step_rad']:
                raise ValueError('Orientation target step is too large: ' + side)
            previous = row
    return arrays


class PiperClient:
    def __init__(self, path):
        self.config = json.loads(Path(path).read_text())
        self.arms = {}
        self.started = False
        self.owned = False
        self.stopping = False
        self.cancel = threading.Event()
        self.slot = threading.Lock()
        self.connection_lock = threading.Lock()
        self.http = httpx.Client(timeout=2, trust_env=False)

    def connect(self):
        from piper_sdk import C_PiperInterface_V2
        with self.connection_lock:
            for side in SIDES:
                if side not in self.arms:
                    name = self.config['can'][side]
                    if not (Path('/sys/class/net') / name).exists():
                        raise ValueError('Missing CAN interface ' + name + '; run scripts/configure_can.sh')
                    arm = C_PiperInterface_V2(can_name=name, dh_is_offset=self.config['dh_is_offset'])
                    arm.ConnectPort(piper_init=False)
                    self.arms[side] = arm

    def feedback(self):
        self.connect()
        rows, joints, timestamps = [], {}, []
        for side in SIDES:
            arm = self.arms[side]
            pose = copy.deepcopy(arm.GetArmEndPoseMsgs())
            joint = copy.deepcopy(arm.GetArmJointMsgs())
            grip = copy.deepcopy(arm.GetArmGripperMsgs())
            status = copy.deepcopy(arm.GetArmStatus())
            low = copy.deepcopy(arm.GetArmLowSpdInfoMsgs())
            stamps = [pose.time_stamp, joint.time_stamp, grip.time_stamp, status.time_stamp, low.time_stamp]
            if any(not 0 <= time.time() - t <= self.config['feedback_max_age_s'] for t in stamps):
                raise ValueError('Fresh feedback unavailable: ' + side)
            if status.arm_status.err_code:
                raise ValueError('Piper reports error on ' + side + ': ' + str(status.arm_status.err_code))
            raw = [getattr(pose.end_pose, key) for key in ('X_axis', 'Y_axis', 'Z_axis', 'RX_axis', 'RY_axis', 'RZ_axis')]
            rows.extend(pose_to_row(raw, grip.gripper_state.grippers_angle, self.config['gripper_max_m']))
            joints[side] = [getattr(joint.joint_state, 'joint_' + str(i)) / 1000 for i in range(1, 7)]
            timestamps.extend(stamps)
        if max(timestamps) - min(timestamps) > self.config['sync_max_skew_s']:
            raise ValueError('Arm feedback is not synchronized')
        return {'state_eepose': [float(x) for x in rows], 'joints_deg': joints, 'timestamps': timestamps}

    def cameras(self):
        response = self.http.get(self.config['camera_bridge'] + '/snapshot')
        response.raise_for_status()
        return response.json()

    def observation(self):
        if not self.started:
            raise ValueError('Robot is stopped; use /diagnostics for installation checks')
        state = self.feedback()
        cameras = self.cameras()
        stamps = state['timestamps'] + [frame['timestamp'] for frame in cameras.values()]
        if max(stamps) - min(stamps) > self.config['sync_max_skew_s']:
            raise ValueError('Camera and arm feedback are not synchronized')
        return {'state_eepose': state['state_eepose'],
                **{'camera_' + view: frame['image'] for view, frame in cameras.items()}}

    def motion_ready(self):
        if not self.config['motion_enabled']:
            raise ValueError('Motion is disabled in config/piperx.json')
        if not self.config['flange_frame_verified']:
            raise ValueError('Verify the native flange frame before enabling motion')
        for name in ('home_joints_deg', 'folded_joints_deg'):
            value = self.config[name]
            if not isinstance(value, dict) or set(value) != set(SIDES):
                raise ValueError('Teach ' + name + ' using scripts/teach_pose.py')
            for side in SIDES:
                q = np.asarray(value[side], dtype=float)
                if q.shape != (6,) or not np.isfinite(q).all():
                    raise ValueError('Invalid taught pose: ' + name)

    def enabled(self, expected):
        for arm in self.arms.values():
            low = arm.GetArmLowSpdInfoMsgs()
            if not 0 <= time.time() - low.time_stamp <= self.config['feedback_max_age_s']:
                return False
            flags = [getattr(low, 'motor_' + str(i)).foc_status.driver_enable_status for i in range(1, 7)]
            if any(flag != expected for flag in flags):
                return False
        return True

    def set_enabled(self, enable):
        deadline = time.monotonic() + 5
        while True:
            for arm in self.arms.values():
                (arm.EnableArm if enable else arm.DisableArm)(7)
            time.sleep(0.05)
            if self.enabled(enable):
                if not enable:
                    self.disable_grippers()
                return
            if self.cancel.is_set() and enable:
                raise ValueError('Startup interrupted')
            if time.monotonic() > deadline:
                raise ValueError('Motor enable feedback timed out')

    def disable_grippers(self):
        deadline = time.monotonic() + 3
        while True:
            for arm in self.arms.values():
                # 0x00 releases the gripper drive; it is not a close command.
                arm.GripperCtrl(0, self.config['gripper_effort_raw'], 0x00, 0)
            time.sleep(0.05)
            samples = [arm.GetArmGripperMsgs() for arm in self.arms.values()]
            if all(0 <= time.time() - msg.time_stamp <= self.config['feedback_max_age_s']
                   and not msg.gripper_state.foc_status.driver_enable_status for msg in samples):
                return
            if time.monotonic() > deadline:
                raise ValueError('Gripper disable feedback timed out')

    def hold(self):
        # A communication fault must not turn into a return-to-home movement.
        state = self.feedback()
        for side, arm in self.arms.items():
            arm.MotionCtrl_2(0x01, 0x01, self.config['speed_percent'])
            arm.JointCtrl(*np.rint(np.asarray(state['joints_deg'][side]) * 1000).astype(int).tolist())

    def joint_pose(self, target, interruptible=True):
        deadline = time.monotonic() + 20
        initial = self.feedback()['joints_deg']
        seconds = max(1, max(np.max(np.abs(np.asarray(target[s]) - initial[s])) for s in SIDES) / 8)
        begin = time.monotonic()
        while True:
            if interruptible and self.cancel.is_set():
                self.hold()
                return False
            fraction = min(1, (time.monotonic() - begin) / seconds)
            blend = fraction * fraction * (3 - 2 * fraction)
            for side, arm in self.arms.items():
                q = np.asarray(initial[side]) + blend * (np.asarray(target[side]) - initial[side])
                arm.MotionCtrl_2(0x01, 0x01, self.config['speed_percent'])
                arm.JointCtrl(*np.rint(q * 1000).astype(int).tolist())
            feedback = self.feedback()['joints_deg']
            if fraction == 1 and all(np.max(np.abs(np.asarray(feedback[s]) - target[s])) < 1 for s in SIDES):
                return True
            if time.monotonic() > deadline:
                self.hold()
                raise ValueError('Taught pose was not reached in time')
            time.sleep(1 / self.config['action_hz'])

    def start(self):
        if self.started:
            return {'status': 'completed'}
        self.feedback()
        self.cameras()
        self.owned = True
        self.set_enabled(True)
        if not self.joint_pose(self.config['home_joints_deg']):
            return {'status': 'interrupted'}
        self.started = True
        return {'status': 'completed'}

    def actions(self, arrays):
        count = 0
        deadline = time.monotonic()
        previous = np.asarray(self.feedback()['state_eepose']).reshape(2, 10)
        for index in range(len(arrays['left_arm'])):
            if self.cancel.is_set():
                self.hold()
                return {'status': 'interrupted', 'executed_steps': count}
            current = np.asarray(self.feedback()['state_eepose']).reshape(2, 10)
            if np.max(np.linalg.norm(current[:, :3] - previous[:, :3], axis=1)) > self.config['max_tracking_error_m']:
                self.hold()
                return {'error': 'Cartesian tracking error exceeded limit', 'executed_steps': count}
            for i, side in enumerate(SIDES):
                arm = self.arms[side]
                row = arrays[side + '_arm'][index]
                arm.MotionCtrl_2(0x01, 0x00, self.config['speed_percent'])
                arm.EndPoseCtrl(*row_to_raw(row))
                grip = arrays[side + '_gripper'][index, 0]
                arm.GripperCtrl(round(grip * self.config['gripper_max_m'] * 1e6), self.config['gripper_effort_raw'], 0x01, 0)
                previous[i, :9] = row
            count += 1
            deadline += 1 / self.config['action_hz']
            self.cancel.wait(max(0, deadline - time.monotonic()))
        return {'status': 'completed', 'executed_steps': count}


class Handler(BaseHTTPRequestHandler):
    def write_json(self, body, status=200, admitted=False):
        data = json.dumps(body, allow_nan=False).encode()
        if not admitted:
            self.send_response(status)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
        self.wfile.write(data)

    @property
    def robot(self):
        return self.server.robot

    def do_GET(self):
        try:
            if self.path == '/v1/info':
                self.write_json({'calibration_id': self.robot.config['calibration_id'],
                                 'control_state': 'started' if self.robot.started or self.robot.owned else 'stopped',
                                 'motor_control_acquired': self.robot.owned,
                                 'motion_enabled': self.robot.config['motion_enabled']})
            elif self.path == '/v1/observation':
                self.write_json(self.robot.observation())
            elif self.path == '/diagnostics':
                self.write_json(self.robot.feedback())
            else:
                self.send_error(404)
        except Exception as exc:
            self.write_json({'error': str(exc)}, 409 if not self.robot.started and self.path == '/v1/observation' else 503)

    def do_POST(self):
        robot = self.robot
        if self.headers.get('Origin'):
            self.write_json({'error': 'Browser origins are not accepted'}, 403)
            return
        if self.headers.get_content_type() != 'application/json':
            self.write_json({'error': 'Expected application/json'}, 415)
            return
        admitted = acquired = stopping = False
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= 32 * 1024 * 1024:
                self.write_json({'error': 'Invalid request size'}, 413)
                return
            body = json.loads(self.rfile.read(size))
            if self.path not in ('/v1/start', '/v1/home', '/v1/actions', '/v1/stop'):
                self.send_error(404)
                return
            if self.path == '/v1/stop':
                if robot.stopping:
                    raise ValueError('Stop is already in progress')
                robot.stopping = stopping = True
                robot.cancel.set()
                acquired = robot.slot.acquire(timeout=5)
            else:
                if robot.stopping:
                    raise ValueError('Stop is in progress')
                acquired = robot.slot.acquire(blocking=False)
            if not acquired:
                raise ValueError('Another motion operation is active')
            arrays = None
            if self.path != '/v1/stop':
                robot.motion_ready()
                if self.path != '/v1/start' and not robot.started:
                    raise ValueError('Robot is stopped')
                robot.feedback()
                if self.path == '/v1/actions':
                    arrays = validate_actions(body, robot.feedback()['state_eepose'], robot.config)
                robot.cancel.clear()
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Connection', 'close')
            self.end_headers()
            self.wfile.flush()
            self.close_connection = admitted = True
            if self.path == '/v1/start':
                result = robot.start()
            elif self.path == '/v1/home':
                result = {'status': 'completed' if robot.joint_pose(robot.config['home_joints_deg']) else 'interrupted'}
            elif self.path == '/v1/actions':
                result = robot.actions(arrays)
            else:
                if robot.owned:
                    robot.joint_pose(robot.config['folded_joints_deg'], interruptible=False)
                    robot.set_enabled(False)
                    robot.owned = False
                robot.started = False
                result = {'status': 'stopped'}
            self.write_json(result, admitted=True)
        except Exception as exc:
            if admitted:
                try:
                    if robot.owned:
                        robot.hold()
                except Exception:
                    pass
            self.write_json({'error': str(exc)}, 409, admitted=admitted)
        finally:
            if acquired:
                robot.slot.release()
            if stopping:
                robot.stopping = False

    def log_message(self, *_):
        pass


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--config', default=str(ROOT / 'config/piperx.json'))
    parser.add_argument('--port', type=int, default=8765)
    args = parser.parse_args()
    server = ThreadingHTTPServer(('127.0.0.1', args.port), Handler)
    server.robot = PiperClient(args.config)
    print('PiperX Robot Client: http://127.0.0.1:' + str(args.port), flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        server.robot.http.close()
