"""摄像头只打开一次，由调用方在上下文内读取。"""

from contextlib import contextmanager

import cv2


@contextmanager
def open_camera(index: int):
    capture = cv2.VideoCapture(index)
    try:
        if not capture.isOpened():
            raise RuntimeError(f"无法打开摄像头 {index}，请检查权限、设备编号或占用情况。")
        yield capture
    finally:
        capture.release()


def read_frame(capture):
    ok, frame = capture.read()
    if not ok or frame is None or not frame.size:
        raise RuntimeError("摄像头读取失败，请检查连接并重新启动演示。")
    # 限制预览大小，避免高分辨率摄像头拖慢推理或窗口超出屏幕。
    height, width = frame.shape[:2]
    scale = min(1280 / width, 720 / height)
    if scale < 1:
        frame = cv2.resize(frame, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    return frame
