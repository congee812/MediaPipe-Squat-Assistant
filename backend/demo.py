"""从项目根目录运行 python -m backend.demo。"""

import argparse
from contextlib import closing
from time import monotonic

import cv2

from .camera import open_camera, read_frame
from .pose_detector import PoseDetector, draw_skeleton, select_leg
from .squat_counter import SquatCounter

WINDOW = "Squat Assistant"


def dashboard(frame, mode, counter, side, angle, fps):
    """把状态栏放在画面外，避免遮住人体关键点。"""
    scale = min(1.0, frame.shape[1] / 760)
    line = round(scale * 36)
    view = cv2.copyMakeBorder(frame, 2 * line, line, 0, 0, cv2.BORDER_CONSTANT,
                              value=(36, 26, 18))
    knee = "--" if angle is None else f"{angle:.0f} deg ({side})"
    status = f"{mode}     Reps {counter.count}     Knee {knee}     FPS {fps:.0f}"
    if angle is None:
        hint = "Step into view: show hip, knee and ankle"
    elif mode == "RUNNING":
        hint = {"WAITING": "Stand upright", "STANDING": "Standing - squat down",
                "BOTTOM": "Bottom - stand up"}[counter.stage]
    else:
        hint = "Press S to start" if mode == "PREVIEW" else "Press P to resume"

    for text, y, color in [
        (status, line, (255, 255, 255)),
        (hint, 2 * line, (75, 220, 235)),
        ("S Start    P Pause / Resume    Q Quit", len(view), (240, 215, 200)),
    ]:
        cv2.putText(view, text, (line // 2, y - line // 4), cv2.FONT_HERSHEY_SIMPLEX,
                    scale * 0.78, color, 1 if scale < 0.8 else 2, cv2.LINE_AA)
    return view


def run(camera_index=0):
    mode = "PREVIEW"
    counter = SquatCounter()
    side = None
    with closing(PoseDetector()) as detector, open_camera(camera_index) as camera:
        last = monotonic()
        fps = 0.0
        try:
            while True:
                frame = read_frame(camera)
                points = detector.detect(frame)
                previous = side
                side, angle = select_leg(points, previous)
                if side != previous:
                    counter.reset_motion()
                if mode == "RUNNING":
                    counter.update(angle)
                draw_skeleton(frame, points, side)
                now = monotonic()
                rate = 1 / max(now - last, 1e-6)
                fps = 0.9 * fps + 0.1 * rate if fps else rate
                last = now
                cv2.imshow(WINDOW, dashboard(frame, mode, counter, side, angle, fps))
                key = cv2.waitKey(1) & 0xFF
                if key in (ord("q"), ord("Q"), 27):
                    break
                if cv2.getWindowProperty(WINDOW, cv2.WND_PROP_VISIBLE) < 1:
                    break
                if key in (ord("s"), ord("S")) and mode == "PREVIEW":
                    mode = "RUNNING"
                elif key in (ord("p"), ord("P")) and mode != "PREVIEW":
                    mode = "PAUSED" if mode == "RUNNING" else "RUNNING"
                    counter.reset_motion()
        finally:
            cv2.destroyAllWindows()


def main():
    parser = argparse.ArgumentParser(description="深蹲演示，按 S 开始，P 暂停或继续，Q 退出。")
    parser.add_argument("--camera", type=int, default=0, help="摄像头编号，默认 0")
    args = parser.parse_args()
    try:
        run(args.camera)
    except (OSError, RuntimeError, cv2.error) as error:
        parser.exit(1, f"深蹲演示无法继续：{error}\n")
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
