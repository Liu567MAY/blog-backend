import threading

import pytest

from app.core.config import Settings
from app.core.exceptions import ServiceUnavailableError
from app.modules.assistant import service


def _settings(tmp_path, **kw):
    base = dict(_env_file=None, jwt_secret_key="t",
                assistant_profile_dir=str(tmp_path / "profile"),
                assistant_chroma_path=str(tmp_path / "chroma"),
                assistant_embedding_model="fake", assistant_embedding_api_endpoint="http://fake",
                assistant_embedding_api_key="fake",
                assistant_llm_model="fake", assistant_llm_api_endpoint="http://fake",
                assistant_llm_api_key="fake")
    base.update(kw)
    return Settings(**base)


@pytest.fixture
def embed_spy(monkeypatch):
    calls = []

    def fake(texts):
        calls.append(list(texts))
        return [[float(len(t) % 7 + 1)] * 4 for t in texts]

    monkeypatch.setattr(service, "_build_embed_fn", lambda s: fake)
    return calls


def test_reindex_counts_and_meta(tmp_path, embed_spy):
    (tmp_path / "profile").mkdir()
    (tmp_path / "profile" / "a.txt").write_text("项目经历：做过博客后端。", encoding="utf-8")
    out = service.reindex(_settings(tmp_path))
    assert out.sources == 1 and out.chunks >= 1 and out.built_at


def test_reindex_only_requires_embedding(tmp_path, embed_spy):
    (tmp_path / "profile").mkdir()
    (tmp_path / "profile" / "a.txt").write_text("内容", encoding="utf-8")
    ok = service.reindex(_settings(tmp_path, assistant_llm_api_key=None))
    assert ok.sources == 1  # LLM 缺失不影响建库
    s2 = _settings(tmp_path, assistant_embedding_api_key=None)
    with pytest.raises(ServiceUnavailableError) as e:
        service.reindex(s2)
    assert "ASSISTANT_EMBEDDING_API_KEY" in e.value.detail


def test_bad_encoding_and_empty_files_skipped(tmp_path, embed_spy):
    p = tmp_path / "profile"
    p.mkdir()
    (p / "good.txt").write_text("正常内容", encoding="utf-8")
    (p / "bad.txt").write_bytes(b"\xff\xfe\x00\xd2\xbb")
    (p / "empty.txt").write_text("", encoding="utf-8")
    out = service.reindex(_settings(tmp_path))
    assert out.sources == 1 and out.chunks >= 1  # sources 只统计产出 chunk 的文件


def test_fingerprint_change_triggers_rebuild(tmp_path, embed_spy):
    p = tmp_path / "profile"
    p.mkdir()
    (p / "a.txt").write_text("v1", encoding="utf-8")
    s = _settings(tmp_path)
    service.ensure_index(s)
    c1 = len(embed_spy)
    service.ensure_index(s)
    assert len(embed_spy) == c1  # 指纹未变不重建
    (p / "a.txt").write_text("v2 内容变长了一些", encoding="utf-8")
    service.ensure_index(s)
    c2 = len(embed_spy)
    assert c2 > c1  # 变更触发重建
    service.ensure_index(s)
    assert len(embed_spy) == c2  # 重建后稳定


def test_partial_failure_keeps_old_fingerprint(tmp_path, monkeypatch):
    p = tmp_path / "profile"
    p.mkdir()
    (p / "a.txt").write_text("第一段。\n\n" + "长" * 3000, encoding="utf-8")
    s = _settings(tmp_path, assistant_embedding_batch_size=1, assistant_max_chunk_chars=500)
    state = {"n": 0}

    def flaky(texts):
        state["n"] += 1
        if state["n"] == 2:
            raise RuntimeError("embedding upstream down")
        return [[1.0] * 4 for _ in texts]

    monkeypatch.setattr(service, "_build_embed_fn", lambda s: flaky)
    with pytest.raises(ServiceUnavailableError):
        service.reindex(s)
    from app.modules.assistant.store import read_index_meta
    assert read_index_meta(s.assistant_chroma_path) is None  # 指纹未落盘
    state["n"] = 100  # 恢复
    out = service.reindex(s)
    assert out.chunks >= 2


def test_missing_collection_with_stale_meta_rebuilds(tmp_path, embed_spy):
    p = tmp_path / "profile"
    p.mkdir()
    (p / "a.txt").write_text("内容", encoding="utf-8")
    s = _settings(tmp_path)
    service.ensure_index(s)
    store = service._get_store(s)
    store._chroma_client.delete_collection(s.assistant_collection)  # 数据没了但 meta 残留
    service.ensure_index(s)  # 计数不符触发重建，不拿空库回答
    assert service.status(s).index.stale is False
    assert store.get_collection_count() >= 1


def test_cold_restart_does_not_reembed(tmp_path, embed_spy, monkeypatch):
    p = tmp_path / "profile"
    p.mkdir()
    (p / "a.txt").write_text("冷启动测试内容", encoding="utf-8")
    s = _settings(tmp_path)
    service.ensure_index(s)
    calls_after_build = len(embed_spy)
    assert calls_after_build >= 1
    # 模拟进程重启：store 缓存清空，Chroma 持久化数据与 meta 仍在
    monkeypatch.setattr(service, "_store_cache", {})
    service.ensure_index(s)
    assert len(embed_spy) == calls_after_build  # 有效持久化索引不重新 embedding
    assert service._get_store(s).doc_count >= 1  # 新 store 已加载文档


def test_concurrent_ensure_rebuilds_once(tmp_path, embed_spy):
    p = tmp_path / "profile"
    p.mkdir()
    (p / "a.txt").write_text("并发测试内容", encoding="utf-8")
    s = _settings(tmp_path)
    threads = [threading.Thread(target=service.ensure_index, args=(s,)) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(embed_spy) == 1  # 锁内只重建一次


def test_status_unconfigured_and_empty(tmp_path):
    s = _settings(tmp_path, assistant_llm_api_key=None)
    out = service.status(s)
    assert out.configured is False
    assert "ASSISTANT_LLM_API_KEY" in out.missing_config
    assert out.index is None
