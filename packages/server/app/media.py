from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException, UploadFile

from app.config import settings

AVATAR_MAX_BYTES = 2 * 1024 * 1024
PHOTO_MAX_BYTES = 5 * 1024 * 1024
IMAGE_EXTENSIONS = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}
IMAGE_TYPES = {extension: mime for mime, extension in IMAGE_EXTENSIONS.items()}


def detect_image_type(data: bytes) -> str | None:
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def read_image(file: UploadFile, max_bytes: int) -> tuple[bytes, str]:
    data = file.file.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise HTTPException(413, f"The image must be {max_bytes // (1024 * 1024)} MB or smaller.")
    mime = detect_image_type(data)
    if mime is None:
        raise HTTPException(415, "Use a JPEG, PNG or WebP image.")
    return data, mime


def image_file(relative_path: str) -> Path:
    return settings.upload_dir / relative_path


def save_image(folder: str, data: bytes, mime: str) -> str:
    relative_path = f"{folder}/{uuid4().hex}{IMAGE_EXTENSIONS[mime]}"
    target = image_file(relative_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    return relative_path


def delete_image(relative_path: str | None) -> None:
    if relative_path:
        image_file(relative_path).unlink(missing_ok=True)


def image_media_type(relative_path: str) -> str:
    return IMAGE_TYPES[Path(relative_path).suffix]
