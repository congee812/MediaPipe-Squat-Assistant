# 深蹲训练助手 · MediaPipe Squat Assistant

面向居家锻炼初学者的网页应用。计划通过摄像头识别“站立 → 下蹲 → 回到站立”的完整动作，显示次数、训练用时和识别状态，并在本机保存训练记录。

**当前进度**　仓库提供姿态识别环境和自检脚本。网页、Python 服务和计数逻辑待组员提交，暂时没有完整应用的启动命令。

## 按任务准备环境

| 任务 | 所需环境 |
| --- | --- |
| 写页面、调样式 | HTML、CSS、JavaScript 和 Edge 或 Chrome。纯静态页面可先独立开发 |
| 姿态识别、后端联调、整体验收 | Windows 11、64 位 Python 3.13（本机为 3.13.15）、Git。按下方步骤安装 |

当前 [requirements.txt](requirements.txt) 包含 MediaPipe 1.2.2、opencv-contrib-python 5.0.0.93 和 NumPy 2.5.4。OpenCV 已提供 `cv2`，无需再装 `opencv-python`。Web 框架及前端构建工具由对应负责人随实际代码补充。

## Windows 快速自检

打开 PowerShell，在一个没有同名项目的目录里运行以下命令。已有仓库的同学直接进入仓库根目录，从创建虚拟环境开始。

```powershell
git clone https://github.com/congee812/MediaPipe-Squat-Assistant.git
cd MediaPipe-Squat-Assistant
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe check_env.py
```

看到“环境检查通过”说明库可以导入，模型可以加载并处理一帧空白图。自检不会打开摄像头，也不验证真实动作的计数准确率。PyCharm 或 VS Code 请选择项目内的 `.venv\Scripts\python.exe` 作为解释器。

- 如果找不到 `py`，用 `python --version` 确认是 3.13 后，改用 `python -m venv .venv`。
- 首次自检会下载 [Pose Landmarker Lite 模型](https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/1/pose_landmarker_lite.task)。下载失败时，请向组长单独获取同版文件，放到 `models/pose_landmarker_lite.task` 再运行。脚本会校验 SHA-256。
- 每人单独创建虚拟环境。已建好环境后，依赖有变化时只需重新执行最后三条命令。

## 联调清单

1. **训练准备**　提示侧身站立，让髋、膝、踝清晰入镜。联调前约定由浏览器或 Python 中的一方打开摄像头，避免重复占用。
2. **识别与计数**　预览画面并展示关键点。一次完整动作计一次，保持蹲姿不重复计数。关键点缺失时暂停判断并提示重新入镜。
3. **训练控制**　检查开始、暂停、继续和结束。暂停期间次数和有效用时都应保持不变。
4. **结果与记录**　核对本次次数、用时和本地历史记录。识别反馈仅作训练参考，受机位、光线及遮挡影响。

## 小组协作

建议前端提交到 `frontend/`，Python 服务与识别模块提交到 `backend/`，测试放在 `tests/`。若已有不同目录结构，合并时按实际路径更新本文。

- 各自用自己的账号创建任务分支，通过 Pull Request 提交，写明改了什么、如何运行和测试。没有写权限时可先 Fork。
- 首次提交前后端时，请补充启动命令、访问地址、接口示例及实际依赖。组长负责整合，测试负责人记录复现步骤与复测结果。
- **仓库公开**。提交前检查文件列表，个人配置、密钥、真实训练记录、含人脸的视频和带学号的报告请留在组内。
