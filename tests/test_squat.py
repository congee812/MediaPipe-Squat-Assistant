import unittest
from types import SimpleNamespace
from unittest.mock import patch

from backend.angle import calculate_angle
from backend.camera import open_camera, read_frame
from backend.pose_detector import select_leg, visible_points
from backend.squat_counter import SquatCounter


class AngleTests(unittest.TestCase):
    def test_geometry(self):
        self.assertEqual(calculate_angle((0, 0), (0, 1), (0, 2)), 180)
        self.assertEqual(calculate_angle((1, 0), (0, 0), (0, 2)), 90)
        self.assertIsNone(calculate_angle((0, 0), (0, 0), (1, 0)))
        self.assertIsNone(calculate_angle((1, 0), (0, 0), (float("nan"), 1)))

    def test_side_and_pixel_aspect(self):
        # 2:1 画面下膝角为 90°，直接使用归一化坐标会得到错误结果。
        landmarks = [SimpleNamespace(x=0.5, y=0.5, visibility=0, presence=1) for _ in range(33)]
        for i, (x, y) in zip((23, 25, 27), [(0.25, 0), (0.5, 0.5), (0.25, 1)]):
            for j in (i, i + 1):
                landmarks[j] = SimpleNamespace(x=x, y=y, visibility=0.8 if j == i else 0.9, presence=1)
        points = visible_points(landmarks, 800, 400)
        self.assertEqual(select_leg(points), ("R", 90))
        self.assertEqual(select_leg(points, "L"), ("L", 90))
        landmarks[25].presence = 0.1
        self.assertEqual(select_leg(visible_points(landmarks, 800, 400), "L"), ("R", 90))
        landmarks[28].y = 1.1
        self.assertEqual(select_leg(visible_points(landmarks, 800, 400)), (None, None))


class CounterTests(unittest.TestCase):
    def setUp(self):
        self.counter = SquatCounter()

    def hold(self, *angles):
        for angle in angles:
            for _ in range(3):
                self.counter.update(angle)
        return self.counter.count

    def test_full_cycles_and_holding(self):
        self.assertEqual(self.hold(90, 170, 130, 170, 100, 90, 90), 0)
        self.assertEqual(self.hold(160, 170), 1)
        self.assertEqual(self.hold(90, 165), 2)

    def test_jitter(self):
        self.hold(170)
        for angle in (99, 99, 108, 99, 99):
            self.counter.update(angle)
        self.assertEqual(self.hold(170), 0)
        self.hold(90)
        for angle in (160, 160, 150, 160, 160):
            self.assertEqual(self.counter.update(angle), 0)
        self.assertEqual(self.counter.update(160), 1)

    def test_reset_and_missing_pose(self):
        self.hold(170, 90, 170, 90)
        self.counter.reset_motion()
        self.assertEqual(self.hold(170), 1)
        for invalid in (None, float("nan"), -1, 181):
            self.hold(90)
            self.counter.update(invalid)
            self.assertEqual(self.hold(170), 1)


class CameraTests(unittest.TestCase):
    @patch("backend.camera.cv2.VideoCapture")
    def test_failed_read_releases_camera(self, capture):
        capture.return_value.read.return_value = False, None
        with self.assertRaises(RuntimeError):
            with open_camera(2) as camera:
                read_frame(camera)
        capture.assert_called_once_with(2)
        capture.return_value.release.assert_called_once()


class DemoTests(unittest.TestCase):
    def test_controls_and_side_change(self):
        import numpy as np
        from backend import demo

        stand = {23: ((40, 20), 1), 25: ((40, 40), 1), 27: ((40, 60), 1)}
        bottom = {**stand, 23: ((20, 40), 1)}
        other_leg = {i + 1: value for i, value in stand.items()}
        poses = []
        keys = []

        def feed(pose, key=" "):
            poses.extend([pose] * 3)
            keys.extend([-1, -1, ord(key)])

        feed(stand)
        feed(bottom)
        feed(stand, "s")   # 预览期间不计数
        feed(stand)
        feed(bottom)
        feed(stand)
        feed(bottom, "p")  # 暂停时取消半次
        feed(stand)
        feed(bottom)
        feed(stand, "p")
        feed(stand)
        feed(bottom)
        feed(other_leg, "q")  # 跨侧不计数

        observed = []
        with (
            patch.object(demo, "PoseDetector") as detector,
            patch("backend.camera.cv2.VideoCapture") as capture,
            patch.object(demo, "cv2") as ui,
            patch.object(demo, "dashboard") as panel,
        ):
            detector.return_value.detect.side_effect = poses
            capture.return_value.read.return_value = True, np.zeros((80, 80, 3), np.uint8)
            ui.waitKey.side_effect = keys
            ui.getWindowProperty.return_value = 1
            panel.side_effect = lambda f, m, c, *args: observed.append((m, c.count))
            demo.run()
            self.assertEqual(observed[8], ("PREVIEW", 0))
            self.assertEqual(observed[17], ("RUNNING", 1))
            self.assertEqual(observed[29], ("PAUSED", 1))
            self.assertEqual(observed[-1], ("RUNNING", 1))
            detector.return_value.close.assert_called_once()
            capture.return_value.release.assert_called_once()
            ui.destroyAllWindows.assert_called_once()
