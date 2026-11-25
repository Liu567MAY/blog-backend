"""个人知识助手向量存储：Chroma 单 collection + BM25/向量混合检索。

搬运改造自宜昌知识库参考项目 KnowledgeStore（单 collection、embed_fn 注入版）。
"""

import contextlib
import json
import logging
import os
import sys
import time
from collections.abc import Callable
from pathlib import Path
from unittest.mock import MagicMock

from app.core.config import Settings
from app.modules.assistant.bm25 import BM25Scorer

logger = logging.getLogger(__name__)

# service 注入用：批量文本 -> 批量向量
EmbedFn = Callable[[list[str]], list[list[float]]]


class ProfileVectorStore:
    """个人知识向量存储：单 collection 管理 + 混合检索。

    单进程约束（Global Constraints）：内存态（_docs/_metas/BM25 索引）与 Chroma 持久化
    仅在本进程内保持一致，建库与查询必须运行在同一进程；多 worker 部署时其他进程
    需自行 load_for_query() 重新加载，且不得并发建库。
    """

    def __init__(self, settings: Settings, embed_fn: EmbedFn):
        # 必须 mock onnxruntime 之后才能 import chromadb，否则触发默认 embedding 模型下载
        if "onnxruntime" not in sys.modules:
            sys.modules["onnxruntime"] = MagicMock()

        import chromadb
        from chromadb.config import Settings as ChromaSettings

        self._settings = settings
        self._embed_fn = embed_fn

        persist_path = settings.assistant_chroma_path
        os.makedirs(persist_path, exist_ok=True)
        self._chroma_client = chromadb.PersistentClient(
            path=persist_path,
            settings=ChromaSettings(anonymized_telemetry=False),
        )

        # chromadb 校验 __call__ 签名，保持类形式 EF，内部委托注入的 embed_fn
        from chromadb import Documents, EmbeddingFunction, Embeddings

        _embed = embed_fn

        class _InjectedEF(EmbeddingFunction):
            def __call__(self, input: Documents) -> Embeddings:
                if not input:
                    return []
                return _embed(list(input))

        self._embedding_fn = _InjectedEF()

        self._collection = None
        self._bm25: BM25Scorer | None = None
        self._docs: list[str] = []
        self._metas: list[dict] = []

    # ---------- 建库 ----------

    def _open_collection(self, force_rebuild: bool = False):
        name = self._settings.assistant_collection
        if force_rebuild:
            with contextlib.suppress(Exception):
                self._chroma_client.delete_collection(name)
        return self._chroma_client.get_or_create_collection(
            name=name,
            embedding_function=self._embedding_fn,
            metadata={"hnsw:space": "l2"},
        )

    def build(self, chunks: list[dict], force_rebuild: bool = True, batch_size: int = 256) -> int:
        """将 chunks 写入 collection。chunks: [{text, metadata}]，内部赋 id ck_{全局序号}。"""
        started = time.monotonic()
        collection = self._open_collection(force_rebuild)
        if collection.count() > 0 and not force_rebuild:
            logger.info("复用已有向量数据 (%d chunks)", collection.count())
        else:
            for start in range(0, len(chunks), batch_size):
                batch = chunks[start : start + batch_size]
                collection.add(
                    ids=[f"ck_{start + j}" for j in range(len(batch))],
                    documents=[c["text"] for c in batch],
                    metadatas=[c.get("metadata", {}) for c in batch],
                )
                logger.info(
                    "已写入 %d/%d chunks", min(start + batch_size, len(chunks)), len(chunks)
                )
            logger.info(
                "建库完成，共 %d chunks，耗时 %.2fs",
                collection.count(),
                time.monotonic() - started,
            )
        self.load_for_query()
        return collection.count()

    # ---------- 查询加载 ----------

    def load_for_query(self) -> int:
        """加载 collection 全量文档到内存，构建 BM25 索引。返回文档数。"""
        collection = self._open_collection()
        count = collection.count()
        if count == 0:
            logger.info("向量库为空，请先建库")
            self._collection = collection
            self._docs = []
            self._metas = []
            return 0

        # 分页拉取全部 documents + metadatas
        docs: dict[int, tuple[str, dict]] = {}
        offset, limit = 0, 5000
        while offset < count:
            res = collection.get(include=["documents", "metadatas"], limit=limit, offset=offset)
            for rid, doc, meta in zip(
                res["ids"], res["documents"], res["metadatas"], strict=False
            ):
                seq = int(str(rid).rsplit("_", 1)[-1])
                docs[seq] = (doc or "", meta or {})
            offset += limit

        ordered = [docs[s] for s in sorted(docs)]
        self._collection = collection
        self._docs = [d for d, _ in ordered]
        self._metas = [m for _, m in ordered]

        if self._settings.assistant_hybrid_search_enabled:
            bm25 = BM25Scorer()
            bm25.fit(self._docs)
            self._bm25 = bm25
            logger.info("已加载 %d chunks，BM25 索引构建完成", len(ordered))
        else:
            self._bm25 = None
            logger.info("已加载 %d chunks（混合检索已关闭，跳过 BM25）", len(ordered))
        return len(ordered)

    # ---------- 检索 ----------

    def embed_query(self, query: str) -> list[float]:
        """对查询文本做一次 embedding，供检索复用，避免重复网络请求。"""
        return self._embed_fn([query])[0]

    def search(
        self,
        query: str,
        top_k: int | None = None,
        query_embedding: list[float] | None = None,
    ) -> list[tuple[int, float]]:
        """混合检索：向量 + BM25 加权融合。返回 [(chunk_pos, fusion_score)]，按分数降序，
        不做阈值过滤。传入 query_embedding 可复用已算好的查询向量，跳过内部 embedding 调用。"""
        if self._collection is None:
            return []

        cfg = self._settings
        collection = self._collection
        total = collection.count()
        if total == 0:
            return []
        top_k = top_k or cfg.assistant_fusion_top_k

        k = min(cfg.assistant_recall_top_k, total)
        if query_embedding is not None:
            chroma_result = collection.query(query_embeddings=[query_embedding], n_results=k)
        else:
            chroma_result = collection.query(query_texts=[query], n_results=k)
        distances = chroma_result["distances"][0]
        ids = chroma_result["ids"][0]

        vector_results: dict[int, float] = {}
        for rid, dist in zip(ids, distances, strict=False):
            pos = int(str(rid).rsplit("_", 1)[-1])
            vector_results[pos] = dist

        # L2 距离归一化为相似度分数（距离越小越相似）
        if vector_results:
            max_dist = max(vector_results.values())
            if max_dist > 0:
                vector_results = {p: 1.0 - (v / max_dist) for p, v in vector_results.items()}

        bm25 = self._bm25
        if cfg.assistant_hybrid_search_enabled and bm25 and bm25.doc_count > 0:
            bm25_results = bm25.search(query, cfg.assistant_recall_top_k)
            max_bm25 = max((s for _, s in bm25_results), default=1.0) or 1.0

            combined: dict[int, float] = {}
            all_positions = set(vector_results.keys()) | {i for i, _ in bm25_results}
            bm25_map: dict[int, float] = {}
            for i, s in bm25_results:
                bm25_map[i] = bm25_map.get(i, 0.0) + s
            for pos in all_positions:
                vs = vector_results.get(pos, 0.0)
                bs = bm25_map.get(pos, 0.0) / max_bm25
                combined[pos] = cfg.assistant_vector_weight * vs + cfg.assistant_bm25_weight * bs
        else:
            combined = dict(vector_results)

        ranked = sorted(combined.items(), key=lambda x: x[1], reverse=True)
        return ranked[:top_k]

    # ---------- 素材访问 ----------

    @property
    def doc_count(self) -> int:
        return len(self._docs)

    def get_doc(self, pos: int) -> str:
        return self._docs[pos] if 0 <= pos < len(self._docs) else ""

    def get_meta(self, pos: int) -> dict:
        return self._metas[pos] if 0 <= pos < len(self._metas) else {}

    def get_collection_count(self) -> int:
        return self._collection.count() if self._collection else 0


# ---------- sidecar：索引指纹元数据 ----------


def read_index_meta(chroma_path: str) -> dict | None:
    """读取 sidecar index_meta.json；不存在或损坏时返回 None。"""
    meta_file = Path(chroma_path) / "index_meta.json"
    if not meta_file.exists():
        return None
    try:
        return json.loads(meta_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        logger.warning("index_meta.json 读取失败，视为无元数据")
        return None


def write_index_meta(chroma_path: str, meta: dict) -> None:
    """写入 sidecar index_meta.json（utf-8，不转义中文）。"""
    os.makedirs(chroma_path, exist_ok=True)
    meta_file = Path(chroma_path) / "index_meta.json"
    meta_file.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
