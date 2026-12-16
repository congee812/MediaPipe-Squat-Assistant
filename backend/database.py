"""每次读写单独连接 SQLite，避免不同请求线程共享事务。"""

from contextlib import closing
from pathlib import Path
import sqlite3

DEFAULT_DB = Path(__file__).resolve().parents[1] / "records" / "training.db"


class Database:
    def __init__(self, path=DEFAULT_DB):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS training_records (
                    id INTEGER PRIMARY KEY,
                    start_time TEXT NOT NULL,
                    end_time TEXT NOT NULL,
                    squat_count INTEGER NOT NULL,
                    duration_seconds INTEGER NOT NULL
                )
            """)

    def save(self, start_time, end_time, squat_count, duration_seconds):
        with closing(sqlite3.connect(self.path, timeout=1)) as db, db:
            db.execute("""
                INSERT INTO training_records
                    (start_time, end_time, squat_count, duration_seconds)
                VALUES (?, ?, ?, ?)
            """, (start_time, end_time, squat_count, duration_seconds))

    def history(self):
        with closing(sqlite3.connect(self.path)) as db:
            db.row_factory = sqlite3.Row
            return [dict(row) for row in db.execute(
                "SELECT * FROM training_records ORDER BY id DESC"
            )]
