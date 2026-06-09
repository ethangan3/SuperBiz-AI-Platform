import re
from dataclasses import dataclass
from pathlib import Path

import aiofiles
from fastapi import UploadFile

from backend.app.core.config import get_settings
from backend.app.core.exceptions import AppException


@dataclass(frozen=True)
class StoredFile:
    file_name: str
    file_path: str
    file_type: str
    file_size: int


def sanitize_filename(filename: str) -> str:
    sanitized = filename.replace(" ", "_")
    sanitized = re.sub(r'[\\/:*?"<>|]+', "_", sanitized)
    sanitized = sanitized.strip("._")
    return sanitized or "document"


def get_file_extension(filename: str) -> str:
    if "." not in filename:
        return ""
    return filename.rsplit(".", 1)[1].lower()


async def save_document_upload(
    *,
    knowledge_base_id: str,
    document_id: str,
    upload_file: UploadFile,
) -> StoredFile:
    settings = get_settings()

    if not upload_file.filename:
        raise AppException("文件名不能为空", code=400301, status_code=400)

    safe_filename = sanitize_filename(upload_file.filename)
    file_type = get_file_extension(safe_filename)
    allowed_extensions = {extension.lower().lstrip(".") for extension in settings.allowed_document_extensions}

    if file_type not in allowed_extensions:
        raise AppException(
            f"不支持的文件格式，仅支持: {', '.join(sorted(allowed_extensions))}",
            code=400302,
            status_code=400,
        )

    content = await upload_file.read()
    max_size = settings.max_upload_size_mb * 1024 * 1024

    if not content:
        raise AppException("文件内容不能为空", code=400303, status_code=400)
    if len(content) > max_size:
        raise AppException(
            f"文件大小超过限制，最大 {settings.max_upload_size_mb} MB",
            code=400304,
            status_code=400,
        )

    target_dir = Path(settings.storage_dir) / "documents" / knowledge_base_id
    target_dir.mkdir(parents=True, exist_ok=True)
    file_path = target_dir / f"{document_id}_{safe_filename}"

    async with aiofiles.open(file_path, "wb") as file:
        await file.write(content)

    return StoredFile(
        file_name=safe_filename,
        file_path=str(file_path),
        file_type=file_type,
        file_size=len(content),
    )
