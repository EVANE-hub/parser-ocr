from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from loguru import logger


class TaskRepository:
    def __init__(self, db_path: Path | str) -> None:
        self.db_path = str(db_path)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, check_same_thread=False, timeout=30.0)
        conn.row_factory = sqlite3.Row
        return conn

    @contextmanager
    def _cursor(self):
        conn = self._connect()
        cursor = conn.cursor()
        try:
            yield cursor
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._cursor() as cursor:
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS tasks (
                    task_id TEXT PRIMARY KEY,
                    file_name TEXT NOT NULL,
                    file_path TEXT,
                    status TEXT DEFAULT 'pending',
                    priority INTEGER DEFAULT 0,
                    backend TEXT DEFAULT 'pipeline',
                    options TEXT,
                    result_path TEXT,
                    error_message TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    started_at TIMESTAMP,
                    completed_at TIMESTAMP,
                    worker_id TEXT,
                    retry_count INTEGER DEFAULT 0
                )
                """
            )
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_status ON tasks(status)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_priority ON tasks(priority DESC)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_created_at ON tasks(created_at)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_worker_id ON tasks(worker_id)")

    def create_task(
        self,
        file_name: str,
        file_path: str,
        backend: str,
        options: dict[str, Any],
        priority: int,
    ) -> str:
        task_id = str(uuid.uuid4())
        with self._cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO tasks (task_id, file_name, file_path, backend, options, priority)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (task_id, file_name, file_path, backend, json.dumps(options), priority),
            )
        logger.info("DB create task_id={} file='{}' backend='{}' priority={}", task_id, file_name, backend, priority)
        return task_id

    def get_next_task(self, worker_id: str, max_retries: int = 3) -> dict[str, Any] | None:
        for _ in range(max_retries):
            with self._cursor() as cursor:
                cursor.execute("BEGIN IMMEDIATE")
                cursor.execute(
                    """
                    SELECT * FROM tasks
                    WHERE status = 'pending'
                    ORDER BY priority DESC, created_at ASC
                    LIMIT 1
                    """
                )
                task = cursor.fetchone()
                if not task:
                    return None

                cursor.execute(
                    """
                    UPDATE tasks
                    SET status = 'processing', started_at = CURRENT_TIMESTAMP, worker_id = ?
                    WHERE task_id = ? AND status = 'pending'
                    """,
                    (worker_id, task["task_id"]),
                )
                if cursor.rowcount > 0:
                    logger.info("DB task claimed task_id={} worker_id={}", task["task_id"], worker_id)
                    return dict(task)
        return None

    def update_task_status(
        self,
        task_id: str,
        status: str,
        result_path: str | None = None,
        error_message: str | None = None,
        worker_id: str | None = None,
    ) -> bool:
        updates = ["status = ?"]
        params: list[Any] = [status]
        filters = ["task_id = ?"]
        filter_params: list[Any] = [task_id]

        if status in {"completed", "failed"}:
            updates.append("completed_at = CURRENT_TIMESTAMP")
            filters.append("status = 'processing'")
            if worker_id:
                filters.append("worker_id = ?")
                filter_params.append(worker_id)

        if result_path:
            updates.append("result_path = ?")
            params.append(result_path)
        if error_message:
            updates.append("error_message = ?")
            params.append(error_message)

        sql = f"UPDATE tasks SET {', '.join(updates)} WHERE {' AND '.join(filters)}"
        with self._cursor() as cursor:
            cursor.execute(sql, params + filter_params)
            if cursor.rowcount > 0:
                logger.info("DB update task_id={} status={} worker_id={}", task_id, status, worker_id)
            return cursor.rowcount > 0

    def get_task(self, task_id: str) -> dict[str, Any] | None:
        with self._cursor() as cursor:
            cursor.execute("SELECT * FROM tasks WHERE task_id = ?", (task_id,))
            task = cursor.fetchone()
            return dict(task) if task else None

    def get_queue_stats(self) -> dict[str, int]:
        with self._cursor() as cursor:
            cursor.execute("SELECT status, COUNT(*) as count FROM tasks GROUP BY status")
            return {row["status"]: row["count"] for row in cursor.fetchall()}

    def get_tasks(self, status: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        with self._cursor() as cursor:
            if status:
                cursor.execute(
                    "SELECT * FROM tasks WHERE status = ? ORDER BY created_at DESC LIMIT ?",
                    (status, limit),
                )
            else:
                cursor.execute("SELECT * FROM tasks ORDER BY created_at DESC LIMIT ?", (limit,))
            return [dict(row) for row in cursor.fetchall()]

    def reset_stale_tasks(self, timeout_minutes: int = 60) -> int:
        with self._cursor() as cursor:
            cursor.execute(
                """
                UPDATE tasks
                SET status = 'pending', worker_id = NULL, retry_count = retry_count + 1
                WHERE status = 'processing'
                  AND started_at < datetime('now', '-' || ? || ' minutes')
                """,
                (timeout_minutes,),
            )
            return cursor.rowcount

    def cleanup_old_task_files(self, days: int = 7) -> int:
        import shutil

        with self._cursor() as cursor:
            cursor.execute(
                """
                SELECT task_id, result_path FROM tasks
                WHERE completed_at < datetime('now', '-' || ? || ' days')
                  AND status IN ('completed', 'failed')
                  AND result_path IS NOT NULL
                """,
                (days,),
            )
            rows = cursor.fetchall()

            deleted = 0
            for row in rows:
                result_path = Path(row["result_path"])
                if result_path.exists() and result_path.is_dir():
                    shutil.rmtree(result_path, ignore_errors=True)
                    deleted += 1
                cursor.execute("UPDATE tasks SET result_path = NULL WHERE task_id = ?", (row["task_id"],))
            return deleted

    def cleanup_old_task_records(self, days: int = 30) -> int:
        with self._cursor() as cursor:
            cursor.execute(
                """
                DELETE FROM tasks
                WHERE completed_at < datetime('now', '-' || ? || ' days')
                  AND status IN ('completed', 'failed')
                """,
                (days,),
            )
            return cursor.rowcount
