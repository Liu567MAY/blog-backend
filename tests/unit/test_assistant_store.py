import hashlib

from app.core.config import Settings
from app.modules.assistant.store import ProfileVectorStore, read_index_meta, write_index_meta


def fake_embed(texts):
    out = []
    for t in texts:
        v = [0.0] * 8
        for ch in t:
            v[int(hashlib.md5(ch.encode()).hexdigest(), 16) % 8] += 1.0
        n = sum(x * x for x in v) ** 0.5 or 1.0
        out.append([x / n for x in v])
    return out


def _settings(tmp_path):
    return Settings(
        _env_file=None,
        jwt_secret_key="t",
        assistant_chroma_path=str(tmp_path / "chroma"),
        assistant_embedding_model="fake",
        assistant_embedding_api_endpoint="http://fake",
        assistant_embedding_api_key="fake",
    )


def test_build_load_search_roundtrip(tmp_path):
    store = ProfileVectorStore(_settings(tmp_path), fake_embed)
    n = store.build(
        [
            {"text": "【a.txt】\nFastAPI 分层", "metadata": {"source": "a.txt", "part": 0}},
            {"text": "【b.txt】\n旅行随笔", "metadata": {"source": "b.txt", "part": 0}},
        ]
    )
    assert n == 2 and store.doc_count == 2
    hits = store.search("FastAPI 分层", query_embedding=fake_embed(["FastAPI 分层"])[0])
    assert hits and hits[0][0] == 0
    assert store.get_meta(hits[0][0])["source"] == "a.txt"


def test_persistence_across_instances(tmp_path):
    s = _settings(tmp_path)
    ProfileVectorStore(s, fake_embed).build(
        [{"text": "【a.txt】\n内容", "metadata": {"source": "a.txt", "part": 0}}]
    )
    fresh = ProfileVectorStore(s, fake_embed)
    assert fresh.load_for_query() == 1
    assert fresh.get_doc(0).startswith("【a.txt】")


def test_hybrid_fusion_uses_bm25(tmp_path):
    s = _settings(tmp_path)
    s.assistant_hybrid_search_enabled = True
    store = ProfileVectorStore(s, fake_embed)
    store.build(
        [
            {
                "text": "【a.txt】\n量子力学纠缠态" + "填充" * 300,
                "metadata": {"source": "a.txt", "part": 0},
            }
        ]
    )
    hits = store.search("量子力学纠缠态", query_embedding=fake_embed(["完全无关内容"])[0])
    assert hits and hits[0][0] == 0  # 查询向量无关时，BM25 精确词命中仍上榜


def test_index_meta_roundtrip(tmp_path):
    p = str(tmp_path / "chroma")
    assert read_index_meta(p) is None
    write_index_meta(
        p,
        {"fingerprint": "fp", "sources": 1, "chunks": 2, "built_at": "2026-11-25T00:00:00+00:00"},
    )
    assert read_index_meta(p)["fingerprint"] == "fp"
