from typing import Annotated

from fastapi import APIRouter, Depends, Request

from app.core.config import Settings, get_settings
from app.core.exceptions import RateLimitError
from app.modules.assistant import service
from app.modules.assistant.ratelimit import get_limiter
from app.modules.assistant.schemas import AssistantChatRequest, AssistantChatResponse

router = APIRouter()


def _check_rate_limit(
    request: Request, settings: Annotated[Settings, Depends(get_settings)]
) -> None:
    """限流依赖：先于 service 调用执行，超限直接 429，不做任何检索/LLM 工作。"""
    ip = request.client.host if request.client else "unknown"
    if settings.assistant_trust_proxy_headers:
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            # 首段为空（如 ", 9.9.9.9"）时回落 client host，避免所有空首段共享一个桶
            ip = forwarded.split(",")[0].strip() or ip
    if not get_limiter(settings).check(ip):
        raise RateLimitError("提问过于频繁，请稍后再试")


@router.post(
    "/chat",
    response_model=AssistantChatResponse,
    summary="个人知识助手问答",
    dependencies=[Depends(_check_rate_limit)],
)
def chat(
    data: AssistantChatRequest,
    settings: Annotated[Settings, Depends(get_settings)],
) -> AssistantChatResponse:
    return service.chat(data.question, settings, history=data.history)
