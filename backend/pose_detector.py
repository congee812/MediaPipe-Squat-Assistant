"""单人姿态识别，保留可见骨架与同一侧的腿部关键点。"""

import hashlib
from time import monotonic_ns

import cv2
import mediapipe as mp

from check_env import MODEL, SHA256
from .angle import calculate_angle

LEGS = {"L": (23, 25, 27), "R": (24, 26, 28)}  # 髋、膝、踝
MIN_CONFIDENCE = 0.6


def visible_points(landmarks, width, height):
    """返回编号到 (像素位置, 可信度) 的映射，保留浮点精度用于测角。"""
    points = {}
    for i, point in enumerate(landmarks):
        if point.x is None or point.y is None or point.visibility is None:
            continue
        if not (0 <= point.x <= 1 and 0 <= point.y <= 1):
            continue
        presence = point.presence if point.presence is not None else 1.0
        if point.visibility >= MIN_CONFIDENCE and presence >= MIN_CONFIDENCE:
            points[i] = ((point.x * width, point.y * height), min(point.visibility, presence))
    return points


def select_leg(points, previous=None):
    """已有一侧仍可靠时继续使用，避免每帧在左右腿之间跳动。"""
    choices = {}
    for side, indices in LEGS.items():
        if not all(i in points for i in indices):
            continue
        angle = calculate_angle(*(points[i][0] for i in indices))
        if angle is not None:
            choices[side] = (min(points[i][1] for i in indices), angle)
    if not choices:
        return None, None
    side = previous if previous in choices else max(choices, key=lambda s: choices[s][0])
    return side, choices[side][1]


def draw_skeleton(frame, points, side):
    pixels = {i: tuple(map(round, xy)) for i, (xy, _) in points.items()}
    active = LEGS.get(side, ())
    for edge in mp.tasks.vision.PoseLandmarksConnections.POSE_LANDMARKS:
        a, b = edge.start, edge.end
        if a in pixels and b in pixels:
            color = (40, 230, 240) if a in active and b in active else (220, 185, 75)
            cv2.line(frame, pixels[a], pixels[b], color, 3, cv2.LINE_AA)
    for i, xy in pixels.items():
        cv2.circle(frame, xy, 5 if i in active else 3, (255, 255, 255), -1, cv2.LINE_AA)


class PoseDetector:
    def __init__(self):
        if not MODEL.is_file():
            raise RuntimeError("未找到姿态模型，请先运行 python check_env.py。")
        data = MODEL.read_bytes()
        if hashlib.sha256(data).hexdigest() != SHA256:
            raise RuntimeError(f"模型校验失败，请移走损坏的 {MODEL} 后运行 python check_env.py。")
        options = mp.tasks.vision.PoseLandmarkerOptions(
            base_options=mp.tasks.BaseOptions(model_asset_buffer=data),
            running_mode=mp.tasks.vision.RunningMode.VIDEO,
        )
        self._model = mp.tasks.vision.PoseLandmarker.create_from_options(options)
        self._last_ms = -1

    def detect(self, frame):
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        self._last_ms = max(self._last_ms + 1, monotonic_ns() // 1_000_000)
        result = self._model.detect_for_video(image, self._last_ms)
        if not result.pose_landmarks:
            return {}
        height, width = frame.shape[:2]
        return visible_points(result.pose_landmarks[0], width, height)

    def close(self):
        self._model.close()
