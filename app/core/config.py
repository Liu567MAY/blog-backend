from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """应用配置，统一从环境变量 / .env 读取，业务代码禁止硬编码连接信息。"""

    app_name: str = "AKiL Blog"
    app_env: str = "development"
    debug: bool = True
    # 开发占位默认值，实际部署必须通过 .env 或环境变量覆盖
    database_url: str = "mysql+pymysql://root:password@127.0.0.1:3306/akil_blog?charset=utf8mb4"

    # JWT 密钥必填，无默认值，强制从环境变量 / .env 读取
    jwt_secret_key: str
    jwt_expire_minutes: int = 1440

    # 仅供管理员初始化脚本非交互模式使用，可选
    admin_username: str | None = None
    admin_password: str | None = None

    # 阿里云 OSS：缺省为空，未配置时上传授权接口明确返回 503，不伪造成功
    oss_bucket: str | None = None
    oss_endpoint: str | None = None
    oss_region: str | None = None
    oss_access_key_id: str | None = None
    oss_access_key_secret: str | None = None
    oss_public_base_url: str | None = None
    oss_upload_expire_seconds: int = Field(default=300, ge=60, le=3600)
    oss_max_image_size_bytes: int = Field(default=10 * 1024 * 1024, ge=1)
    oss_upload_prefix: str = "articles"

    # Ask AKiL 个人助手（RAG）：provider 字段缺省 None，未配置时接口明确返回 503
    # 路径
    assistant_profile_dir: str = "./data/profile"
    assistant_chroma_path: str = "./data/chroma"
    assistant_collection: str = "kb_profile"
    # Embedding
    assistant_embedding_model: str | None = None
    assistant_embedding_api_endpoint: str | None = None
    assistant_embedding_api_key: str | None = None
    assistant_embedding_timeout: int = 30
    assistant_embedding_batch_size: int = 10
    # LLM
    assistant_llm_model: str | None = None
    assistant_llm_api_endpoint: str | None = None
    assistant_llm_api_key: str | None = None
    assistant_llm_temperature: float = 0.2
    assistant_llm_max_tokens: int = 1000
    assistant_llm_timeout: int = 60
    assistant_llm_extra_body: str | None = None  # JSON 字符串，透传给 chat.completions
    # Rerank：endpoint 缺失视为不可用，检索降级而非报错
    assistant_rerank_enabled: bool = True
    assistant_rerank_api_endpoint: str | None = None
    assistant_rerank_api_style: Literal["openai", "dashscope"] = "openai"
    assistant_rerank_model: str = "bge-reranker-v2-m3"
    assistant_rerank_api_key: str | None = None
    assistant_rerank_top_k: int = 10
    assistant_rerank_min_score: float = 0.01
    assistant_rerank_timeout: int = 10
    assistant_rerank_doc_max: int = 512
    # 检索
    assistant_recall_top_k: int = 30
    assistant_vector_weight: float = 0.7
    assistant_bm25_weight: float = 0.3
    assistant_fusion_top_k: int = 10
    assistant_similarity_threshold: float = 0.15
    assistant_hybrid_search_enabled: bool = True
    # 素材
    assistant_context_top_k: int = 5
    assistant_context_chunk_max: int = 1200
    assistant_max_chunk_chars: int = 1200
    # 限流：max_requests=0 表示关闭
    assistant_rate_limit_window_seconds: int = 300
    assistant_rate_limit_max_requests: int = 10
    assistant_trust_proxy_headers: bool = False

    @field_validator(
        "assistant_embedding_model",
        "assistant_embedding_api_endpoint",
        "assistant_embedding_api_key",
        "assistant_llm_model",
        "assistant_llm_api_endpoint",
        "assistant_llm_api_key",
        "assistant_llm_extra_body",
        "assistant_rerank_api_endpoint",
        "assistant_rerank_api_key",
        mode="before",
    )
    @classmethod
    def _blank_provider_config_to_none(cls, v: object) -> object:
        # .env 中的空占位键（空串/纯空白）视为未配置（仅限缺省 None 的 provider 字段）
        if isinstance(v, str):
            v = v.strip()
            return v or None
        return v

    @field_validator("assistant_rerank_model", mode="before")
    @classmethod
    def _blank_rerank_model_to_default(cls, v: object) -> object:
        # rerank model 默认值非 None：空串/纯空白回退默认模型，而非视为未配置
        if isinstance(v, str):
            v = v.strip()
            return v or "bge-reranker-v2-m3"
        return v

    @field_validator("assistant_llm_api_endpoint")
    @classmethod
    def _strip_chat_completions_suffix(cls, v: str | None) -> str | None:
        # .env 中可能写成 .../v1/chat/completions，openai SDK 的 base_url 需要剥掉后缀
        if v is None:
            return None
        suffix = "/chat/completions"
        if v.endswith(suffix):
            v = v[: -len(suffix)]
        return v.rstrip("/")

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
