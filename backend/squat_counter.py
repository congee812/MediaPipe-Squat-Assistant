"""只在站立、下蹲、重新站立都得到确认后计数。"""

STAND_ANGLE = 160
BOTTOM_ANGLE = 100
CONFIRM_FRAMES = 3


class SquatCounter:
    def __init__(self):
        self.count = 0
        self.reset_motion()

    def reset_motion(self):
        """取消未完成动作，保留累计次数。"""
        self.stage = "WAITING"
        self._streak = 0

    def update(self, angle: float | None) -> int:
        if angle is None or not 0 <= angle <= 180:
            self.reset_motion()
            return self.count

        # 等待初始站姿和从蹲底起身，都需要确认站立。
        need_bottom = self.stage == "STANDING"
        reached = angle <= BOTTOM_ANGLE if need_bottom else angle >= STAND_ANGLE
        self._streak = self._streak + 1 if reached else 0
        if self._streak == CONFIRM_FRAMES:
            if self.stage == "BOTTOM":
                self.count += 1
            self.stage = "BOTTOM" if need_bottom else "STANDING"
            self._streak = 0
        return self.count
