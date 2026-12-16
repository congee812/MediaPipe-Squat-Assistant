"""本地单用户服务。运行 python -m backend.app 后访问 http://127.0.0.1:5001/。"""

import argparse
from pathlib import Path
import sqlite3
from time import monotonic

from flask import Flask, Response, request

from .database import DEFAULT_DB, Database
from .training import Conflict, Training
from .video_stream import VideoStream

FRONTEND = Path(__file__).resolve().parents[1] / "frontend"


def create_app(db_path=DEFAULT_DB, camera_index=0, *, clock=monotonic):
    app = Flask(__name__, static_folder=str(FRONTEND), static_url_path="/frontend")
    app.config["TRUSTED_HOSTS"] = ["127.0.0.1", "localhost"]
    database = Database(db_path)
    training = Training(database, clock)
    stream = VideoStream(training, camera_index)
    app.extensions.update(database=database, training=training, stream=stream)

    @app.before_request
    def check_origin():
        if request.path.startswith("/api/"):
            origin = request.headers.get("Origin")
            source = request.headers.get("Sec-Fetch-Site")
            if (origin and origin != request.host_url.rstrip("/")) or source not in (
                    None, "none", "same-origin"):
                return {"error": "仅允许从本机训练页访问。"}, 403

    @app.after_request
    def local_only(response):
        response.headers["Cross-Origin-Resource-Policy"] = "same-origin"
        response.headers["X-Frame-Options"] = "DENY"
        if request.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.errorhandler(Conflict)
    def conflict(error):
        return {"error": str(error)}, 409

    @app.errorhandler(sqlite3.Error)
    def database_error(error):
        app.logger.exception("训练记录读写失败")
        return {"error": "无法读写训练记录，请检查磁盘空间和目录权限后重试。"}, 503

    @app.get("/")
    def index():
        return app.send_static_file("index.html")

    @app.get("/api/health")
    def health():
        return {"status": "ok"}

    @app.get("/api/status")
    def status():
        return stream.snapshot()

    @app.get("/api/history")
    def history():
        return {"records": database.history()}

    @app.get("/api/video")
    def video():
        return Response(stream.frames(), content_type="multipart/x-mixed-replace; boundary=frame")

    for action in ("open", "close", "start", "pause", "resume", "stop"):
        prefix = "/api/camera/" if action in ("open", "close") else "/api/"
        app.add_url_rule(prefix + action, endpoint=action, view_func=stream.command,
                         defaults={"action": action}, methods=["POST"])

    return app


def main():
    parser = argparse.ArgumentParser(description="启动本机深蹲训练网页")
    parser.add_argument("--port", type=int, default=5001, help="本地端口")
    parser.add_argument("--camera", type=int, default=0, help="摄像头编号")
    args = parser.parse_args()
    app = create_app(camera_index=args.camera)
    try:
        app.run(host="127.0.0.1", port=args.port, threaded=True, debug=False, use_reloader=False)
    finally:
        app.extensions["stream"].shutdown()


if __name__ == "__main__":
    main()
