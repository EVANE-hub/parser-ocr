from __future__ import annotations

import json
import re
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from loguru import logger
from minio import Minio

from app.core.settings import Settings


class ResultService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def _has_minio(self) -> bool:
        return bool(
            self.settings.minio_endpoint
            and self.settings.minio_access_key
            and self.settings.minio_secret_key
            and self.settings.minio_bucket
        )

    def _minio_client(self) -> Minio:
        return Minio(
            endpoint=self.settings.minio_endpoint,
            access_key=self.settings.minio_access_key,
            secret_key=self.settings.minio_secret_key,
            secure=self.settings.minio_secure,
        )

    def _file_metadata(self, file_path: Path) -> dict[str, Any] | None:
        if not file_path.exists():
            return None
        stat = file_path.stat()
        return {
            "size": stat.st_size,
            "created_at": datetime.fromtimestamp(stat.st_ctime).isoformat(),
            "modified_at": datetime.fromtimestamp(stat.st_mtime).isoformat(),
        }

    def _read_json(self, file_path: Path) -> Any | None:
        try:
            return json.loads(file_path.read_text(encoding="utf-8"))
        except Exception as exc:
            logger.error(f"Failed to read JSON {file_path}: {exc}")
            return None

    def _upload_image(self, image_path: Path) -> str | None:
        if not self._has_minio():
            return None
        try:
            object_name = f"images/{uuid.uuid4()}{image_path.suffix}"
            client = self._minio_client()
            client.fput_object(
                bucket_name=self.settings.minio_bucket,
                object_name=object_name,
                file_path=str(image_path),
            )
            scheme = "https" if self.settings.minio_secure else "http"
            return f"{scheme}://{self.settings.minio_endpoint}/{self.settings.minio_bucket}/{object_name}"
        except Exception as exc:
            logger.error(f"Failed to upload image {image_path.name}: {exc}")
            return None

    def _replace_markdown_images(self, content: str, image_dir: Path) -> str:
        pattern = r"!\[([^\]]*)\]\(([^)]+)\)"

        def _replace(match: re.Match[str]) -> str:
            alt_text = match.group(1)
            image_name = Path(match.group(2)).name
            local_image = image_dir / image_name
            if not local_image.exists():
                return match.group(0)
            url = self._upload_image(local_image)
            return f'<img src="{url}" alt="{alt_text}">' if url else match.group(0)

        return re.sub(pattern, _replace, content)

    def _images_info(self, image_dir: Path, upload_images: bool) -> dict[str, Any]:
        if not image_dir.exists() or not image_dir.is_dir():
            return {"count": 0, "list": [], "uploaded_to_minio": False}

        image_extensions = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".svg"}
        items: list[dict[str, Any]] = []
        for image in sorted(image_dir.iterdir()):
            if not image.is_file() or image.suffix.lower() not in image_extensions:
                continue
            item: dict[str, Any] = {
                "name": image.name,
                "size": image.stat().st_size,
                "path": str(image.relative_to(image_dir.parent)),
            }
            if upload_images:
                item["url"] = self._upload_image(image)
            items.append(item)

        return {"count": len(items), "list": items, "uploaded_to_minio": upload_images}

    def _pick_markdown_file(self, result_dir: Path) -> Path | None:
        md_files = [
            f
            for f in result_dir.rglob("*.md")
            if not any(f.stem.endswith(suffix) for suffix in ["_layout", "_span", "_origin"])
        ]
        return md_files[0] if md_files else None

    def _add_markdown_field(
        self,
        data: dict[str, Any],
        md_file: Path,
        upload_images: bool,
        include_metadata: bool,
    ) -> None:
        content = md_file.read_text(encoding="utf-8")
        image_dir = md_file.parent / "images"
        if upload_images and image_dir.exists():
            content = self._replace_markdown_images(content, image_dir)
        data["markdown"] = {"content": content, "file_name": md_file.name}
        if include_metadata:
            meta = self._file_metadata(md_file)
            if meta:
                data["markdown"]["metadata"] = meta

    def _add_json_field(
        self,
        data: dict[str, Any],
        result_dir: Path,
        key: str,
        pattern: str,
        include_metadata: bool,
    ) -> None:
        files = list(result_dir.rglob(pattern))
        if not files:
            return
        file_path = files[0]
        content = self._read_json(file_path)
        if content is None:
            return
        data[key] = {"content": content, "file_name": file_path.name}
        if include_metadata:
            meta = self._file_metadata(file_path)
            if meta:
                data[key]["metadata"] = meta

    def _add_pdf_field(
        self,
        data: dict[str, Any],
        result_dir: Path,
        key: str,
        pattern: str,
        include_metadata: bool,
    ) -> None:
        files = list(result_dir.rglob(pattern))
        if not files:
            return
        file_path = files[0]
        data[key] = {
            "file_name": file_path.name,
            "path": str(file_path.relative_to(result_dir)),
        }
        if include_metadata:
            meta = self._file_metadata(file_path)
            if meta:
                data[key]["metadata"] = meta

    def task_data(
        self,
        result_dir: Path,
        include_fields: str,
        upload_images: bool,
        include_metadata: bool,
    ) -> dict[str, Any]:
        fields = {f.strip() for f in include_fields.split(",") if f.strip()}
        data: dict[str, Any] = {}

        md_file = self._pick_markdown_file(result_dir)

        if "md" in fields and md_file:
            self._add_markdown_field(data, md_file, upload_images, include_metadata)

        mapping = {
            "content_list": "*_content_list.json",
            "middle_json": "*_middle.json",
            "model_output": "*_model.json",
        }
        for key, pattern in mapping.items():
            if key in fields:
                self._add_json_field(data, result_dir, key, pattern, include_metadata)

        if "images" in fields and md_file:
            data["images"] = self._images_info(md_file.parent / "images", upload_images)

        pdf_mapping = {
            "layout_pdf": "*_layout.pdf",
            "span_pdf": "*_span.pdf",
            "origin_pdf": "*_origin.pdf",
        }
        for key, pattern in pdf_mapping.items():
            if key in fields:
                self._add_pdf_field(data, result_dir, key, pattern, include_metadata)

        return data
