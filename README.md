# Agilex CobotMagic PiperX 的 RoboAPI 本机配置

工作目录：`/home/agilex/roboapi`。已安装 Python 3.12.11、RoboAPI 0.5.0、Piper SDK 0.6.2；依赖版本记录在 `requirements.lock`。原有 ROS Noetic、Conda 和机器人工作空间未修改。

## 当前可用的部分

- 本地双臂控制台：<http://127.0.0.1:8080/dual/run>
- Robot Client：`http://127.0.0.1:8765`，只监听本机回环地址。
- 相机桥：`http://127.0.0.1:8766/snapshot`。
- 左右臂的 CAN 实测反馈已读取，固件均为 `S-V1.5-8`，错误码均为 0。
- 三路 Orbbec Astra 相机均已读取到 640×480 彩色图像。
- 默认 `motion_enabled: false`，Robot Client 不使能电机；`/v1/start` 会明确拒绝运动。`/diagnostics` 是安装阶段的只读反馈入口；标准 `/v1/observation` 按官方契约在停止状态返回 409。
- API Key、模型和本体 ID 留空，云端调用未验证；Home、折叠姿态和双臂标定尚未完成，真机运动代码尚未验证。

RoboAPI 双臂接口需要工位自行提供 Robot Client。本目录的 `adapters/piperx_client.py` 是此次新增的本机适配层，使用原生 Piper SDK 读取反馈、调用固件运动学执行笛卡尔目标；不是厂商已经验收的 PiperX 插件。首次运动需现场低速验证。没有伪造或预填标定文件。

## 启动、停止和诊断

```bash
cd /home/agilex/roboapi
# 一键启动：检查/配置双臂 CAN，按需启动 ROS、相机及 RoboAPI。
# 仅 CAN 需要变更时会通过 sudo 提示输入密码；不要 sudo ./roboapi.sh start。
./roboapi.sh start
./roboapi.sh status
.venv/bin/python scripts/diagnose.py
./roboapi.sh stop
```

不需要先运行 `~/kai0_inference_start_all.sh`。该脚本的 `mode:=1 auto_enable:=true` 是旧 ROS 机械臂节点的运行模式，会自动使能并通过 ROS 话题接收目标。本目录的 Robot Client 直接调用 Piper SDK，通过 CAN 读取反馈和执行控制，因此不需要启动这些 ROS 机械臂节点，也不启动 OpenPI。启动器会拒绝检测到的旧 Piper ROS 节点，避免同时控制同一组机械臂；也不要在 RoboAPI 运行期间另外启动旧推理脚本。

启动会复用已有 ROS Master 和三路相机节点；缺少这些节点时，使用已有的 `cobot_magic/camera_ws` 驱动启动。CAN 已就绪时不调用 sudo，也不重置接口。`scripts/configure_can.sh` 仍可单独执行，`bash scripts/configure_can.sh --check` 只检查、不修改接口；ROS、相机和 Web 服务均以普通用户运行。新建进程的 PID 记录在 `run/`，日志保存在 `logs/`。停止脚本只结束本目录创建的进程，不结束已有 ROS/相机进程，不关闭 CAN；如果 Robot Client 正在拥有电机控制，先在控制台停止机器人再退出服务。

**`start` 不会重载已运行进程的配置。** 输出 `already running` 表示沿用原进程。Robot Client 在进程启动时读取 `config/piperx.json`；控制台也在启动时加载模型设置与密钥配置状态。修改配置后，应在机器人停止并解除控制的状态下运行 `./roboapi.sh restart`，再刷新页面。用 `curl --noproxy '*' --fail --silent --show-error http://127.0.0.1:8765/v1/info` 可以检查运行中的 `motion_enabled`，而不只检查磁盘文件。

一键启动只启动服务，不自动使能电机。**实际启动机械臂/推理前，仍需遵守原工位要求：拔掉主臂的航空插头。** Home、法兰核对和标定要求见后文。

没有设置开机自启、systemd 服务或永久网络配置。CAN 名称和波特率只对本次开机有效。其余设置保存在本目录，可以修改；一般在停止机器人后执行 `./roboapi.sh restart` 生效。CAN 设置脚本只处理两个臂，不修改底盘 CAN。硬件连接与标定身份改变后，修改 `calibration_id` 并重新标定。

## 填写你自己的 Key 和模型

配置文件分工如下，均位于本仓库目录中：

| 文件 | 用途 | 是否进入 Git |
| --- | --- | --- |
| `config/dual-model.key` | 一行 Pokebot API Key，由启动脚本通过 `--token-file` 读取 | 已忽略；仅保存在本机 |
| `config/platform.env` | API 地址、模型 ID、本体 ID | 会提交；不要在这里填写密钥 |
| `config/piperx.json` | CAN、相机、Home、运动开关等硬件设置 | 会提交 |
| `data/dual/` | 控制台运行设置、标定文件、任务与录像 | 已忽略；需要时另行备份 |

