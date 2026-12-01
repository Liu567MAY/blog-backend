import hashlib

import pytest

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


def _equidistant_embedding(texts):
    """构造与给定各文本向量等距的单位查询向量（归一化角平分线）。

    fake_embed 是 8 维字符哈希，MD5 桶碰撞使任意"无关文本"都难以与文档向量正交；
    角平分线 q = normalize(d0 + d1) 对两个单位向量满足 q·d0 == q·d1，
    故 L2 距离相等 → 归一化向量分均为 0（chroma float32 存储引入 ~1e-8 噪声）。
    """
    vecs = fake_embed(texts)
    summed = [sum(v[i] for v in vecs) for i in range(8)]
    n = sum(x * x for x in summed) ** 0.5
    return [x / n for x in summed]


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
    # 单文档 + 无关查询向量 → 向量分 0，BM25 归一化 1 → 融合分 = bm25_weight = 0.3
    assert hits[0][1] == pytest.approx(0.3)


def test_bm25_flips_ordering_when_vectors_equidistant(tmp_path):
    s = _settings(tmp_path)
    s.assistant_hybrid_search_enabled = True
    store = ProfileVectorStore(s, fake_embed)
    t0 = "【a.txt】\n苹果香蕉橘子"
    t1 = "【b.txt】\n量子力学纠缠态实验"
    store.build(
        [
            {"text": t0, "metadata": {"source": "a.txt", "part": 0}},
            {"text": t1, "metadata": {"source": "b.txt", "part": 0}},
        ]
    )
    # 等距查询向量 → 两文档归一化向量分均为 0；BM25 查询词只命中 pos1 → 归一化 1.0
    hits = store.search("量子力学纠缠态", query_embedding=_equidistant_embedding([t0, t1]))
    assert hits[0][0] == 1
    assert hits[0][1] == pytest.approx(0.3)  # BM25 在向量分为 0 时仍决定排序，钉死 0.3 权重


def test_hybrid_off_ignores_bm25(tmp_path):
    s = _settings(tmp_path)
    s.assistant_hybrid_search_enabled = False
    store = ProfileVectorStore(s, fake_embed)
    t0 = "【a.txt】\n苹果香蕉橘子"
    t1 = "【b.txt】\n量子力学纠缠态实验"
    store.build(
        [
            {"text": t0, "metadata": {"source": "a.txt", "part": 0}},
            {"text": t1, "metadata": {"source": "b.txt", "part": 0}},
        ]
    )
    hits = store.search("量子力学纠缠态", query_embedding=_equidistant_embedding([t0, t1]))
    assert hits
    # 关闭混合检索后无 BM25 贡献（若泄漏会出现 0.3）；abs 容差吸收 chroma float32 噪声
    assert all(score == pytest.approx(0.0, abs=1e-6) for _, score in hits)


def test_index_meta_roundtrip(tmp_path):
    p = str(tmp_path / "chroma")
    assert read_index_meta(p) is None
    write_index_meta(
        p,
        {"fingerprint": "fp", "sources": 1, "chunks": 2, "built_at": "2026-11-25T00:00:00+00:00"},
    )
    assert read_index_meta(p)["fingerprint"] == "fp"
