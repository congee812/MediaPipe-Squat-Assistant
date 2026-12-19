"""训练记录与展示专项测试：验证 SQLite 持久化、历史记录字段、排序及边界情况。"""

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


class TrainingRecordTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.path = Path(self.temp_dir.name) / "training.db"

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
        time.sleep(0.005)
        return True, np.zeros((80, 80, 3), dtype=np.uint8)

    def wait_for(self, **expected):
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            status = self.client.get("/api/status").get_json()
            if all(k in status and status[k] == v for k, v in expected.items()):
                return status
            time.sleep(0.005)
        self.fail(f"等待 {expected} 超时")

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

    def get_history(self):
        response = self.client.get("/api/history")
        self.assertEqual(response.status_code, 200)
        return response.get_json()["records"]

    def test_01_history_starts_empty(self):
        """初始状态下历史记录为空。"""
        self.assertEqual(self.get_history(), [])

    def test_02_completed_session_saved_with_full_display_fields(self):
        """完成训练后，保存次数、有效用时、起止时间，且字段可用于页面展示。"""
        self.start()
        self.pose(BOTTOM, "bottom")
        self.pose(STAND, "standing")
        self.now += 6
        stop_data = self.post("stop")
        self.assertEqual(stop_data["count"], 1)
        self.assertEqual(stop_data["duration"], 6)
        self.wait_for(camera_status="off")

        records = self.get_history()
        self.assertEqual(len(records), 1)
        record = records[0]
        self.assertEqual(record["squat_count"], 1)
        self.assertEqual(record["duration_seconds"], 6)

        start_dt = datetime.fromisoformat(record["start_time"])
        end_dt = datetime.fromisoformat(record["end_time"])
        self.assertIsNotNone(start_dt.tzinfo)
        self.assertIsNotNone(end_dt.tzinfo)
        self.assertGreaterEqual(end_dt, start_dt)

    def test_03_paused_time_not_counted_in_record(self):
        """暂停期间不计入有效用时，恢复后的时长正确累加。"""
        self.start()
        self.now += 3
        self.assertEqual(self.post("pause")["duration"], 3)
        self.now += 50
        self.post("resume")
        self.now += 2
        self.post("stop")
        self.wait_for(camera_status="off")

        record = self.get_history()[0]
        self.assertEqual(record["squat_count"], 0)
        self.assertEqual(record["duration_seconds"], 5)

    def test_04_history_sorted_newest_first_with_multiple_sessions(self):
        """多次训练记录全部保存，并按最新记录在前展示。"""
        self.start()
        self.pose(BOTTOM, "bottom")
        self.pose(STAND, "standing")
        self.now += 4
        self.post("stop")
        self.wait_for(camera_status="off")

        self.start()
        for _ in range(2):
            self.pose(BOTTOM, "bottom")
            self.pose(STAND, "standing")
        self.now += 7
        self.post("stop")
        self.wait_for(camera_status="off")

        records = self.get_history()
        self.assertEqual(len(records), 2)
        self.assertEqual(records[0]["squat_count"], 2)
        self.assertEqual(records[0]["duration_seconds"], 7)
        self.assertEqual(records[1]["squat_count"], 1)
        self.assertEqual(records[1]["duration_seconds"], 4)

    def test_05_incomplete_session_not_saved_before_stop(self):
        """未点结束的训练不会提前写入历史记录。"""
        self.start()
        self.pose(BOTTOM, "bottom")
        self.pose(STAND, "standing")
        self.now += 5
        self.assertEqual(self.get_history(), [])
        self.post("stop")
        self.wait_for(camera_status="off")
        self.assertEqual(len(self.get_history()), 1)

    def test_06_duplicate_stop_does_not_duplicate_record(self):
        """重复点击结束不会产生重复记录。"""
        self.start()
        self.now += 3
        self.post("stop")
        self.wait_for(camera_status="off")
        self.post("stop")
        self.post("stop")
        self.assertEqual(len(self.get_history()), 1)

    def test_07_records_persist_across_app_restart(self):
        """重启服务（重新创建应用）后历史记录依然保留。"""
        self.start()
        self.pose(BOTTOM, "bottom")
        self.pose(STAND, "standing")
        self.now += 8
        self.post("stop")
        self.wait_for(camera_status="off")

        restarted = create_app(db_path=self.path, camera_index=2, clock=lambda: self.now)
        self.addCleanup(restarted.extensions["stream"].shutdown)
        client = restarted.test_client()

        records = client.get("/api/history").get_json()["records"]
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["squat_count"], 1)
        self.assertEqual(records[0]["duration_seconds"], 8)

    def test_08_restart_training_resets_live_stats_but_keeps_history(self):
        """点再次训练后，实时次数/用时清零，但历史记录不会被清掉。"""
        self.start()
        self.pose(BOTTOM, "bottom")
        self.pose(STAND, "standing")
        self.now += 5
        self.post("stop")
        self.wait_for(camera_status="off")

        self.start()
        status = self.client.get("/api/status").get_json()
        self.assertEqual(status["count"], 0)
        self.assertEqual(status["duration"], 0)
        self.assertEqual(len(self.get_history()), 1)

    def test_09_sqlite_stores_statistics_only_without_video_blob(self):
        """本地 SQLite 只保存训练统计信息，不保存视频或图片二进制数据。"""
        self.start()
        self.now += 2
        self.post("stop")
        self.wait_for(camera_status="off")

        conn = sqlite3.connect(self.path)
        try:
            tables = [
                row[0]
                for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            ]
            data_tables = [t for t in tables if t != "sqlite_sequence"]
            self.assertTrue(data_tables)

            total_rows = 0
            for table in data_tables:
                columns = [col[1] for col in conn.execute(f"PRAGMA table_info({table})")]
                lower_cols = [c.lower() for c in columns]
                for forbidden in ("video", "image", "frame", "blob"):
                    self.assertNotIn(forbidden, lower_cols)

                rows = conn.execute(f"SELECT * FROM {table}").fetchall()
                total_rows += len(rows)
                for row in rows:
                    for value in row:
                        if isinstance(value, (bytes, bytearray)):
                            self.assertLess(len(value), 1024)
            self.assertGreaterEqual(total_rows, 1)
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()