#!/usr/bin/python3
"""ROS Noetic camera snapshots for the isolated Python 3.12 Robot Client."""
import base64
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import threading
import time

import cv2
import numpy as np
import rospy
from sensor_msgs.msg import Image

ROOT = Path(__file__).resolve().parents[1]
CONFIG = json.loads((ROOT / 'config/piperx.json').read_text())
LOCK = threading.Lock()
FRAMES = {name: deque(maxlen=12) for name in CONFIG['camera_topics']}


def receive(msg, view):
    if msg.encoding not in ('rgb8', 'bgr8'):
        rospy.logwarn_throttle(10, 'Unsupported camera encoding: %s', msg.encoding)
        return
    pixels = np.frombuffer(msg.data, dtype=np.uint8).reshape(msg.height, msg.step)
    pixels = pixels[:, :msg.width * 3].reshape(msg.height, msg.width, 3)
    if msg.encoding == 'rgb8':
        pixels = pixels[:, :, ::-1]
    success, jpeg = cv2.imencode('.jpg', pixels, [cv2.IMWRITE_JPEG_QUALITY, 90])
    if success:
        frame = {'timestamp': msg.header.stamp.to_sec(),
                 'width': msg.width, 'height': msg.height,
                 'image': 'data:image/jpeg;base64,' + base64.b64encode(jpeg).decode()}
        with LOCK:
            FRAMES[view].append(frame)


def snapshot():
    with LOCK:
        missing = [key for key, frames in FRAMES.items() if not frames]
        if missing:
            raise ValueError('Missing camera frames: ' + ', '.join(missing))
        # Match all views to the newest frame available from the slowest camera.
        target = min(frames[-1]['timestamp'] for frames in FRAMES.values())
        result = {key: min(frames, key=lambda f: abs(f['timestamp'] - target))
                  for key, frames in FRAMES.items()}
    times = [frame['timestamp'] for frame in result.values()]
    if any(not 0 <= time.time() - stamp <= CONFIG['feedback_max_age_s'] for stamp in times):
        raise ValueError('Camera frames are stale')
    if max(times) - min(times) > CONFIG['sync_max_skew_s']:
        raise ValueError('Camera frames are not synchronized')
    return result


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != '/snapshot':
            self.send_error(404)
            return
        try:
            data, status = snapshot(), 200
        except ValueError as exc:
            data, status = {'error': str(exc)}, 503
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


if __name__ == '__main__':
    rospy.init_node('roboapi_piperx_cameras', disable_signals=True)
    subscribers = [rospy.Subscriber(topic, Image, receive, callback_args=view, queue_size=1)
                   for view, topic in CONFIG['camera_topics'].items()]
    server = ThreadingHTTPServer(('127.0.0.1', 8766), Handler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        rospy.signal_shutdown('Camera bridge stopped')
