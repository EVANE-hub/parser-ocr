from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, FastAPI, File, Form, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.models.schemas import (
    CleanupResponse,
    QueueStatsResponse,
    ResetStaleResponse,
    SubmitTaskResponse,
    TaskListResponse,
    TaskOptions,
    TaskStatusResponse,
)
from app.services.task_service import TaskService


def build_router(task_service: TaskService) -> APIRouter:
    router = APIRouter(prefix="/api/v1")

    @router.post("/tasks/submit")
    async def submit_task(
        file: Annotated[UploadFile, File(...)],
        backend: Annotated[str, Form()] = "pipeline",
        lang: Annotated[str, Form()] = "fr",
        method: Annotated[str, Form()] = "auto",
        formula_enable: Annotated[bool, Form()] = True,
        table_enable: Annotated[bool, Form()] = True,
        priority: Annotated[int, Form()] = 0,
    ) -> SubmitTaskResponse:
        options = TaskOptions(
            lang=lang,
            method=method,
            formula_enable=formula_enable,
            table_enable=table_enable,
        )
        payload = await task_service.submit_task(file=file, backend=backend, options=options, priority=priority)
        return SubmitTaskResponse(**payload)

    @router.get("/tasks/{task_id}")
    async def get_task_status(
        task_id: str,
        upload_images: Annotated[bool, Query()] = False,
    ) -> TaskStatusResponse:
        return TaskStatusResponse(**task_service.task_status(task_id, upload_images))

    @router.get("/tasks/{task_id}/data")
    async def get_task_data(
        task_id: str,
        include_fields: Annotated[
            str,
            Query(
                description=(
                    "Champs: md,content_list,middle_json,model_output,images,layout_pdf,span_pdf,origin_pdf"
                ),
            ),
        ] = "md,content_list,middle_json,model_output,images",
        upload_images: Annotated[bool, Query()] = False,
        include_metadata: Annotated[bool, Query()] = True,
    ) -> dict:
        return task_service.task_data(task_id, include_fields, upload_images, include_metadata)

    @router.delete("/tasks/{task_id}")
    async def cancel_task(task_id: str) -> dict:
        return task_service.cancel_task(task_id)

    @router.get("/queue/stats")
    async def queue_stats() -> QueueStatsResponse:
        return QueueStatsResponse(**task_service.queue_stats())

    @router.get("/queue/tasks")
    async def list_tasks(
        status: Annotated[
            str | None,
            Query(description="pending/processing/completed/failed/cancelled"),
        ] = None,
        limit: Annotated[int, Query(le=1000)] = 100,
    ) -> TaskListResponse:
        return TaskListResponse(**task_service.list_tasks(status=status, limit=limit))

    @router.post("/admin/cleanup")
    async def cleanup_old_tasks(
        files_days: Annotated[int, Query(ge=0)] = 7,
        records_days: Annotated[int, Query(ge=0)] = 0,
    ) -> CleanupResponse:
        return CleanupResponse(**task_service.cleanup_old_tasks(files_days, records_days))

    @router.post("/admin/reset-stale")
    async def reset_stale_tasks(timeout_minutes: Annotated[int, Query(ge=1)] = 60) -> ResetStaleResponse:
        return ResetStaleResponse(**task_service.reset_stale(timeout_minutes))

    @router.get("/health", response_model=None)
    async def health_check() -> JSONResponse:
        try:
            stats = task_service.queue_stats().get("stats", {})
            return JSONResponse(
                {
                    "status": "healthy",
                    "timestamp": datetime.now().isoformat(),
                    "database": "connected",
                    "queue_stats": stats,
                }
            )
        except Exception as exc:
            return JSONResponse(status_code=503, content={"status": "unhealthy", "error": str(exc)})

    return router


def configure_app(app: FastAPI, task_service: TaskService) -> None:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(build_router(task_service))
