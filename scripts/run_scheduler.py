from __future__ import annotations

import argparse

from app.scheduler.task_scheduler import TaskScheduler


def main() -> None:
    parser = argparse.ArgumentParser(description="Run task scheduler")
    parser.add_argument("--litserve-url", type=str, default="http://localhost:9000/predict")
    parser.add_argument("--monitor-interval", type=int, default=300)
    parser.add_argument("--health-check-interval", type=int, default=900)
    parser.add_argument("--stale-task-timeout", type=int, default=60)
    parser.add_argument("--cleanup-old-files-days", type=int, default=7)
    parser.add_argument("--cleanup-old-records-days", type=int, default=0)
    args = parser.parse_args()

    scheduler = TaskScheduler(
        litserve_url=args.litserve_url,
        monitor_interval=args.monitor_interval,
        health_check_interval=args.health_check_interval,
        stale_task_timeout=args.stale_task_timeout,
        cleanup_old_files_days=args.cleanup_old_files_days,
        cleanup_old_records_days=args.cleanup_old_records_days,
    )
    scheduler.start()


if __name__ == "__main__":
    main()
