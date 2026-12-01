"""博客个人知识助手 BM25 关键词检索。"""
import math
from collections import Counter

import jieba
import numpy as np


class BM25Scorer:
    """BM25 关键词检索器，使用 jieba 中文分词。倒排索引 + numpy 向量化打分。"""

    def __init__(self, k1: float = 1.5, b: float = 0.75):
        self.k1 = k1
        self.b = b
        self._doc_texts: list[str] = []
        self._avgdl: float = 0.0
        self._idf: dict[str, float] = {}
        # term -> (doc_ids, tfs)：仅包含出现过该词的文档
        self._postings: dict[str, tuple[np.ndarray, np.ndarray]] = {}
        # 每篇文档的长度归一化项 k1*(1-b+b*dl/avgdl)，打分时分母 = tf + 该项
        self._len_norm: np.ndarray | None = None

    @staticmethod
    def tokenize(text: str) -> list[str]:
        return [t for t in jieba.cut(text) if t.strip()]

    def fit(self, documents: list[str]) -> None:
        self._doc_texts = documents
        tokenized = [self.tokenize(doc) for doc in documents]
        doc_lengths = [len(doc) for doc in tokenized]
        self._avgdl = sum(doc_lengths) / max(len(doc_lengths), 1)
        self._len_norm = np.asarray(
            [self.k1 * (1.0 - self.b + self.b * dl / max(self._avgdl, 1.0)) for dl in doc_lengths],
            dtype=float,
        )

        N = len(tokenized)
        df = Counter()
        postings: dict[str, tuple[list[int], list[int]]] = {}
        for i, doc in enumerate(tokenized):
            freq = Counter(doc)
            df.update(freq.keys())
            for term, tf in freq.items():
                ids, tfs = postings.setdefault(term, ([], []))
                ids.append(i)
                tfs.append(tf)
        self._postings = {
            term: (np.asarray(ids, dtype=np.int32), np.asarray(tfs, dtype=np.int32))
            for term, (ids, tfs) in postings.items()
        }

        self._idf = {
            term: math.log((N - freq + 0.5) / (freq + 0.5) + 1.0)
            for term, freq in df.items()
        }

    def search(self, query: str, top_k: int = 10) -> list[tuple[int, float]]:
        scores = np.zeros(len(self._doc_texts), dtype=float)
        for term in self.tokenize(query):
            idf_val = self._idf.get(term)
            posting = self._postings.get(term) if idf_val is not None else None
            if posting is None:
                continue
            doc_ids, tfs = posting
            tf = tfs.astype(float)
            denom = tf + self._len_norm[doc_ids]
            np.add.at(scores, doc_ids, idf_val * (tf * (self.k1 + 1.0)) / denom)
        top_indices = np.argsort(scores)[::-1][:top_k]
        return [(int(i), float(scores[i])) for i in top_indices if scores[i] > 0]

    @property
    def doc_count(self) -> int:
        return len(self._doc_texts)
