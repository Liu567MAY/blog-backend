from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.deps import get_current_admin
from app.core.config import Settings, get_settings
from app.modules.assistant import service
from app.modules.assistant.schemas import AssistantStatusResponse, ReindexResponse
from app.modules.auth.models import AdminUser

router = APIRouter()


@router.post("/reindex", response_model=ReindexResponse, summary="重建个人助手索引")
def reindex(
    settings: Annotated[Settings, Depends(get_settings)],
    _admin: AdminUser = Depends(get_current_admin),
) -> ReindexResponse:
    return service.reindex(settings)


@router.get("/status", response_model=AssistantStatusResponse, summary="个人助手索引状态")
def status(
    settings: Annotated[Settings, Depends(get_settings)],
    _admin: AdminUser = Depends(get_current_admin),
) -> AssistantStatusResponse:
    return service.status(settings)
