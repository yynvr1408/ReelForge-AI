from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.analysis.semantic_model import (
    SemanticModelError,
    activate_semantic_model,
    deactivate_semantic_model,
    delete_semantic_model,
    import_semantic_model_package,
)
from app.core.config import Settings, get_settings
from app.model_manager.registry import (
    ModelImportError,
    get_model_manager_info,
    import_pacing_model,
)
from app.security.auth import require_service_token

router = APIRouter(prefix="/models", tags=["models"], dependencies=[Depends(require_service_token)])


class PacingModelImportRequest(BaseModel):
    source_path: str
    expected_sha256: str | None = None


class SemanticModelImportRequest(BaseModel):
    manifest_path: str


@router.get("")
def list_managed_models(settings: Settings = Depends(get_settings)) -> dict:
    return get_model_manager_info(settings.checkpoints_dir, settings.semantic_models_dir)


@router.post("/import")
def import_pacing_model_route(
    payload: PacingModelImportRequest,
    settings: Settings = Depends(get_settings),
) -> dict:
    try:
        return import_pacing_model(
            Path(payload.source_path),
            settings.checkpoints_dir,
            expected_sha256=payload.expected_sha256,
        )
    except ModelImportError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/semantic/import")
def import_semantic_model_route(
    payload: SemanticModelImportRequest,
    settings: Settings = Depends(get_settings),
) -> dict:
    try:
        return import_semantic_model_package(Path(payload.manifest_path), settings.semantic_models_dir)
    except SemanticModelError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/semantic/{model_id}/activate")
def activate_semantic_model_route(
    model_id: str,
    settings: Settings = Depends(get_settings),
) -> dict:
    try:
        return activate_semantic_model(settings.semantic_models_dir, model_id)
    except SemanticModelError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/semantic/deactivate")
def deactivate_semantic_model_route(settings: Settings = Depends(get_settings)) -> dict:
    return deactivate_semantic_model(settings.semantic_models_dir)


@router.delete("/semantic/{model_id}")
def delete_semantic_model_route(
    model_id: str,
    settings: Settings = Depends(get_settings),
) -> dict:
    try:
        return delete_semantic_model(settings.semantic_models_dir, model_id)
    except SemanticModelError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
