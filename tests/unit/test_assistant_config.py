import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.core.exceptions import AppError, RateLimitError


def _settings(**kw):
    return Settings(_env_file=None, jwt_secret_key="test-secret", **kw)


def test_assistant_defaults():
    s = _settings()
    assert s.assistant_profile_dir == "./data/profile"
    assert s.assistant_chroma_path == "./data/chroma"
    assert s.assistant_collection == "kb_profile"
    assert s.assistant_embedding_model is None
    assert s.assistant_embedding_api_endpoint is None
    assert s.assistant_embedding_api_key is None
    assert s.assistant_embedding_timeout == 30
    assert s.assistant_embedding_batch_size == 10
    assert s.assistant_llm_model is None
    assert s.assistant_llm_api_endpoint is None
    assert s.assistant_llm_api_key is None
    assert s.assistant_llm_temperature == 0.2
    assert s.assistant_llm_max_tokens == 1000
    assert s.assistant_llm_timeout == 60
    assert s.assistant_llm_extra_body is None
    assert s.assistant_rerank_enabled is True
    assert s.assistant_rerank_api_endpoint is None
    assert s.assistant_rerank_model == "bge-reranker-v2-m3"
    assert s.assistant_rerank_api_key is None
    assert s.assistant_rerank_top_k == 10
    assert s.assistant_rerank_min_score == 0.01
    assert s.assistant_rerank_timeout == 10
    assert s.assistant_rerank_doc_max == 512
    assert s.assistant_recall_top_k == 30
    assert s.assistant_vector_weight == 0.7
    assert s.assistant_bm25_weight == 0.3
    assert s.assistant_fusion_top_k == 10
    assert s.assistant_similarity_threshold == 0.15
    assert s.assistant_hybrid_search_enabled is True
    assert s.assistant_context_top_k == 5
    assert s.assistant_context_chunk_max == 1200
    assert s.assistant_max_chunk_chars == 1200
    assert s.assistant_rate_limit_window_seconds == 300
    assert s.assistant_rate_limit_max_requests == 10
    assert s.assistant_trust_proxy_headers is False


def test_llm_endpoint_strips_chat_completions_suffix():
    s = _settings(assistant_llm_api_endpoint="https://x.cn/v1/chat/completions")
    assert s.assistant_llm_api_endpoint == "https://x.cn/v1"


def test_llm_endpoint_strips_trailing_slash():
    s = _settings(assistant_llm_api_endpoint="https://x.cn/v1/")
    assert s.assistant_llm_api_endpoint == "https://x.cn/v1"


def test_empty_string_provider_config_is_none():
    s = _settings(assistant_embedding_api_key="  ", assistant_llm_model="")
    assert s.assistant_embedding_api_key is None
    assert s.assistant_llm_model is None


def test_blank_llm_endpoint_is_none():
    s = _settings(assistant_llm_api_endpoint="   ")
    assert s.assistant_llm_api_endpoint is None


def test_provider_strings_are_stripped():
    s = _settings(
        assistant_embedding_model="  bge-m3  ",
        assistant_rerank_api_key=" key ",
        assistant_llm_extra_body=' {"enable_thinking": false} ',
    )
    assert s.assistant_embedding_model == "bge-m3"
    assert s.assistant_rerank_api_key == "key"
    assert s.assistant_llm_extra_body == '{"enable_thinking": false}'


def test_blank_rerank_model_falls_back_to_default():
    s = _settings(assistant_rerank_model="")
    assert s.assistant_rerank_model == "bge-reranker-v2-m3"


def test_whitespace_rerank_model_falls_back_to_default():
    s = _settings(assistant_rerank_model="  ")
    assert s.assistant_rerank_model == "bge-reranker-v2-m3"


def test_all_provider_keys_empty_simultaneously():
    s = _settings(
        assistant_embedding_model="",
        assistant_embedding_api_endpoint="",
        assistant_embedding_api_key="",
        assistant_llm_model="",
        assistant_llm_api_endpoint="",
        assistant_llm_api_key="",
        assistant_llm_extra_body="",
        assistant_rerank_api_endpoint="",
        assistant_rerank_api_key="",
        assistant_rerank_model="",
    )
    assert s.assistant_embedding_model is None
    assert s.assistant_embedding_api_endpoint is None
    assert s.assistant_embedding_api_key is None
    assert s.assistant_llm_model is None
    assert s.assistant_llm_api_endpoint is None
    assert s.assistant_llm_api_key is None
    assert s.assistant_llm_extra_body is None
    assert s.assistant_rerank_api_endpoint is None
    assert s.assistant_rerank_api_key is None
    assert s.assistant_rerank_model == "bge-reranker-v2-m3"


def test_rerank_api_style_rejects_unknown_value():
    with pytest.raises(ValidationError):
        _settings(assistant_rerank_api_style="unknown")


def test_rate_limit_error_is_app_error_with_429():
    err = RateLimitError("请求过于频繁，请稍后再试")
    assert isinstance(err, AppError)
    assert err.status_code == 429
    assert err.detail == "请求过于频繁，请稍后再试"
