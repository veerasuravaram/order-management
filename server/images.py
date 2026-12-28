"""Picture uploads: PNG or JPG, up to 2 MB, stored under data/uploads."""

import uuid
from pathlib import Path

from fastapi import HTTPException, UploadFile
from fastapi.responses import FileResponse

MAX_IMAGE = 2 * 1024 * 1024
SIGNATURES = {
    ".png": (b"\x89PNG\r\n\x1a\n", {".png"}, "image/png"),
    ".jpg": (b"\xff\xd8\xff", {".jpg", ".jpeg"}, "image/jpeg"),
}


def save(uploads: Path, file: UploadFile) -> str:
    """Check and store an upload. Returns the stored file name."""
    data = file.file.read(MAX_IMAGE + 1)
    if len(data) > MAX_IMAGE:
        raise HTTPException(413, "The image is larger than 2 MB.")
    given = Path(file.filename or "").suffix.lower()
    for suffix, (signature, allowed, _) in SIGNATURES.items():
        if data.startswith(signature) and given in allowed:
            name = f"{uuid.uuid4()}{suffix}"
            (uploads / name).write_bytes(data)
            return name
    raise HTTPException(400, "The image must be a PNG or JPG file.")


def remove(uploads: Path, name: str | None) -> None:
    if name:
        (uploads / name).unlink(missing_ok=True)


def respond(uploads: Path, name: str | None) -> FileResponse:
    if not name or not (uploads / name).is_file():
        raise HTTPException(404, "There is no image.")
    return FileResponse(uploads / name, media_type=SIGNATURES[Path(name).suffix][2])
