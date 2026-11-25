"""个人知识助手服务：索引生命周期（reindex / ensure_index / status / 指纹）。

chat 问答管线在 Task 8 追加。
"""

import hashlib
import logging
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

from app.core.config import Settings
from app.core.exceptions import ServiceUnavailableError
from app.modules.assistant.chunking import chunk_text, read_profile_text
from app.modules.assistant.schemas import (
    AssistantStatusResponse,
    IndexStatus,
    ReindexResponse,
)
from app.modules.assistant.store import (
    EmbedFn,
    ProfileVectorStore,
    read_index_meta,
    write_index_meta,
)

logger = logging.getLogger(__name__)

# 单进程约束（Global Constraints）：store 缓存与索引锁均为模块级、仅本进程有效；
# 多 worker 部署时各进程自行维护，不得跨进程并发建库。
# ensure_index / reindex 共用同一把可重入锁（ensure 在锁内调用 reindex）。
_index_lock = threading.RLock()
_store_cache: dict[tuple, ProfileVectorStore] = {}
_store_cache_lock = threading.Lock()

# 三件套字段名 -> 环境变量名即 field.upper()
_EMBEDDING_CONFIG_FIELDS = (
    "assistant_embedding_model",
    "assistant_embedding_api_endpoint",
    "assistant_embedding_api_key",
)
_LLM_CONFIG_FIELDS = (
    "assistant_llm_model",
    "assistant_llm_api_endpoint",
    "assistant_llm_api_key",
)


def _missing_config(settings: Settings) -> list[str]:
    """返回缺失的必需配置环境变量名（embedding + LLM 三件套；rerank 缺失走降级不算）。"""
    fields = (*_EMBEDDING_CONFIG_FIELDS, *_LLM_CONFIG_FIELDS)
    return [f.upper() for f in fields if not getattr(settings, f)]


