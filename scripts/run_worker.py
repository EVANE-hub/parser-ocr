from __future__ import annotations

import argparse

from app.workers.litserve_worker import start_litserve_workers


def _parse_devices(value: str) -> str | list[int]:
    if value == "auto":
        return value
    try:
        return [int(v) for v in value.split(",")]
    except Exception:
        return "auto"


def main() -> None:
    parser = argparse.ArgumentParser(description="Run LitServe workers")
    parser.add_argument("--accelerator", default="auto", choices=["auto", "cuda", "cpu", "mps"])
    parser.add_argument("--devices", default="auto")
    parser.add_argument("--workers-per-device", type=int, default=1)
    parser.add_argument("--port", type=int, default=9000)
    parser.add_argument("--poll-interval", type=float, default=0.5)
    parser.add_argument("--disable-worker-loop", action="store_true")
    args = parser.parse_args()

    start_litserve_workers(
        accelerator=args.accelerator,
        devices=_parse_devices(args.devices),
        workers_per_device=args.workers_per_device,
        port=args.port,
        poll_interval=args.poll_interval,
        enable_worker_loop=not args.disable_worker_loop,
    )


if __name__ == "__main__":
    main()
