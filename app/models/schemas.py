from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class TaskOptions(BaseModel):
    lang: str = "fr"
    method: str = "auto"
    formula_enable: bool = True
    table_enable: bool = True


class SubmitTaskResponse(BaseModel):
    success: bool = True
    task_id: str
    status: str
    message: str
    file_name: str
    created_at: datetime


class TaskStatusResponse(BaseModel):
    success: bool = True
    task_id: str
    status: str
    file_name: str
    backend: str
    priority: int
    error_message: str | None = None
    created_at: datetime | str | None = None
    started_at: datetime | str | None = None
    completed_at: datetime | str | None = None
    worker_id: str | None = None
    retry_count: int = 0
    message: str | None = None
    data: dict[str, Any] | None = None


class QueueStatsResponse(BaseModel):
    success: bool = True
    stats: dict[str, int]
    total: int
    timestamp: datetime


class TaskListResponse(BaseModel):
    success: bool = True
    count: int
    tasks: list[dict[str, Any]]


class CleanupResponse(BaseModel):
    success: bool = True
    deleted_count: int = Field(ge=0)
    message: str


class ResetStaleResponse(BaseModel):
    success: bool = True
    reset_count: int = Field(ge=0)
    message: str