def _build_embed_fn(settings: Settings) -> EmbedFn:
    """OpenAI 兼容 embedding 客户端；按 assistant_embedding_batch_size 分批调用。"""
    from openai import OpenAI

    # trust_env=False：绕开本机系统代理，否则内网/网关调用会被代理劫持
    client = OpenAI(
        api_key=settings.assistant_embedding_api_key,
        base_url=settings.assistant_embedding_api_endpoint,
        http_client=httpx.Client(
            trust_env=False, timeout=settings.assistant_embedding_timeout
        ),
    )
    batch_size = max(1, settings.assistant_embedding_batch_size)
    model = settings.assistant_embedding_model

    def embed(texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for start in range(0, len(texts), batch_size):
            batch = texts[start : start + batch_size]
            resp = client.embeddings.create(model=model, input=batch)
            # resp.data[i].embedding 与输入顺序一致
            vectors.extend(item.embedding for item in resp.data)
        return vectors

    return embed


def _get_store(settings: Settings) -> ProfileVectorStore:
    """模块级缓存的 store（单进程约束：缓存不跨 worker 共享）。"""
    key = (
        settings.assistant_chroma_path,
        settings.assistant_collection,
        settings.assistant_embedding_model,
        settings.assistant_embedding_api_endpoint,
        settings.assistant_embedding_api_key,
    )
    with _store_cache_lock:
        store = _store_cache.get(key)
        if store is None:
            store = ProfileVectorStore(settings, _build_embed_fn(settings))
            _store_cache[key] = store
        return store


def _list_profile_files(profile_dir: Path) -> list[Path]:
    """目录内 *.txt（后缀小写比较），按文件名排序；目录不存在返回空。"""
    if not profile_dir.is_dir():
        return []
    return sorted(
        (p for p in profile_dir.iterdir() if p.is_file() and p.suffix.lower() == ".txt"),
        key=lambda p: p.name,
    )


def _fingerprint_entries(entries: list[tuple[str, str]]) -> str:
    """(文件名, 内容 sha256) 排序拼接后再 sha256；空集也有稳定指纹。"""
    payload = "\n".join(f"{name}:{digest}" for name, digest in sorted(entries))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def profile_fingerprint(profile_dir: str) -> str:
    """profile 目录指纹：*.txt 的 (文件名, 内容 sha256) 排序拼接后再 sha256。"""
    entries = [
        (p.name, hashlib.sha256(p.read_bytes()).hexdigest())
        for p in _list_profile_files(Path(profile_dir))
    ]
    return _fingerprint_entries(entries)


def reindex(settings: Settings) -> ReindexResponse:
    """全量重建索引；只要求 embedding 三件套。任何异常不落指纹（保留旧 meta）。"""
    missing = [f.upper() for f in _EMBEDDING_CONFIG_FIELDS if not getattr(settings, f)]
    if missing:
        raise ServiceUnavailableError(f"助手配置不完整，缺少: {', '.join(missing)}")

    with _index_lock:
        started = time.monotonic()
        try:
            files = _list_profile_files(Path(settings.assistant_profile_dir))
            chunks: list[dict] = []
            entries: list[tuple[str, str]] = []
            sources = 0
            for path in files:
                entries.append((path.name, hashlib.sha256(path.read_bytes()).hexdigest()))
                text = read_profile_text(path)
                if text is None:
                    continue
                parts = chunk_text(text, path.name, settings.assistant_max_chunk_chars)
                if parts:
                    sources += 1  # sources 只统计产出 chunk 的文件
                    chunks.extend(parts)

            store = _get_store(settings)
            # 写入分批与 embedding 分批同一粒度：单批失败即整体失败，不落指纹
            count = store.build(
                chunks,
                force_rebuild=True,
                batch_size=max(1, settings.assistant_embedding_batch_size),
            )
            built_at = datetime.now(timezone.utc).isoformat()
            # 指纹与本次建库使用同一文件集合；仅在全部成功后落盘
            write_index_meta(
                settings.assistant_chroma_path,
                {
                    "fingerprint": _fingerprint_entries(entries),
                    "sources": sources,
                    "chunks": count,
                    "built_at": built_at,
                },
            )
        except Exception as exc:
            # 隐私：仅记录异常栈与类型，不记录资料内容
            logger.exception("助手索引重建失败")
            raise ServiceUnavailableError(f"重建索引失败：{type(exc).__name__}") from exc
        logger.info(
            "索引重建完成：%d sources / %d chunks，耗时 %.2fs",
            sources,
            count,
            time.monotonic() - started,
        )
        return ReindexResponse(sources=sources, chunks=count, built_at=built_at)


def ensure_index(settings: Settings) -> None:
    """惰性建库：meta 缺失 / 指纹不符 / collection 计数不符（含检查抛异常）→ 重建；
    否则直接使用已加载的内存态。"""
    with _index_lock:
        meta = read_index_meta(settings.assistant_chroma_path)
        if meta is None or meta.get("fingerprint") != profile_fingerprint(
            settings.assistant_profile_dir
        ):
            reindex(settings)
            return
        try:
            store = _get_store(settings)
            if store.doc_count == 0:
                # 冷启动（进程重启后新 store）：先打开持久化 collection 并加载文档，
                # 再做计数比对，否则未加载 store 计数恒为 0 会误触发全量重建
                store.load_for_query()
            count = store.get_collection_count()
        except Exception:
            # 数据目录半损 / 句柄失效等，一律视为需要重建
            logger.warning("向量库计数检查失败，触发重建", exc_info=True)
            reindex(settings)
            return
        if count != meta.get("chunks"):
            reindex(settings)
            return


def status(settings: Settings) -> AssistantStatusResponse:
    """纯本地状态：不建 store、不发网络请求。"""
    missing = _missing_config(settings)
    meta = read_index_meta(settings.assistant_chroma_path)
    index = None
    if meta is not None:
        index = IndexStatus(
            sources=meta.get("sources", 0),
            chunks=meta.get("chunks", 0),
            built_at=meta.get("built_at", ""),
            stale=meta.get("fingerprint")
            != profile_fingerprint(settings.assistant_profile_dir),
        )
    return AssistantStatusResponse(
        configured=not missing, missing_config=missing, index=index
    )
