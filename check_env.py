"""验证姿态识别环境，不打开摄像头。"""
import hashlib
from pathlib import Path
from urllib.request import urlopen

import cv2
import mediapipe as mp
import numpy as np

MODEL = Path(__file__).resolve().parent / "models" / "pose_landmarker_lite.task"
URL = ("https://storage.googleapis.com/mediapipe-models/pose_landmarker/"
       "pose_landmarker_lite/float16/1/pose_landmarker_lite.task")
SHA256 = "59929e1d1ee95287735ddd833b19cf4ac46d29bc7afddbbf6753c459690d574a"


def main():
    print(f"MediaPipe {mp.__version__} | OpenCV {cv2.__version__} | NumPy {np.__version__}")
    if MODEL.exists():
        data = MODEL.read_bytes()
    else:
        print(f"正在下载模型，若连接失败请手动放到 {MODEL}")
        with urlopen(URL, timeout=60) as response:
            data = response.read()
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise SystemExit("模型校验失败，请检查文件版本。已有文件未被覆盖。")
    if not MODEL.exists():
        MODEL.parent.mkdir(exist_ok=True)
        MODEL.write_bytes(data)
    options = mp.tasks.vision.PoseLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_buffer=data),
        running_mode=mp.tasks.vision.RunningMode.VIDEO,
    )
    with mp.tasks.vision.PoseLandmarker.create_from_options(options) as pose:
        rgb = cv2.cvtColor(np.zeros((256, 256, 3), np.uint8), cv2.COLOR_BGR2RGB)
        pose.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), 0)
    print("环境检查通过，已完成模型加载和单帧推理。")


if __name__ == "__main__":
    main()
