"""摄像头、模型和计数只运行一份。各标签页只读取最新的 JPEG。"""

from contextlib import ExitStack, closing
import logging
from threading import Condition, Lock, Thread
from time import monotonic

import cv2

from .camera import open_camera, read_frame
from .pose_detector import PoseDetector, draw_skeleton, select_leg
from .training import Conflict

IDLE_TIMEOUT = 10.0
LOG = logging.getLogger(__name__)


class VideoStream:
    def __init__(self, training, camera_index=0):
        self.training = training
        self.camera_index = camera_index
        self._changed = Condition()
        self._commands = Lock()
        self._worker = None
        self._status = "off"
        self._error = self._jpeg = None
        self._last_view = 0.0

    def _message(self):
        if self._error:
            return self._error
        if self._status == "starting":
            return "正在连接摄像头…"
        if self._status == "off":
            return {"finished": "训练完成，已保存本次记录。",
                    "paused": "摄像头已关闭，重新开启后可继续训练。"}.get(
                        self.training.state, "请开启摄像头，侧身站立。")
        if self.training.angle is None:
            return "请侧身入镜，确保同一侧的髋、膝、踝清晰可见。"
        if self.training.state == "paused":
            return "训练暂停，继续后请先站稳。"
        if self.training.state != "running":
            return "姿态已识别，可以开始训练。"
        return {"WAITING": "请先站稳。", "STANDING": "已站稳，请下蹲。",
                "BOTTOM": "已下蹲，请站起。"}[self.training.counter.stage]

    def snapshot(self):
        with self._changed:
            return dict(self.training.snapshot(), camera_status=self._status,
                        camera_error=self._error, message=self._message())

    def _disconnect(self, error=None):
        if self.training.state == "running":
            self.training.pause()
        self.training.update(None, None)
        self._status = "error" if error else "off"
        self._error = error
        self._jpeg = None
        self._changed.notify_all()

    def _open(self):
        if self._status in ("starting", "ready"):
            return
        if self._worker and self._worker.is_alive():
            raise Conflict("摄像头正在释放，请稍后重试。")
        self._status = "starting"
        self._error = None
        self._worker = Thread(target=self._capture, name="squat-camera", daemon=True)
        self._worker.start()

    def command(self, action):
        # 关闭设备时先唤醒订阅者，再在状态锁之外等待采集线程释放硬件。
        with self._commands:
            join = False
            with self._changed:
                if action == "open":
                    self._open()
                elif action in ("close", "shutdown"):
                    if action == "close" and self.training.state in ("running", "paused"):
                        raise Conflict("请先结束训练，再关闭摄像头。")
                    self._disconnect()
                    join = True
                elif action == "stop":
                    if self.training.state != "finished":
                        self.training.stop()
                        self._disconnect()
                        join = True
                else:
                    if action in ("start", "resume") and self._status != "ready":
                        raise Conflict("请先开启摄像头并等待画面就绪。")
                    {"start": self.training.start, "resume": self.training.resume,
                     "pause": self.training.pause}[action]()
                result = self.snapshot()
            if join and self._worker:
                self._worker.join(timeout=2)
            return result

    def shutdown(self):
        self.command("shutdown")

    def _capture(self):
        try:
            with ExitStack() as stack:
                detector = stack.enter_context(closing(PoseDetector()))
                # 初始化模型可能耗时，等待期间关闭预览就不再申请设备。
                with self._changed:
                    if self._status == "off":
                        return
                camera = stack.enter_context(open_camera(self.camera_index))
                side = None
                while True:
                    with self._changed:
                        if self._status == "off":
                            return
                        if self._status == "ready" and monotonic() - self._last_view >= IDLE_TIMEOUT:
                            self._disconnect()
                            return

                    frame = read_frame(camera)
                    points = detector.detect(frame)
                    side, angle = select_leg(points, side)
                    draw_skeleton(frame, points, side)
                    ok, data = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 82])
                    if not ok:
                        raise RuntimeError("画面编码失败，请重试。")

                    with self._changed:
                        if self._status == "off":
                            return
                        if self._status == "starting":
                            self._last_view = monotonic()
                            self._status = "ready"
                        self.training.update(side, angle)
                        self._jpeg = data.tobytes()
                        self._changed.notify_all()
        except Exception as error:
            LOG.exception("摄像头或识别线程异常")
            with self._changed:
                if self._status != "off":
                    hint = str(error) if isinstance(error, RuntimeError) else "摄像头或识别异常，请重试。"
                    self._disconnect(hint)

    def frames(self):
        with self._changed:
            if self._status != "ready":
                raise Conflict("摄像头尚未就绪。")
            return self._subscribe(self._worker)

    def _subscribe(self, worker):
        previous = None
        while True:
            with self._changed:
                self._changed.wait_for(lambda: self._worker is not worker or
                                       self._status != "ready" or self._jpeg is not previous)
                if self._worker is not worker or self._status != "ready":
                    return
                previous = self._jpeg
                self._last_view = monotonic()
            # 慢客户端不会阻塞采集，也不会在内存里累积旧帧。
            yield (b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: " +
                   str(len(previous)).encode() + b"\r\n\r\n" + previous + b"\r\n")
