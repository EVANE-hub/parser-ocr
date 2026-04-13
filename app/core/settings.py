from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _as_bool(value: str | None, default: bool) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    output_dir: Path
    database_path: Path
    api_host: str
    api_port: int
    worker_port: int
    minio_endpoint: str
    minio_access_key: str
    minio_secret_key: str
    minio_bucket: str
    minio_secure: bool


def get_settings() -> Settings:
    project_root = Path(__file__).resolve().parents[2]

    output_dir = Path(os.getenv("EDIFICE_OUTPUT_DIR", str(project_root / "output")))
    output_dir.mkdir(parents=True, exist_ok=True)

    db_path = Path(os.getenv("EDIFICE_DB_PATH", str(project_root / "mineru_tianshu.db")))

    return Settings(
        output_dir=output_dir,
        database_path=db_path,
        api_host=os.getenv("API_HOST", "127.0.0.1"),
        api_port=int(os.getenv("API_PORT", "8000")),
        worker_port=int(os.getenv("WORKER_PORT", "9000")),
        minio_endpoint=os.getenv("MINIO_ENDPOINT", ""),
        minio_access_key=os.getenv("MINIO_ACCESS_KEY", ""),
        minio_secret_key=os.getenv("MINIO_SECRET_KEY", ""),
        minio_bucket=os.getenv("MINIO_BUCKET", ""),
        minio_secure=_as_bool(os.getenv("MINIO_SECURE"), True),
    )