### 1. 创建 API Key

在 [Pokebot 开发者控制台](https://platform.pokebot.com) 登录账户，在 API Key 管理中创建密钥，并确认账户额度及该 Key 可访问的模型。正式模型 API 地址为 `https://api.pokebot.com/v1`；开发者控制台地址不用于模型请求。

### 2. 在机器人电脑上保存密钥

```bash
cd /home/agilex/roboapi
bash scripts/set_api_key.sh
```

按提示粘贴完整 API Key 并回车，输入内容不会回显。脚本会覆盖保存到 `config/dual-model.key`，并设为权限 600（仅当前用户可读写）。安装初始状态下该文件为空；不要把密钥写入聊天、源代码或直接带在终端命令参数里。

下面的命令只检查是否已填写、权限和 Git 忽略状态，不输出密钥内容：

```bash
if test -s config/dual-model.key; then echo '密钥文件已填写'; else echo '密钥文件为空'; fi
stat -c '%a %n' config/dual-model.key
git check-ignore config/dual-model.key
```

预期权限为 `600`，忽略检查输出 `config/dual-model.key`。若后续更换密钥，重新运行 `bash scripts/set_api_key.sh` 即可；旧 Key 不再使用时可在开发者控制台撤销。

### 3. 查询真实模型和本体 ID

```bash
.venv/bin/python scripts/list_models.py
```

该脚本读取上一步的密钥，调用 `GET /models`，再为各模型查询 `GET /models/{model}/robots`，输出模型 ID、本体列表和本体查询的 HTTP 状态。它不调用动作生成接口，也不启动或移动机械臂；机器人服务尚未启动时也可以查询。

选择适合双臂工位的模型，复制输出的 `model` 值；在该模型 `robots_http_status: 200` 的 `robots` 列表中，选择与实际工位匹配条目的 `robot` 值。不要根据展示名称猜测 ID，也不要直接把 YAM 示例中的 `yam` 当作 PiperX ID。列表中未提供匹配本体时，应先核对模型的支持范围与接入方式。

### 4. 填写模型设置

用编辑器打开 `config/platform.env`，将下面两个占位值替换成查询返回的真实 ID：

```bash
PLATFORM_BASE_URL='https://api.pokebot.com/v1'
PLATFORM_MODEL='<MODEL_ID>'
PLATFORM_ROBOT='<ROBOT_ID>'
```

保留 Base URL 末尾的 `/v1`。只需修改这个文件，不必另行 `export` 环境变量；`scripts/console.sh` 每次启动时会加载它，并从 `config/dual-model.key` 读取密钥。此部署没有在 Web 页面填写 API Key 的入口。

模型留空时，启动器使用占位值 `UNCONFIGURED`；本体留空时，首次需在控制台“设置 → 模型与运行”选择。复用 `data/dual/` 时，控制台可能加载上次保存的本体选择，需核对该页是否与本次工位和模型匹配。

### 5. 启动或重启并验证

首次启动使用 `./roboapi.sh start`。服务已经运行时，先在控制台停止机器人，确认解除控制，再重启加载新设置：

```bash
./roboapi.sh restart
curl --noproxy '*' --fail --silent --show-error http://127.0.0.1:8080/api/policy/config
```

打开 <http://127.0.0.1:8080/dual/run>，在“设置 → 模型与运行”核对真实模型 ID、本体和密钥已配置状态。本地配置接口应显示 `api_key_configured: true`、真实 `model` 和匹配的 `robot_id`。其中密钥状态只说明本地文件非空，不代表云端已接受密钥；`list_models.py` 查询成功可验证模型列表访问权限，实际推理仍需完成硬件和标定要求。

需要复查本地相机与双臂反馈时，运行 `.venv/bin/python scripts/diagnose.py`。它不执行云端推理，也不使能机械臂，结果保存在 `data/diagnostics.json`。

### 常见配置问题

| 现象 | 检查方法 |
| --- | --- |
| 提示 Key 留空，或 `api_key_configured: false` | 运行密钥保存脚本，检查 `config/dual-model.key` 非空，重启服务 |
| 模型仍显示 `UNCONFIGURED` | 在 `config/platform.env` 填写真实模型 ID 后重启 |
| 云端返回 401 | 检查 Key 是否完整、有效，是否已过期或撤销 |
| 云端返回 403 | 检查该 Key 对模型或本体资源的访问权限 |
| 本体列表为空或 `robots_http_status` 非 200 | 查看对应状态码，确认模型是否支持该双臂接入方式和本体 |
| 云端返回 429 | 在开发者控制台检查限流、并发和额度 |
| 云端返回 404 或 503 | 核对模型 ID，检查模型渠道或服务是否可用 |
| 提示 `Motion is disabled` | 密钥设置不改变运动开关；按下文完成 Home、法兰确认与标定准备 |
| 文件中 `motion_enabled: true`，但仍提示 `Motion is disabled` | 旧 Robot Client 还在使用启动时的配置；确认机器人已停止后执行 `./roboapi.sh restart`，再检查 `/v1/info` |
| 重启后提示法兰未确认或要求示教位置 | `flange_frame_verified`、`home_joints_deg`、`folded_joints_deg` 仍未完成；按下文现场确认并记录，不能只改运动开关 |

以上 Key/模型步骤不要求先运行旧 OpenPI 推理脚本。若需要从其他电脑打开本地控制台，可建立 SSH 转发：`ssh -N -L 8080:127.0.0.1:8080 agilex@<机器人电脑IP>`，保持连接后在访问电脑打开 <http://127.0.0.1:8080/dual/run>。

## 硬件映射

| 设备 | USB 端口或序列号 | 本机接口 |
| --- | --- | --- |
| 左臂 | `1-4.1.1:1.0` | `can_left`，1 Mbit/s |
| 右臂 | `1-4.4:1.0` | `can_right`，1 Mbit/s |
| 头部相机 | `CC1S741009D` | `/camera_f/color/image_raw` → `camera_ego` |
| 左腕相机 | `CC1S74101DW` | `/camera_l/color/image_raw` → `camera_left` |
| 右腕相机 | `CC1S74101HH` | `/camera_r/color/image_raw` → `camera_right` |

映射沿用原有工位配置，三路序列号已实际枚举验证。左右以机器人本体为准；首次运动前仍需现场核对左右机械臂与相机对应关系。更换 USB 端口后，修改 `scripts/configure_can.sh` 中的映射；`config/piperx.json` 保存接口名和相机话题。相机序列号由原有 `astra_camera multi_camera.launch` 选择，本地配置中的序列号用于记录身份；更换相机时应同时更新原生 ROS launch 与本地身份记录。

## 首次运动和标定仍需完成

1. 用原生示教/运控摆好一组可安全到达的 Home 位置，以及完全折叠位置。分别运行 `.venv/bin/python scripts/teach_pose.py home` 和 `.venv/bin/python scripts/teach_pose.py folded`，记录实测关节位置。这两个命令只读取反馈；配置中初始值为 `null`，不使用猜测的零关节位置。
2. 确认 SDK 原生 EE 反馈及目标都是法兰安装面中心、没有夹爪尖端或工具 TCP 偏移，再将 `config/piperx.json` 中 `flange_frame_verified` 改为 `true`。姿态角按固件的 0.001 度转换，位置按 0.001 mm 转为米；rot6d 使用旋转矩阵的前两列。
3. 确认示教轨迹及两臂之间没有障碍，再把 `motion_enabled` 改为 `true`，重启服务。控制台点击“启动机器人”会使能机械臂并回到所记录的 Home，属于真实运动。默认速度百分比 10；适配层包含目标步长、反馈新鲜度和跟踪误差检查，没有碰撞规划能力。
4. 在开放标定起点让双夹爪水平、张开、朝前。按官方要求逐只确认上下左右各至少 10 cm、前后也有试动空间；当前安装截图不足以确认这些空间，不要直接开始标定。头部画面还应覆盖两个夹爪和任务区域；当前截图能看到桌面，但未看到双夹爪，需在开放姿态重新核对构图。
5. 在控制台“设置 → 设备 → 双臂标定”中逐项观察真实运动方向，保存 `data/dual/dual-calibration.json`，再执行标定自查：

   ```bash
   .venv/bin/roboapi check-dual-calibration \
     --robot-client http://127.0.0.1:8765 \
     --profile /home/agilex/roboapi/data/dual/dual-calibration.json
   ```

“停止任务”会结束模型循环；“停止机器人”会回到已示教的折叠位置并解除电机控制。这两个操作的含义与官方双臂控制台一致；首次真机动作、Home 路径与停止流程仍需现场验证。

## 验证记录

`data/diagnostics.json` 保存只读检查结果，`data/ego.jpg`、`data/left.jpg`、`data/right.jpg` 保存三路诊断图像。它们仅保存在本机，没有发送给模型。运行 `.venv/bin/python -m unittest discover -s tests -v` 可复查坐标单位、rot6d 编码、输入校验、过期反馈拒绝和默认运动门控。

官方文档来源与参考版本记录在 [docs/SOURCES.md](docs/SOURCES.md)。查阅时保存的 `docs/official/` 仅作本地缓存，已加入 Git 忽略规则，不随仓库分发；运行代码不依赖该目录。主要配置依据：[安装 RoboAPI](https://developers.pokebot.com/zh/docs/roboapi/latest/install.md)、[双臂接入与标定](https://developers.pokebot.com/zh/docs/roboapi/latest/connect-robot.md)、[Robot Client 契约](https://developers.pokebot.com/zh/docs/roboapi/latest/dual-robot-client.md)、[AgileX Piper SDK](https://github.com/agilexrobotics/piper_sdk)。
