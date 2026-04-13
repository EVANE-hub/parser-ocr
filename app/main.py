from __future__ import annotations

from fastapi import FastAPI
from loguru import logger

from app.controllers.tasks_controller import configure_app
from app.core.settings import get_settings
from app.repositories.task_repository import TaskRepository
from app.services.file_storage_service import FileStorageService
from app.services.result_service import ResultService
from app.services.task_service import TaskService


def create_app() -> FastAPI:
    settings = get_settings()
    logger.info(
        "API config db='{}' output='{}' api={}:{} worker_port={}",
        settings.database_path,
        settings.output_dir,
        settings.api_host,
        settings.api_port,
        settings.worker_port,
    )
    repository = TaskRepository(settings.database_path)
    result_service = ResultService(settings)
    task_service = TaskService(repository, FileStorageService(), result_service)

    app = FastAPI(
        title="File Parser API",
        description="Service de parsing de documents multi-GPU",
        version="2.0.0",
    )

    @app.get("/")
    async def root() -> dict[str, str]:
        return {
            "service": "File Parser API",
            "version": "2.0.0",
            "description": "Service de parsing de documents multi-GPU",
            "docs": "/docs",
        }

    configure_app(app, task_service)
    return app


app = create_app()
