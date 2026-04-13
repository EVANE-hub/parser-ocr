from __future__ import annotations

import json
import os
import signal
import socket
import sys
import threading
import time
from pathlib import Path
from typing import Any

import litserve as ls
from loguru import logger

from app.core.settings import get_settings


class MinerUWorkerAPI(ls.LitAPI):
    PDF_IMAGE_FORMATS = {".pdf", ".png", ".jpg", ".jpeg", ".bmp", ".tiff", ".tif", ".webp"}

    def __init__(self, poll_interval: float = 0.5, enable_worker_loop: bool = True) -> None:
        super().__init__()
        self.poll_interval = poll_interval
        self.enable_worker_loop = enable_worker_loop
        self.worker_id: str | None = None
        self.running = False
        self.worker_thread: threading.Thread | None = None
        # Initialized in setup() to avoid pickling issues with spawn
        self.output_dir: Path | None = None
        self.repository: Any = None
        self.markitdown: Any = None

    def _build_worker_id(self, device: str) -> str:
        return f"tianshu-{socket.gethostname()}-{device}-{os.getpid()}"

    def _configure_device(self, device: str) -> str:
        if device not in {"auto", "cpu"} and ":" in str(device):
            device_id = str(device).split(":")[-1]
            os.environ["CUDA_VISIBLE_DEVICES"] = device_id
            os.environ["MINERU_DEVICE_MODE"] = "cuda:0"
            return os.environ["MINERU_DEVICE_MODE"]

        if os.getenv("MINERU_DEVICE_MODE") is None:
            from mineru.utils.config_reader import get_device
            os.environ["MINERU_DEVICE_MODE"] = device if device != "auto" else get_device()
        return os.environ["MINERU_DEVICE_MODE"]

    def _configure_vram(self, device_mode: str) -> None:
        if os.getenv("MINERU_VIRTUAL_VRAM_SIZE") is not None:
            return
        from mineru.utils.model_utils import get_vram

        if device_mode.startswith(("cuda", "npu")):
            try:
                os.environ["MINERU_VIRTUAL_VRAM_SIZE"] = str(get_vram(device_mode))
            except Exception:
                os.environ["MINERU_VIRTUAL_VRAM_SIZE"] = "8"
        else:
            os.environ["MINERU_VIRTUAL_VRAM_SIZE"] = "1"

    @staticmethod
    def _patch_torch_load() -> None:
        """Patch torch.load to use weights_only=False by default.

        doclayout_yolo 0.0.4 calls torch.load without weights_only, which
        breaks on PyTorch >= 2.6 where the default changed to True.
        The checkpoint files come from a trusted source (HuggingFace cache).
        """
        import torch

        _original_load = torch.load

        def _patched_load(f, map_location=None, pickle_module=None, **kwargs):
            kwargs.setdefault("weights_only", False)
            return _original_load(f, map_location=map_location, pickle_module=pickle_module, **kwargs)

        torch.load = _patched_load

    def setup(self, device: str) -> None:
        # Heavy imports and object creation deferred here so the parent
        # process never holds unpicklable ONNX / SQLite objects.
        self._patch_torch_load()

        from app.repositories.task_repository import TaskRepository

        settings = get_settings()
        self.output_dir = settings.output_dir
        self.repository = TaskRepository(settings.database_path)

        try:
            from markitdown import MarkItDown
            self.markitdown = MarkItDown()
        except ImportError:
            self.markitdown = None

        self.worker_id = self._build_worker_id(str(device))
        device_mode = self._configure_device(str(device))
        self._configure_vram(device_mode)

        if self.enable_worker_loop:
            self.running = True
            self.worker_thread = threading.Thread(target=self._worker_loop, daemon=True)
            self.worker_thread.start()

        logger.info(
            "Worker ready worker_id={} device={} db='{}' output='{}' worker_loop={}",
            self.worker_id,
            device_mode,
            self.repository.db_path,
            self.output_dir,
            self.enable_worker_loop,
        )

    def teardown(self) -> None:
        if not self.enable_worker_loop or not self.worker_thread:
            return
        self.running = False
        self.worker_thread.join(timeout=self.poll_interval * 2)

    def _worker_loop(self) -> None:
        while self.running:
            try:
                task = self.repository.get_next_task(self.worker_id or "unknown")
                if not task:
                    time.sleep(self.poll_interval)
                    continue
                logger.info(
                    "Worker {} picked task_id={} file='{}' backend='{}' priority={}",
                    self.worker_id,
                    task.get("task_id"),
                    task.get("file_name"),
                    task.get("backend"),
                    task.get("priority"),
                )
                self._process_task(task)
            except Exception as exc:
                logger.error(f"Worker loop error: {exc}")
                time.sleep(self.poll_interval)

    def _infer_file_type(self, file_path: str) -> str:
        return "pdf_image" if Path(file_path).suffix.lower() in self.PDF_IMAGE_FORMATS else "markitdown"

    def _parse_with_mineru(
        self,
        file_path: Path,
        file_name: str,
        backend: str,
        options: dict[str, Any],
        output_path: Path,
    ) -> None:
        from mineru.cli.common import do_parse, read_fn
        from mineru.utils.model_utils import clean_memory

        pdf_bytes = read_fn(file_path)
        try:
            do_parse(
                output_dir=str(output_path),
                pdf_file_names=[Path(file_name).stem],
                pdf_bytes_list=[pdf_bytes],
                p_lang_list=[options.get("lang", "ch")],
                backend=backend,
                parse_method=options.get("method", "auto"),
                formula_enable=options.get("formula_enable", True),
                table_enable=options.get("table_enable", True),
            )
        finally:
            clean_memory()

    def _parse_with_markitdown(self, file_path: Path, file_name: str, output_path: Path) -> None:
        if not self.markitdown:
            raise RuntimeError("markitdown is not available")
        result = self.markitdown.convert(str(file_path))
        (output_path / f"{Path(file_name).stem}.md").write_text(result.text_content, encoding="utf-8")

    def _process_task(self, task: dict[str, Any]) -> None:
        task_id = task["task_id"]
        file_path = Path(task["file_path"])
        output_path = self.output_dir / task_id
        output_path.mkdir(parents=True, exist_ok=True)

        try:
            options = json.loads(task["options"])
            file_type = self._infer_file_type(str(file_path))
            logger.info(
                "Start processing task_id={} worker_id={} file_type={} output='{}'",
                task_id,
                self.worker_id,
                file_type,
                output_path,
            )
            if file_type == "pdf_image":
                self._parse_with_mineru(file_path, task["file_name"], task["backend"], options, output_path)
            else:
                self._parse_with_markitdown(file_path, task["file_name"], output_path)
            self.repository.update_task_status(
                task_id,
                "completed",
                result_path=str(output_path),
                worker_id=self.worker_id,
            )
            logger.info("Task completed task_id={} worker_id={} result='{}'", task_id, self.worker_id, output_path)
        except Exception as exc:
            self.repository.update_task_status(
                task_id,
                "failed",
                error_message=str(exc),
                worker_id=self.worker_id,
            )
            logger.exception("Task failed task_id={} worker_id={} error={}", task_id, self.worker_id, exc)
            raise
        finally:
            if file_path.exists():
                file_path.unlink()

    def decode_request(self, request: dict[str, Any]) -> str:
        return request.get("action", "poll")

    def predict(self, action: str) -> dict[str, Any]:
        if action == "health":
            return {
                "status": "healthy",
                "worker_id": self.worker_id,
                "worker_loop_enabled": self.enable_worker_loop,
                "worker_running": self.running,
                "queue_stats": self.repository.get_queue_stats(),
            }
        if action == "poll" and not self.enable_worker_loop:
            task = self.repository.get_next_task(self.worker_id or "unknown")
            if not task:
                return {"status": "idle", "message": "No pending tasks", "worker_id": self.worker_id}
            self._process_task(task)
            return {"status": "completed", "task_id": task["task_id"], "worker_id": self.worker_id}
        return {"status": "auto_mode", "worker_id": self.worker_id, "worker_running": self.running}

    def encode_response(self, response: dict[str, Any]) -> dict[str, Any]:
        return response


def start_litserve_workers(
    accelerator: str = "auto",
    devices: str | list[int] = "auto",
    workers_per_device: int = 1,
    port: int = 9000,
    poll_interval: float = 0.5,
    enable_worker_loop: bool = True,
) -> None:
    api = MinerUWorkerAPI(poll_interval=poll_interval, enable_worker_loop=enable_worker_loop)
    server = ls.LitServer(
        api,
        accelerator=accelerator,
        devices=devices,
        workers_per_device=workers_per_device,
        timeout=False,
    )

    def _shutdown(_signum: int, _frame: object) -> None:
        api.teardown()
        sys.exit(0)

    signal.signal(signal.SIGINT, _shutdown)
    signal.signal(signal.SIGTERM, _shutdown)
    server.run(port=port, generate_client_file=False)
