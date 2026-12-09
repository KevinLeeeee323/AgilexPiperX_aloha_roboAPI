#!/usr/bin/env bash
# Keep ROS's compiled Python extensions on Ubuntu's Python 3.8.
export ROS_MASTER_URI=http://127.0.0.1:11311
export ROS_IP=127.0.0.1
export ROS_HOSTNAME=localhost
export ROS_LOG_DIR=/home/agilex/roboapi/logs/ros
export PATH=/usr/bin:/bin:/usr/sbin:/sbin
unset PYTHONHOME PYTHONPATH
source /opt/ros/noetic/setup.bash
source /home/agilex/cobot_magic/camera_ws/devel/setup.bash
