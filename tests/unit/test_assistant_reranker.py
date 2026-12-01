import httpx

from app.core.config import Settings
from app.modules.assistant.reranker import Reranker


def _settings(**kw):
    base = dict(
        _env_file=None,
        jwt_secret_key="t",
        assistant_rerank_api_endpoint="http://fake/rerank",
        assistant_rerank_api_key="k",
    )
    base.update(kw)
    return Settings(**base)


def test_rerank_orders_by_score(monkeypatch):
    class FakeResp:
        def raise_for_status(self):
            pass

        def json(self):
            return {
                "results": [
                    {"index": 1, "relevance_score": 0.9},
                    {"index": 0, "relevance_score": 0.2},
                ]
            }

    captured = {}

    class FakeClient:
        def __init__(self, **kw):
            captured.update(kw)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def post(self, url, json=None, headers=None):
            captured["url"] = url
            captured["payload"] = json
            return FakeResp()

    monkeypatch.setattr(httpx, "Client", FakeClient)
    out = Reranker(_settings()).rerank("q", ["d0", "d1"])
    assert out == [(1, 0.9), (0, 0.2)]
    assert captured["trust_env"] is False
    assert captured["payload"]["model"] == "bge-reranker-v2-m3"
    assert captured["payload"]["top_n"] == 2


def test_dashscope_style_uses_native_payload_and_nested_results(monkeypatch):
    class FakeResp:
        def raise_for_status(self):
            pass

        def json(self):
            return {
                "output": {
                    "results": [
                        {"index": 1, "relevance_score": 0.95},
                        {"index": 0, "relevance_score": 0.01},
                    ]
                },
                "usage": {"total_tokens": 10},
            }

    captured = {}

    class FakeClient:
        def __init__(self, **kw):
            captured.update(kw)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def post(self, url, json=None, headers=None):
            captured["payload"] = json
            return FakeResp()

    monkeypatch.setattr(httpx, "Client", FakeClient)
    settings = _settings(
        assistant_rerank_api_style="dashscope",
        assistant_rerank_model="qwen3.7-text-rerank",
    )
    out = Reranker(settings).rerank("q", ["d0", "d1"])
    assert out == [(1, 0.95), (0, 0.01)]
    assert captured["payload"] == {
        "model": "qwen3.7-text-rerank",
        "input": {"query": "q", "documents": ["d0", "d1"]},
        "parameters": {"top_n": 2, "return_documents": False},
    }


def test_disabled_or_missing_endpoint_returns_none():
    assert Reranker(_settings(assistant_rerank_enabled=False)).rerank("q", ["d"]) is None
    assert Reranker(_settings(assistant_rerank_api_endpoint=None)).rerank("q", ["d"]) is None
    assert Reranker(_settings()).rerank("q", []) is None


def test_http_error_degrades_to_none(monkeypatch):
    class BoomClient:
        def __init__(self, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def post(self, *a, **kw):
            raise httpx.ConnectTimeout("boom")

    monkeypatch.setattr(httpx, "Client", BoomClient)
    assert Reranker(_settings()).rerank("q", ["d"]) is None
