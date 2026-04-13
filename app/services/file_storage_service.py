from __future__ import annotations

import tempfile
from pathlib import Path
import os

from anyio import open_file
from fastapi import UploadFile


class FileStorageService:
    async def save_upload_temp(self, upload: UploadFile, chunk_size: int = 1 << 23) -> Path:
        suffix = Path(upload.filename or "uploaded.bin").suffix
        fd, temp_path = tempfile.mkstemp(suffix=suffix)
        # mkstemp returns an open fd; close it before reopening in async mode.
        os.close(fd)
        try:
            async with await open_file(temp_path, "wb") as temp_file:
                while True:
                    chunk = await upload.read(chunk_size)
                    if not chunk:
                        break
                    await temp_file.write(chunk)
        finally:
            await upload.close()
        return Path(temp_path)
