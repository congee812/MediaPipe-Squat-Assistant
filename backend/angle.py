"""用同一像素坐标系中的三个点计算夹角。"""

from math import atan2, degrees, hypot, isfinite


def calculate_angle(a, b, c) -> float | None:
    """返回 ∠ABC 的角度。重合或无效关键点不能当作深蹲。"""
    ux, uy = a[0] - b[0], a[1] - b[1]
    vx, vy = c[0] - b[0], c[1] - b[1]
    if not all(map(isfinite, (ux, uy, vx, vy))):
        return None
    if min(hypot(ux, uy), hypot(vx, vy)) < 1e-6:
        return None
    # 叉积的绝对值和点积分别对应正弦和余弦，取 0 到 180 度。
    return degrees(atan2(abs(ux * vy - uy * vx), ux * vx + uy * vy))
