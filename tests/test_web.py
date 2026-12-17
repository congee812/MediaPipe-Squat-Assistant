"""用合成关键点和临时数据库验证网页训练流程，不访问摄像头。"""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch

import numpy as np

from backend.app import create_app


STAND = {23: ((40, 20), 1), 25: ((40, 40), 1), 27: ((40, 60), 1)}
BOTTOM = {**STAND, 23: ((20, 40), 1)}


class WebTests(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())) / "training.db"
        self.capture = self.enterContext(patch("backend.camera.cv2.VideoCapture"))
        self.detector = self.enterContext(patch("backend.video_stream.PoseDetector"))
        self.detector.return_value.detect.return_value = STAND
        self.capture.return_value.read.side_effect = self.read_frame
        self.now = 100.0
        self.app = create_app(db_path=self.path, camera_index=2, clock=lambda: self.now)
        self.addCleanup(self.app.extensions["stream"].shutdown)
        self.client = self.app.test_client()

    @staticmethod
    def read_frame():
        time.sleep(0.005)  # 模拟设备的帧间隔，让控制请求与采集线程交替执行
        return True, np.zeros((80, 80, 3), dtype=np.uint8)

    def wait_for(self, **expected):
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            status = self.client.get("/api/status").get_json()
            if all(k in status and status[k] == v for k, v in expected.items()):
                return status
            time.sleep(0.005)
        self.fail(f"等待 {expected} 超时，最新状态 {status}")

    def post(self, action):
        response = self.client.post("/api/" + action)
        self.assertEqual(response.status_code, 200, response.data)
        return response.get_json()

    def start(self):
        self.post("camera/open")
        self.wait_for(camera_status="ready")
        self.assertEqual(self.post("start")["training_status"], "running")
        self.wait_for(pose_status="standing")

    def pose(self, points, stage):
        self.detector.return_value.detect.return_value = points
        return self.wait_for(pose_status=stage)

    def test_idle_and_invalid_requests_do_not_open_camera(self):
        self.assertEqual(self.client.get("/api/health").get_json()["status"], "ok")
        self.wait_for(camera_status="off", training_status="idle", count=0, duration=0)
        for action in ("start", "pause", "resume", "stop"):
            response = self.client.post("/api/" + action)
            self.assertEqual(response.status_code, 409)
            self.assertTrue(response.get_json()["error"])
        response = self.client.post("/api/camera/open", headers={"Origin": "https://example.org"})
        self.assertEqual(response.status_code, 403)
        self.capture.assert_not_called()
        self.assertEqual(self.client.get("/api/history").get_json()["records"], [])

    def test_frontend_page_and_assets_are_served(self):
        page = self.client.get("/")
        try:
            self.assertEqual(page.status_code, 200)
            html = page.get_data(as_text=True)
            for marker in ('id="stream"', 'id="count"', 'id="angle-ring"',
                           'id="action"', 'id="record-body"', '允公允能 日新月异',
                           '<kbd>E</kbd> 结束', '/frontend/style.css', '/frontend/app.js'):
                self.assertIn(marker, html)
        finally:
            page.close()
        for asset in ("/frontend/style.css", "/frontend/app.js",
                      "/frontend/pose.svg", "/frontend/nankai-emblem.png"):
            response = self.client.get(asset)
            try:
                self.assertEqual(response.status_code, 200, asset)
            finally:
                response.close()

    def test_failed_camera_can_be_reopened_and_closed(self):
        self.capture.return_value.isOpened.return_value = False
        with self.assertLogs("backend.video_stream", level="ERROR"):
            self.post("camera/open")
            status = self.wait_for(camera_status="error", training_status="idle")
        self.assertTrue(status["camera_error"])
        self.capture.return_value.release.assert_called_once()
        self.capture.return_value.isOpened.return_value = True
        self.post("camera/open")
        self.wait_for(camera_status="ready", camera_error=None)
        self.post("camera/close")
        self.wait_for(camera_status="off")
        self.assertEqual(self.capture.return_value.release.call_count, 2)

    def test_viewer_disconnect_pauses_and_releases_camera(self):
        with patch("backend.video_stream.monotonic", return_value=100) as clock:
            self.start()
            stream = self.client.get("/api/video", buffered=False)
            stream.close()
            self.now += 11
            clock.return_value += 11
            self.wait_for(camera_status="off", training_status="paused", duration=11)
            self.app.extensions["stream"].shutdown()  # 等待释放完成
            self.capture.return_value.release.assert_called_once()
            self.detector.return_value.close.assert_called_once()

    def test_shared_video_and_counting(self):
        self.start()
        for _ in range(2):
            stream = self.app.test_client().get("/api/video", buffered=False)
            self.addCleanup(stream.close)
            self.assertEqual(stream.mimetype, "multipart/x-mixed-replace")
            part = next(iter(stream.response))
            self.assertIn(b"image/jpeg", part)
            self.assertIn(b"\xff\xd8", part)
        self.capture.assert_called_once_with(2)
        self.detector.assert_called_once()
        self.assertEqual(self.pose(BOTTOM, "bottom")["knee_angle"], 90)
        self.assertEqual(self.pose(STAND, "standing")["count"], 1)
        self.pose(BOTTOM, "bottom")
        self.assertIsNone(self.pose({}, "waiting")["knee_angle"])
        self.assertEqual(self.pose(STAND, "standing")["count"], 1)
        self.assertEqual(self.post("stop")["count"], 1)
        self.wait_for(camera_status="off")
        self.capture.return_value.release.assert_called_once()
        self.detector.return_value.close.assert_called_once()

    def test_pause_and_concurrent_stop_persist_once(self):
        self.start()
        self.assertEqual(self.client.post("/api/start").status_code, 409)
        self.assertEqual(self.client.post("/api/camera/close").status_code, 409)
        self.pose(BOTTOM, "bottom")
        self.pose(STAND, "standing")
        self.pose(BOTTOM, "bottom")
        self.now += 2.5
        self.assertEqual(self.post("pause")["duration"], 2)
        self.now += 100
        self.detector.return_value.detect.return_value = STAND
        self.wait_for(training_status="paused", count=1, knee_angle=180, duration=2)
        self.post("resume")
        self.wait_for(pose_status="standing", count=1)
        self.now += 3.75
        with ThreadPoolExecutor(max_workers=2) as pool:
            replies = list(pool.map(lambda c: c.post("/api/stop"),
                                    [self.app.test_client(), self.app.test_client()]))
        for reply in replies:
            self.assertEqual(reply.status_code, 200)
            self.assertEqual(reply.get_json()["duration"], 6)
        self.now += 100
        self.wait_for(training_status="finished", duration=6)
        self.start()
        self.assertEqual(self.post("stop")["count"], 0)
        restarted = create_app(db_path=self.path)
        self.addCleanup(restarted.extensions["stream"].shutdown)
        records = restarted.test_client().get("/api/history").get_json()["records"]
        self.assertEqual([(r["squat_count"], r["duration_seconds"]) for r in records],
                         [(0, 0), (1, 6)])
        for field in ("start_time", "end_time"):
            self.assertIsNotNone(datetime.fromisoformat(records[1][field]).tzinfo)

    def test_detector_failure_pauses_until_reopened(self):
        self.start()
        self.pose(BOTTOM, "bottom")
        self.now += 5
        with self.assertLogs("backend.video_stream", level="ERROR"):
            self.detector.return_value.detect.side_effect = RuntimeError("模拟推理中断")
            status = self.wait_for(training_status="paused", camera_status="error", duration=5)
        self.assertTrue(status["camera_error"])
        self.capture.return_value.release.assert_called_once()
        self.assertEqual(self.client.post("/api/resume").status_code, 409)
        self.now += 20
        self.detector.return_value.detect.side_effect = None
        self.detector.return_value.detect.return_value = STAND
        self.post("camera/open")
        self.wait_for(camera_status="ready", duration=5)
        self.post("resume")
        self.wait_for(pose_status="standing", count=0)
        self.pose(BOTTOM, "bottom")
        self.pose(STAND, "standing")
        self.assertEqual(self.post("stop")["count"], 1)

    def test_failed_save_can_be_retried(self):
        self.start()
        self.now += 8
        with (
            self.assertLogs(self.app.logger, level="ERROR"),
            patch.object(self.app.extensions["database"], "save",
                         side_effect=sqlite3.OperationalError("模拟写入失败")),
        ):
            response = self.client.post("/api/stop")
            self.assertEqual(response.status_code, 503)
            self.assertTrue(response.get_json()["error"])
        self.now += 10
        self.assertEqual(self.post("stop")["duration"], 8)
        records = self.client.get("/api/history").get_json()["records"]
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["duration_seconds"], 8)
