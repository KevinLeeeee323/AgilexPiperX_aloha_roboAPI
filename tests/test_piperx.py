import copy
import json
from pathlib import Path
import time
from types import SimpleNamespace as NS
import unittest

import numpy as np

from adapters.piperx_client import PiperClient, pose_to_row, row_to_raw, validate_actions

ROOT = Path(__file__).resolve().parents[1]


class ConversionTests(unittest.TestCase):
    def setUp(self):
        self.config = json.loads((ROOT / 'config/piperx.json').read_text())
        self.row = [0.2, 0, 0.3, 1, 0, 0, 0, 1, 0]
        self.state = (self.row + [0.5]) * 2
        self.actions = {s + '_' + k: [self.row.copy()] if k == 'arm' else [[0.5]]
                        for s in ('left', 'right') for k in ('arm', 'gripper')}

    def test_vendor_units_and_rot6d_column_order(self):
        row = pose_to_row([200000, -100000, 300000, 0, 0, 90000], 40000, 0.08)
        np.testing.assert_allclose(row, [0.2, -0.1, 0.3, 0, 1, 0, -1, 0, 0, 0.5], atol=1e-12)
        np.testing.assert_array_equal(row_to_raw(row[:9]), [200000, -100000, 300000, 0, 0, 90000])

    def test_nontrivial_orientation_round_trip(self):
        raw = [50682, -1790, 171572, 148504, 72223, 145218]
        np.testing.assert_array_equal(row_to_raw(pose_to_row(raw, 0, 0.08)[:9]), raw)

    def test_synchronized_action_dimensions(self):
        validate_actions(self.actions, self.state, self.config)
        self.actions['left_arm'].append(self.row)
        with self.assertRaises(ValueError):
            validate_actions(self.actions, self.state, self.config)

    def test_reject_bad_rotation_and_nan(self):
        for invalid in ([0.2, 0, 0.3, 1, 0, 0, 1, 0, 0], [float('nan')] * 9):
            with self.assertRaises(ValueError):
                row_to_raw(invalid)

    def test_reject_large_first_step_and_gripper_out_of_range(self):
        self.actions['left_arm'][0][0] = 0.5
        with self.assertRaises(ValueError):
            validate_actions(self.actions, self.state, self.config)
        self.actions['left_arm'][0] = self.row.copy()
        self.actions['right_gripper'][0] = [1.1]
        with self.assertRaises(ValueError):
            validate_actions(self.actions, self.state, self.config)

    def test_default_motion_gate(self):
        robot = PiperClient(ROOT / 'config/piperx.json')
        robot.config['motion_enabled'] = False
        with self.assertRaisesRegex(ValueError, 'disabled'):
            robot.motion_ready()
        robot.config['motion_enabled'] = True
        robot.config['flange_frame_verified'] = False
        with self.assertRaisesRegex(ValueError, 'flange'):
            robot.motion_ready()
        robot.http.close()

    def test_stopped_observation_does_not_connect_or_move(self):
        robot = PiperClient(ROOT / 'config/piperx.json')
        robot.connect = lambda: self.fail('Stopped observation attempted a hardware connection')
        with self.assertRaisesRegex(ValueError, 'stopped'):
            robot.observation()
        robot.http.close()

    def test_stale_feedback_is_not_used_as_a_real_pose(self):
        robot = PiperClient(ROOT / 'config/piperx.json')
        robot.connect = lambda: None
        old = NS(time_stamp=time.time() - 10)
        fake = NS(**{name: lambda: old for name in ('GetArmEndPoseMsgs', 'GetArmJointMsgs',
                  'GetArmGripperMsgs', 'GetArmStatus', 'GetArmLowSpdInfoMsgs')})
        robot.arms = {'left': fake, 'right': fake}
        with self.assertRaisesRegex(ValueError, 'Fresh feedback'):
            robot.feedback()
        robot.http.close()


if __name__ == '__main__':
    unittest.main()
