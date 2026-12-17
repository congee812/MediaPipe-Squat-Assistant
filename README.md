# 深蹲训练助手 · MediaPipe Squat Assistant

在本机打开训练网页，侧身对准摄像头，即可查看骨架、膝角、深蹲次数和有效用时。Python 服务负责采集和识别，浏览器只显示画面和控制训练。结束后本机 SQLite 保存训练起止时间、次数和有效秒数，不保存视频。

## 界面功能

- 深色 / 浅色主题一键切换，选择会保存在本机浏览器；也可通过 `?theme=light` 或 `?theme=dark` 直接指定。
- 实时视频卡片支持全屏查看，叠加摄像头状态、膝角浮层和关闭按钮。
- 数据面板包含深蹲次数、有效用时、膝角仪表环、动作阶段引导（站稳 → 下蹲 → 起身）。
- 训练记录区汇总累计训练组数、累计次数、累计用时、平均每组次数，并用柱状条展示最近 8 组的次数趋势。
- 支持快捷键：`S` 开始 / 再次训练，`空格` 暂停 / 继续，`E` 结束训练（仅训练中可用）；操作指南弹窗说明机位和计数规则。
- 桌面、平板和手机响应式布局；所有图标、插图和样式均为本地资源，无需联网加载 CDN。
- 页脚以克制的角标呈现南开大学特色：本地校徽图片（`frontend/nankai-emblem.png`）与“允公允能 日新月异”校训，明暗主题下均自动适配。

## 启动网页版

在仓库根目录操作。已有 `.venv` 的同学跳过创建环境的命令，更新依赖后再启动。首次自检会下载模型，需要联网。后续可以离线运行。

### macOS

```bash
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pip check
python check_env.py
python -m backend.app
```

已配置好环境和模型时，只需运行 `.venv/bin/python -m backend.app`。如果本机缺少 Python 3.13 且已有 uv，可以用 `uv venv --python 3.13 --seed .venv` 创建环境。

