from app.modules.assistant.bm25 import BM25Scorer


def test_chinese_query_ranks_relevant_doc_first():
    s = BM25Scorer()
    s.fit(["FastAPI 后端分层架构与 SQLAlchemy 实践", "Java 并发编程笔记", "旅行随笔：宜昌的夏天"])
    hits = s.search("FastAPI 分层", top_k=3)
    assert hits and hits[0][0] == 0
    assert all(score > 0 for _, score in hits)


def test_empty_corpus_returns_empty():
    s = BM25Scorer()
    s.fit([])
    assert s.search("任意") == []
    assert s.doc_count == 0


def test_unmatched_query_returns_empty():
    s = BM25Scorer()
    s.fit(["FastAPI 后端"])
    assert s.search("量子力学纠缠") == []
