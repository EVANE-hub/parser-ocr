from __future__ import annotations

import asyncio
import signal

import aiohttp
from loguru import logger

from app.core.settings import get_settings
from app.repositories.task_repository import TaskRepository


class TaskScheduler:
    def __init__(
        self,
        litserve_url: str,
        monitor_interval: int = 300,
        health_check_interval: int = 900,
        stale_task_timeout: int = 60,
        cleanup_old_files_days: int = 7,
        cleanup_old_records_days: int = 0,
    ) -> None:
        settings = get_settings()
        self.repository = TaskRepository(settings.database_path)
        self.litserve_url = litserve_url
        self.monitor_interval = monitor_interval
        self.health_check_interval = health_check_interval
        self.stale_task_timeout = stale_task_timeout
        self.cleanup_old_files_days = cleanup_old_files_days
        self.cleanup_old_records_days = cleanup_old_records_days
        self.running = True

    async def check_worker_health(self, session: aiohttp.ClientSession) -> dict | None:
        health_url = self.litserve_url.replace("/predict", "/health")
        try:
            async with session.get(
                health_url,
                timeout=aiohttp.ClientTimeout(total=10),
            ) as resp:
                if resp.status == 200:
                    return await resp.json()
                return None
        except Exception:
            return None

    def _do_periodic_maintenance(self, stale_cycles: int, cleanup_cycles: int) -> tuple[int, int]:
        stale_cycles += 1
        if stale_cycles * self.monitor_interval >= self.stale_task_timeout * 60:
            stale_cycles = 0
            self.repository.reset_stale_tasks(self.stale_task_timeout)

        cleanup_cycles += 1
        cleanup_interval = (24 * 3600) / self.monitor_interval
        if cleanup_cycles >= cleanup_interval:
            cleanup_cycles = 0
            if self.cleanup_old_files_days > 0:
                self.repository.cleanup_old_task_files(self.cleanup_old_files_days)
            if self.cleanup_old_records_days > 0:
                self.repository.cleanup_old_task_records(self.cleanup_old_records_days)

        return stale_cycles, cleanup_cycles

    async def schedule_loop(self) -> None:
        health_cycles = 0
        stale_cycles = 0
        cleanup_cycles = 0

        async with aiohttp.ClientSession() as session:
            while self.running:
                try:
                    stats = self.repository.get_queue_stats()
                    if stats.get("pending", 0) > 0 or stats.get("processing", 0) > 0:
                        logger.info(f"Queue stats: {stats}")

                    health_cycles += 1
                    if health_cycles * self.monitor_interval >= self.health_check_interval:
                        health_cycles = 0
                        health = await self.check_worker_health(session)
                        logger.info(f"Worker health: {health if health else 'unavailable'}")

                    stale_cycles, cleanup_cycles = self._do_periodic_maintenance(stale_cycles, cleanup_cycles)
                    await asyncio.sleep(self.monitor_interval)
                except Exception as exc:
                    logger.error(f"Scheduler error: {exc}")
                    await asyncio.sleep(self.monitor_interval)

    def start(self) -> None:
        logger.info(
            "Scheduler start litserve_url='{}' db='{}' monitor={}s health={}s",
            self.litserve_url,
            self.repository.db_path,
            self.monitor_interval,
            self.health_check_interval,
        )

        def _stop(_sig: int, _frame: object) -> None:
            self.running = False

        signal.signal(signal.SIGINT, _stop)
        signal.signal(signal.SIGTERM, _stop)
        asyncio.run(self.schedule_loop())
