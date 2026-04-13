from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import HTTPException, UploadFile
from loguru import logger

from app.models.schemas import TaskOptions
from app.repositories.task_repository import TaskRepository
from app.services.file_storage_service import FileStorageService
from app.services.result_service import ResultService


class TaskService:
    def __init__(
        self,
        repository: TaskRepository,
        storage: FileStorageService,
        result_service: ResultService,
    ) -> None:
        self.repository = repository
        self.storage = storage
        self.result_service = result_service

    async def submit_task(
        self,
        file: UploadFile,
        backend: str,
        options: TaskOptions,
        priority: int,
    ) -> dict[str, Any]:
        logger.info(
            "Submit task request file='{}' backend='{}' priority={} method='{}' lang='{}'",
            file.filename,
            backend,
            priority,
            options.method,
            options.lang,
        )
        temp_path = await self.storage.save_upload_temp(file)
        task_id = self.repository.create_task(
            file_name=file.filename or temp_path.name,
            file_path=str(temp_path),
            backend=backend,
            options=options.model_dump(),
            priority=priority,
        )
        logger.info("Task queued task_id={} file='{}' temp_path='{}'", task_id, file.filename, temp_path)
        return {
            "success": True,
            "task_id": task_id,
            "status": "pending",
            "message": "Task submitted successfully",
            "file_name": file.filename or temp_path.name,
            "created_at": datetime.now(),
        }

    def _task_or_404(self, task_id: str) -> dict[str, Any]:
        task = self.repository.get_task(task_id)
        if not task:
            raise HTTPException(status_code=404, detail="Task not found")
        return task

    def task_status(self, task_id: str, upload_images: bool) -> dict[str, Any]:
        task = self._task_or_404(task_id)
        response = {
            "success": True,
            "task_id": task_id,
            "status": task["status"],
            "file_name": task["file_name"],
            "backend": task["backend"],
            "priority": task["priority"],
            "error_message": task["error_message"],
            "created_at": task["created_at"],
            "started_at": task["started_at"],
            "completed_at": task["completed_at"],
            "worker_id": task["worker_id"],
            "retry_count": task["retry_count"],
        }

        if task["status"] != "completed":
            return response

        result_path = task.get("result_path")
        if not result_path:
            response["data"] = None
            response["message"] = "Task completed but result files have been cleaned up"
            return response

        result_dir = Path(result_path)
        if not result_dir.exists():
            response["data"] = None
            response["message"] = "Result directory does not exist"
            return response

        data = self.result_service.task_data(
            result_dir=result_dir,
            include_fields="md,images",
            upload_images=upload_images,
            include_metadata=False,
        )
        markdown = data.get("markdown", {})
        response["data"] = {
            "markdown_file": markdown.get("file_name"),
            "content": markdown.get("content", ""),
            "images_uploaded": upload_images,
            "has_images": bool(data.get("images", {}).get("count", 0)) if not upload_images else None,
        }
        return response

    def task_data(
        self,
        task_id: str,
        include_fields: str,
        upload_images: bool,
        include_metadata: bool,
    ) -> dict[str, Any]:
        task = self._task_or_404(task_id)
        response = {
            "success": True,
            "task_id": task_id,
            "status": task["status"],
            "file_name": task["file_name"],
            "backend": task["backend"],
            "created_at": task["created_at"],
            "completed_at": task["completed_at"],
        }
        if task["status"] != "completed":
            response["message"] = f"Task is in {task['status']} status, data not available yet"
            return response
        if not task.get("result_path"):
            response["message"] = "Task completed but result files have been cleaned up"
            return response

        result_dir = Path(task["result_path"])
        if not result_dir.exists():
            response["message"] = "Result directory does not exist"
            return response

        response["data"] = self.result_service.task_data(
            result_dir=result_dir,
            include_fields=include_fields,
            upload_images=upload_images,
            include_metadata=include_metadata,
        )
        return response

    def cancel_task(self, task_id: str) -> dict[str, Any]:
        task = self._task_or_404(task_id)
        if task["status"] != "pending":
            raise HTTPException(status_code=400, detail=f"Cannot cancel task in {task['status']} status")

        self.repository.update_task_status(task_id, "cancelled")
        file_path = Path(task["file_path"])
        if file_path.exists():
            file_path.unlink()
        return {"success": True, "message": "Task cancelled successfully"}

    def queue_stats(self) -> dict[str, Any]:
        stats = self.repository.get_queue_stats()
        return {
            "success": True,
            "stats": stats,
            "total": sum(stats.values()),
            "timestamp": datetime.now(),
        }

    def list_tasks(self, status: str | None, limit: int) -> dict[str, Any]:
        tasks = self.repository.get_tasks(status=status, limit=limit)
        return {"success": True, "count": len(tasks), "tasks": tasks}

    def cleanup_old_tasks(self, files_days: int, records_days: int) -> dict[str, Any]:
        deleted_files = self.repository.cleanup_old_task_files(days=files_days) if files_days > 0 else 0
        deleted_records = (
            self.repository.cleanup_old_task_records(days=records_days) if records_days > 0 else 0
        )
        return {
            "success": True,
            "deleted_count": deleted_files + deleted_records,
            "message": (
                f"Cleanup done: {deleted_files} result dirs removed, {deleted_records} DB records removed"
            ),
        }

    def reset_stale(self, timeout_minutes: int) -> dict[str, Any]:
        count = self.repository.reset_stale_tasks(timeout_minutes)
        return {
            "success": True,
            "reset_count": count,
            "message": f"Reset tasks processing for more than {timeout_minutes} minutes",
        }
