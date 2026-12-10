"""Local storage repository for resumes, requirement documents, and reports."""
from pathlib import Path

from app.core.config import get_settings


def get_storage_root() -> Path:
    s = get_settings()
    root = Path(s.storage_dir)
    try:
        root.mkdir(parents=True, exist_ok=True)
        return root
    except Exception:
        # Fallback to relative data/storage (e.g. running outside Docker on Windows)
        fallback = Path("data/storage").resolve()
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback


def get_file_path(path: str) -> Path:
    clean_path = path.lstrip("/\\")
    return get_storage_root() / clean_path


def upload(path: str, data: bytes, content_type: str = "application/octet-stream") -> str:
    target = get_file_path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    return path


def download(path: str) -> bytes:
    target = get_file_path(path)
    if not target.exists():
        raise FileNotFoundError(f"File not found: {path}")
    return target.read_bytes()


def delete(paths: list[str]) -> None:
    for p in paths:
        target = get_file_path(p)
        if target.exists():
            try:
                target.unlink()
            except OSError:
                pass


def signed_url(path: str, expires_in: int = 300) -> str:
    clean_path = path.lstrip("/\\")
    return f"/api/storage/{clean_path}"
