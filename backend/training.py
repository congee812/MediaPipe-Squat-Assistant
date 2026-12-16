"""单次训练的状态机。视频线程和 HTTP 操作由 VideoStream 的同一把锁串行化。"""

from datetime import datetime
from time import monotonic

from .squat_counter import SquatCounter


class Conflict(Exception):
    """当前状态不允许该操作。"""


def timestamp():
    return datetime.now().astimezone().isoformat(timespec="seconds")


class Training:
    def __init__(self, database, clock=monotonic):
        self.database = database
        self.clock = clock
        self.state = "idle"
        self.counter = SquatCounter()
        self.elapsed = 0.0
        self.side = self.angle = None

    def start(self):
        if self.state not in ("idle", "finished"):
            raise Conflict("请先结束当前训练。")
        self.counter = SquatCounter()
        self.elapsed = 0.0
        self.started_at = timestamp()
        self.running_since = self.clock()
        self.state = "running"

    def pause(self):
        if self.state != "running":
            raise Conflict("当前没有正在进行的训练。")
        self.elapsed += self.clock() - self.running_since
        self.counter.reset_motion()
        self.state = "paused"

    def resume(self):
        if self.state != "paused":
            raise Conflict("当前没有暂停的训练。")
        self.running_since = self.clock()
        self.state = "running"

    def stop(self):
        if self.state == "idle":
            raise Conflict("请先开始训练。")
        if self.state == "finished":
            return
        if self.state == "running":
            self.pause()
        # 提交成功后再切换到 finished。写入失败则保持暂停，可再次结束。
        self.database.save(self.started_at, timestamp(), self.counter.count, int(self.elapsed))
        self.state = "finished"

    def update(self, side, angle):
        if side != self.side:
            self.counter.reset_motion()
        self.side, self.angle = side, angle
        if self.state == "running":
            self.counter.update(angle)

    def snapshot(self):
        seconds = self.elapsed
        if self.state == "running":
            seconds += self.clock() - self.running_since
        return {
            "training_status": self.state,
            "pose_status": self.counter.stage.lower(),
            "count": self.counter.count,
            "duration": int(seconds),
            "knee_angle": None if self.angle is None else round(self.angle, 1),
            "person_detected": self.angle is not None,
        }
