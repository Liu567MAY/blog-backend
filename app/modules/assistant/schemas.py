"""个人知识助手 API  schemas：索引生命周期 + 问答（问答由 Task 8 消费）。"""

from pydantic import BaseModel, Field


class ReindexResponse(BaseModel):
    sources: int
    chunks: int
    built_at: str


class IndexStatus(BaseModel):
    sources: int
    chunks: int
    built_at: str
    stale: bool


class AssistantStatusResponse(BaseModel):
    configured: bool
    missing_config: list[str]
    index: IndexStatus | None = None


class AssistantTurn(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    answer: str = Field(min_length=1, max_length=10000)


class AssistantChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    history: list[AssistantTurn] = Field(default_factory=list, max_length=6)


class AssistantChatResponse(BaseModel):
    question: str
    answer: str
    references: list[str]
    degraded: bool = False
    fallback: bool = False
