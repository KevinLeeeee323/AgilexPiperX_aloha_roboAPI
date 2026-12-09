"""Verify one-command startup without touching live services or CAN devices."""
import subprocess
import unittest
from unittest.mock import patch

from scripts import local


class StartupTests(unittest.TestCase):
    def test_configured_can_does_not_request_sudo(self):
        with patch.object(local.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0)) as run:
            local.configure_can()
        self.assertEqual(run.call_count, 1)
        self.assertIn('--check', run.call_args.args[0])

    def test_missing_hardware_does_not_request_sudo(self):
        result = subprocess.CompletedProcess([], 2, stderr='Missing arm CAN USB port')
        with patch.object(local.subprocess, 'run', return_value=result) as run:
            with self.assertRaisesRegex(SystemExit, 'Missing arm CAN'):
                local.configure_can()
        self.assertEqual(run.call_count, 1)

    def test_changed_can_is_not_reset_under_a_running_robot_client(self):
        result = subprocess.CompletedProcess([], 1)
        with patch.object(local.subprocess, 'run', return_value=result) as run, \
                patch.object(local, 'managed', return_value={'pid': 123}):
            with self.assertRaisesRegex(SystemExit, 'Robot Client'):
                local.configure_can()
        self.assertEqual(run.call_count, 1)

    def test_can_configuration_failure_prevents_service_launch(self):
        failure = subprocess.CompletedProcess([], 1)
        with patch.object(local, 'listening', return_value=False), \
                patch.object(local, 'managed', return_value=None), \
                patch.object(local.subprocess, 'run', side_effect=[failure, failure]) as run, \
                patch.object(local, 'launch') as launch:
            with self.assertRaisesRegex(SystemExit, 'CAN 配置失败'):
                local.start()
        self.assertEqual(run.call_args.args[0][:3], ['sudo', '--', 'bash'])
        launch.assert_not_called()

    def test_legacy_controller_blocks_start_before_can_configuration(self):
        with patch.object(local, 'listening', return_value=True), \
                patch.object(local, 'ros_nodes', return_value=['/camera_f/camera', '/piper_left_123']), \
                patch.object(local, 'configure_can') as configure, \
                patch.object(local, 'launch') as launch:
            with self.assertRaisesRegex(SystemExit, '旧 Piper ROS 节点'):
                local.start()
        configure.assert_not_called()
        launch.assert_not_called()

    def test_cold_start_includes_cameras_but_no_legacy_arm_or_openpi(self):
        launched = []
        with patch.object(local, 'listening', return_value=False), \
                patch.object(local, 'configure_can') as configure, \
                patch.object(local, 'ros_nodes', return_value=['/rosout']), \
                patch.object(local, 'launch', side_effect=lambda name, *args: launched.append(name)):
            local.start()
        configure.assert_called_once()
        self.assertEqual(launched, ['roscore', 'cameras', 'camera_bridge', 'robot_client', 'console'])

    def test_existing_camera_nodes_are_reused(self):
        launched = []
        nodes = ['/camera_f/camera', '/camera_l/camera', '/camera_r/camera']
        with patch.object(local, 'listening', return_value=True), \
                patch.object(local, 'configure_can'), \
                patch.object(local, 'ros_nodes', return_value=nodes), \
                patch.object(local, 'launch', side_effect=lambda name, *args: launched.append(name)):
            local.start()
        self.assertNotIn('cameras', launched)
        self.assertIn('robot_client', launched)


if __name__ == '__main__':
    unittest.main()
