"""
Rerank 客户端：调用独立网关的 /v1/rerank 接口（OpenAI 风格扩展协议）。
失败/超时/未启用时返回 None，由调用方降级使用融合分数。
"""

import logging

import httpx

from app.core.config import Settings

logger = logging.getLogger(__name__)


class Reranker:
    def __init__(self, config: Settings):
        self._cfg = config

    def rerank(
        self, query: str, documents: list[str], top_n: int | None = None
    ) -> list[tuple[int, float]] | None:
        """返回 [(原始文档下标, 相关性分数)]，按分数降序；不可用时返回 None。"""
        cfg = self._cfg
        if (
            not cfg.assistant_rerank_enabled
            or not cfg.assistant_rerank_api_endpoint
            or not documents
        ):
            return None

        payload = {
            "model": cfg.assistant_rerank_model,
            "query": query,
            "documents": documents,
            "top_n": min(top_n or cfg.assistant_rerank_top_k, len(documents)),
        }
        headers = {"Content-Type": "application/json"}
        if cfg.assistant_rerank_api_key:
            headers["Authorization"] = f"Bearer {cfg.assistant_rerank_api_key}"

        try:
            with httpx.Client(timeout=cfg.assistant_rerank_timeout, trust_env=False) as client:
                resp = client.post(
                    cfg.assistant_rerank_api_endpoint, json=payload, headers=headers
                )
                resp.raise_for_status()
                data = resp.json()
            results = data.get("results", [])
            out = [
                (int(r["index"]), float(r.get("relevance_score", r.get("score", 0.0))))
                for r in results
                if "index" in r
            ]
            out.sort(key=lambda x: x[1], reverse=True)
            return out or None
        except Exception as e:
            logger.warning(f"  [rerank] 调用失败，降级使用融合分数: {type(e).__name__}: {e}")
            return None