### Windows PowerShell

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe check_env.py
.\.venv\Scripts\python.exe -m backend.app
```

### 开始训练

1. 访问 [本机训练页](http://127.0.0.1:5001/)，点击开启摄像头。首次运行要允许启动 Python 的终端或编辑器访问摄像头。若设备不对，可先按 Ctrl+C 停止服务，再用 `python -m backend.app --camera 1` 启动。端口被占用可指定 `--port 5002` 并访问相应地址。
2. 侧身站立，让同一侧的髋、膝、踝完整入镜。膝角显示为 `--` 时请调整机位、光线或距离。点击开始，站稳后下蹲再起身。按暂停会冻结计数和计时，继续后先站稳。识别丢失会取消未完成的动作，需要重新确认站姿。
3. 点击结束，摄像头会关闭，本次结果会保存到历史记录。所有页面断开视频约 10 秒后，设备也会自动释放，训练会暂停。重新打开网页和摄像头即可继续，保存记录请用结束按钮。按 Ctrl+C 可停止服务，服务进程退出后未结束的训练无法恢复。

同一服务只维护一个训练会话，多标签页共享次数、计时和控制操作。只在本机运行，勿同时运行独立演示或其他占用摄像头的程序。

## 同源接口

前端入口为 `/`，静态文件位于 `/frontend/`。控制请求使用 POST，无需请求体。状态和控制接口成功时直接返回当前状态，错误信息见 JSON 的 `error` 字段。

| 方法 | 路径 | 作用 |
| --- | --- | --- |
| GET | `/api/health` | 检查服务是否响应，不启动设备 |
| POST | `/api/camera/open`、`/api/camera/close` | 开启预览或在未训练时关闭摄像头 |
| GET | `/api/video` | MJPEG 骨架视频，可直接作为网页 img 的 src |
| GET | `/api/status` | 查询训练、识别和摄像头状态 |
| POST | `/api/start`、`/api/pause`、`/api/resume`、`/api/stop` | 开始、暂停、继续、结束并保存 |
| GET | `/api/history` | 返回 `records` 数组，最近的训练排在前面 |

联调时先请求 `POST /api/camera/open`，轮询 `GET /api/status`。等 `camera_status` 从 `starting` 变为 `ready`，再加载视频流并请求开始训练。若为 `error`，查看 `camera_error` 后重试。摄像头中途出错会自动暂停，恢复后可以继续，或直接结束并保存。对当前已结束的训练重复调用结束接口不会重复保存。

状态响应示例（节选）

```json
{
  "training_status": "running",
  "camera_status": "ready",
  "pose_status": "standing",
  "count": 3,
  "duration": 18,
  "knee_angle": 171.5,
  "person_detected": true
}
```

`duration` 表示本次训练累计秒数，扣除暂停时间。无法测角时 `knee_angle` 为 `null`。历史记录包含 `id`、`start_time`、`end_time`、`squat_count` 和 `duration_seconds`。数据库位于 `records/training.db`，仅供本地使用，勿提交到公开仓库。

## 独立 OpenCV 演示（不启动网页）

请在仓库根目录运行。复用上面的虚拟环境和模型，不需要启动 Flask。

macOS（已创建 `.venv`）

```bash
source .venv/bin/activate
python -m backend.demo
```

Windows PowerShell

```powershell
.\.venv\Scripts\python.exe -m backend.demo
```

1. 允许终端或编辑器访问摄像头。侧身站立，确保同一侧的髋、膝、踝都在画面内。如果打开了错误的摄像头，可用 `python -m backend.demo --camera 1` 换设备。
2. 点击预览窗口，按 **S** 开始。先站稳，再下蹲并站起。按 **P** 暂停或继续，按 **Q** 或 **Esc** 退出。画面只在本机处理，退出后不保存视频或次数。
3. 每个阶段都需连续 3 帧满足阈值。站立（膝角 ≥ 160°）、下蹲（≤ 100°）、再次站立（≥ 160°）后，次数加一。保持蹲姿不会重复计数。暂停、关键点丢失或检测切换到另一条腿时，会取消未完成的动作，恢复后请重新站稳。阈值是演示用的初始参数，实际效果受拍摄角度和遮挡影响。

在已激活的虚拟环境里执行 `python -m unittest discover -s tests -v` 可运行无需摄像头的自动化测试。

## 模型与环境排查

看到“环境检查通过”说明库可以导入，模型可以加载并处理一帧空白图。自检不会打开摄像头，也不验证真实动作的计数准确率。PyCharm 或 VS Code 请选择项目内的 `.venv/bin/python`（macOS）或 `.venv\Scripts\python.exe`（Windows）作为解释器。

- 如果找不到 `py`，用 `python --version` 确认是 3.13 后，改用 `python -m venv .venv`。
- 首次自检会下载 [Pose Landmarker Lite 模型](https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/1/pose_landmarker_lite.task)。下载失败时，请向组长单独获取同版文件，放到 `models/pose_landmarker_lite.task` 再运行。脚本会校验 SHA-256。
- 每人单独创建虚拟环境。依赖变化时，激活环境后重新运行 `python -m pip install -r requirements.txt`、`python -m pip check` 和 `python check_env.py`。

## 联调清单

1. **训练准备**　提示侧身站立，让髋、膝、踝清晰入镜。网页通过 Python 读取摄像头，浏览器无需再次申请设备。
2. **识别与计数**　预览画面并展示关键点。一次完整动作计一次，保持蹲姿不重复计数。关键点缺失时暂停判断并提示重新入镜。
3. **训练控制**　检查开始、暂停、继续和结束。暂停期间次数和有效用时都应保持不变。
4. **结果与记录**　核对本次次数、用时和本地历史记录。识别反馈仅作训练参考，受机位、光线及遮挡影响。

## 前端验收清单

1. 页面首次打开后，顶部状态为“未连接”，启动服务后自动变为“待开始”；服务中断时显示错误提示并每 2.5 秒重试。
2. 点击“开启摄像头”，按钮显示“正在启动…”，视频区状态从“正在启动”变为“LIVE”；识别到人体后膝角显示具体度数，否则显示 `--`。
3. 开始训练后，动作阶段在“站稳 / 下蹲 / 起身”之间切换；暂停时次数和有效用时不变，继续后先回到站姿再下蹲。
4. 点击“结束”，视频区回到未开启状态，记录汇总和表格立即刷新；刷新页面后记录仍存在。
5. 切换主题、全屏、动作指南弹窗、快捷键和移动端窄屏布局均可正常使用；页脚南开元素显示正确；浏览器控制台无脚本错误。

## 小组协作

前端位于 `frontend/`，其中 `index.html` 负责结构、`style.css` 负责主题与响应式布局、`app.js` 负责状态轮询、控制请求和记录渲染；Python 服务与识别模块位于 `backend/`，测试放在 `tests/`。若已有不同目录结构，合并时按实际路径更新本文。

- 各自用自己的账号创建任务分支，通过 Pull Request 提交，写明改了什么、如何运行和测试。没有写权限时可先 Fork。
- 首次提交前后端时，请补充启动命令、访问地址、接口示例及实际依赖。组长负责整合，测试负责人记录复现步骤与复测结果。
- **仓库公开**。提交前检查文件列表，个人配置、密钥、真实训练记录、含人脸的视频和带学号的报告请留在组内。
