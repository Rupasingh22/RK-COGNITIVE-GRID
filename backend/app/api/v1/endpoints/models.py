from typing import Annotated, Any

from fastapi import APIRouter, Depends

from app.core.config import Settings, get_settings
from app.core.dependencies import AuthenticatedUser, get_current_user
from app.services.model_management_service import ModelManagementService

router = APIRouter(prefix="/models", tags=["models"])


def get_model_service(
    settings: Annotated[Settings, Depends(get_settings)],
) -> ModelManagementService:
    return ModelManagementService(settings)


@router.get(
    "/status",
    summary="Inspect live AI model bindings, Ollama runtime models, and D: drive cache status",
)
async def get_models_status(
    _current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    service: Annotated[ModelManagementService, Depends(get_model_service)],
) -> dict[str, Any]:
    return await service.get_status()


@router.get(
    "/ollama",
    summary="Query installed models from the configured local Ollama runtime",
)
async def list_ollama_models(
    _current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    service: Annotated[ModelManagementService, Depends(get_model_service)],
) -> dict[str, Any]:
    return await service.fetch_ollama_models()
