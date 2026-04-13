from __future__ import annotations

import argparse
import os
import signal
import subprocess
import sys
import time


class Launcher:
    def __init__(self) -> None:
        self.processes: list[tuple[str, subprocess.Popen]] = []

    def _spawn(self, name: str, cmd: list[str], env: dict[str, str] | None = None) -> None:
        proc = subprocess.Popen(cmd, env=env)
        self.processes.append((name, proc))

    def start(self, api_port: int, worker_port: int, accelerator: str, devices: str, workers_per_device: int) -> None:
        env = os.environ.copy()
        env["API_PORT"] = str(api_port)

        self._spawn("api", [sys.executable, "-m", "scripts.run_api"], env=env)
        time.sleep(2)
        self._spawn(
            "worker",
            [
                sys.executable,
                "-m",
                "scripts.run_worker",
                "--accelerator",
                accelerator,
                "--devices",
                devices,
                "--workers-per-device",
                str(workers_per_device),
                "--port",
                str(worker_port),
            ],
        )
        time.sleep(3)
        self._spawn(
            "scheduler",
            [
                sys.executable,
                "-m",
                "scripts.run_scheduler",
                "--litserve-url",
                f"http://localhost:{worker_port}/predict",
            ],
        )

    def stop(self, _sig: int | None = None, _frame: object | None = None) -> None:
        for _, proc in self.processes:
            if proc.poll() is None:
                proc.terminate()
        for _, proc in self.processes:
            if proc.poll() is None:
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    proc.kill()
        sys.exit(0)

    def wait(self) -> None:
        try:
            while True:
                for name, proc in self.processes:
                    if proc.poll() is not None:
                        raise RuntimeError(f"{name} exited unexpectedly")
                time.sleep(1)
        except KeyboardInterrupt:
            self.stop()


def main() -> None:
    parser = argparse.ArgumentParser(description="Start all services")
    parser.add_argument("--api-port", type=int, default=8000)
    parser.add_argument("--worker-port", type=int, default=9000)
    parser.add_argument("--accelerator", type=str, default="auto", choices=["auto", "cuda", "cpu", "mps"])
    parser.add_argument("--devices", type=str, default="auto")
    parser.add_argument("--workers-per-device", type=int, default=1)
    args = parser.parse_args()

    launcher = Launcher()
    signal.signal(signal.SIGINT, launcher.stop)
    signal.signal(signal.SIGTERM, launcher.stop)
    launcher.start(args.api_port, args.worker_port, args.accelerator, args.devices, args.workers_per_device)
    launcher.wait()


if __name__ == "__main__":
    main()
