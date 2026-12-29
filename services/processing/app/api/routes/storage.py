from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.core.config import (
    Settings,
    get_settings,
    reset_storage_override,
    set_storage_override,
)
from app.security.auth import require_service_token
from app.security.paths import UnsafePathError, resolve_within

router = APIRouter(prefix="/storage", tags=["storage"], dependencies=[Depends(require_service_token)])


class StorageLocation(BaseModel):
    key: str
    label: str
    path: str
    is_custom: bool = False
    free_bytes: int | None = None
    total_bytes: int | None = None


class StorageLocationUpdateRequest(BaseModel):
    key: str
    path: str


class StorageLocationResetRequest(BaseModel):
    key: str


class StorageInfo(BaseModel):
    locations: list[StorageLocation]
    free_bytes: int
    total_bytes: int


class ClearCacheResult(BaseModel):
    reclaimed_bytes: int
    files_removed: int
    message: str


VALID_STORAGE_KEYS = {
    "projects": "Projects",
    "media": "Imported media",
    "reference": "Reference videos",
    "training_input": "Training input reels",
    "checkpoints": "Training checkpoints",
    "exports": "Rendered exports",
    "cache": "Cache",
}


def _build_storage_info(settings: Settings) -> StorageInfo:
    global_usage = shutil.disk_usage(settings.data_dir)
    items = [
        ("projects", "Projects", settings.projects_dir),
        ("media", "Imported media", settings.media_dir),
        ("reference", "Reference videos", settings.reference_dir),
        ("training_input", "Training input reels", settings.training_input_dir),
        ("checkpoints", "Training checkpoints", settings.checkpoints_dir),
        ("exports", "Rendered exports", settings.exports_dir),
        ("cache", "Cache", settings.cache_dir),
    ]
    locations = []
    for key, label, loc_path in items:
        free_bytes = None
        total_bytes = None
        try:
            target_to_probe = loc_path if loc_path.exists() else loc_path.parent
            loc_usage = shutil.disk_usage(target_to_probe)
            free_bytes = loc_usage.free
            total_bytes = loc_usage.total
        except Exception:
            pass
        locations.append(
            StorageLocation(
                key=key,
                label=label,
                path=str(loc_path),
                is_custom=settings.is_custom(key),
                free_bytes=free_bytes,
                total_bytes=total_bytes,
            )
        )
    return StorageInfo(locations=locations, free_bytes=global_usage.free, total_bytes=global_usage.total)


@router.get("", response_model=StorageInfo)
def get_storage_info(settings: Settings = Depends(get_settings)) -> StorageInfo:
    return _build_storage_info(settings)


def _validate_storage_target(raw_path: str) -> Path:
    if not raw_path or "\x00" in raw_path:
        raise HTTPException(status_code=400, detail="Storage path must be a non-empty valid directory path")
    candidate = Path(raw_path)
    if not candidate.is_absolute():
        raise HTTPException(status_code=400, detail="Storage path must be an absolute path")
    target_path = candidate.resolve()
    # Refuse filesystem roots and obvious OS system directories.
    if target_path == target_path.parent:
        raise HTTPException(status_code=400, detail="Cannot use a filesystem root directory as a storage location")
    lowered = str(target_path).lower().replace("/", "\\")
    forbidden_prefixes = (
        "c:\\windows",
        "c:\\program files",
        "c:\\program files (x86)",
        "/system",
        "/usr",
        "/etc",
        "/bin",
        "/sbin",
    )
    if any(lowered == prefix or lowered.startswith(prefix + "\\") or lowered.startswith(prefix + "/") for prefix in forbidden_prefixes):
        raise HTTPException(status_code=400, detail="Cannot use a system directory as a storage location")
    try:
        target_path.mkdir(parents=True, exist_ok=True)
        fd, probe_name = tempfile.mkstemp(prefix=".reelforge-write-test-", dir=target_path)
        os.close(fd)
        os.unlink(probe_name)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Cannot create or write to directory: {exc}") from exc
    return target_path


@router.post("/location", response_model=StorageInfo)
def update_storage_location(
    payload: StorageLocationUpdateRequest,
    _auth=Depends(require_service_token),
) -> StorageInfo:
    if payload.key not in VALID_STORAGE_KEYS:
        raise HTTPException(status_code=400, detail=f"Invalid storage location key: {payload.key}")
    target_path = _validate_storage_target(payload.path)
    updated_settings = set_storage_override(payload.key, target_path)
    return _build_storage_info(updated_settings)


@router.post("/location/reset", response_model=StorageInfo)
def reset_storage_location(
    payload: StorageLocationResetRequest,
    _auth=Depends(require_service_token),
) -> StorageInfo:
    if payload.key not in VALID_STORAGE_KEYS:
        raise HTTPException(status_code=400, detail=f"Invalid storage location key: {payload.key}")
    updated_settings = reset_storage_override(payload.key)
    return _build_storage_info(updated_settings)


@router.post("/cache/clear", response_model=ClearCacheResult)
def clear_cache(settings: Settings = Depends(get_settings)) -> ClearCacheResult:
    reclaimed = 0
    removed_count = 0
    if settings.cache_dir.is_dir():
        cache_root = settings.cache_dir.resolve()
        for item in settings.cache_dir.iterdir():
            if item.is_symlink():
                continue
            try:
                resolved = resolve_within(cache_root, item)
                if resolved.is_file():
                    size = resolved.stat().st_size
                    resolved.unlink(missing_ok=True)
                    reclaimed += size
                    removed_count += 1
                elif resolved.is_dir():
                    size = sum(f.stat().st_size for f in resolved.glob("**/*") if f.is_file() and not f.is_symlink())
                    shutil.rmtree(resolved, ignore_errors=True)
                    reclaimed += size
                    removed_count += 1
            except (UnsafePathError, OSError):
                continue

    return ClearCacheResult(
        reclaimed_bytes=reclaimed,
        files_removed=removed_count,
        message=f"Cleaned {removed_count} temporary items, reclaiming {reclaimed / (1024 * 1024):.2f} MB",
    )
