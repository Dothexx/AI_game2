"""把事件文本换成有区分度的向量：TF-IDF + SVD，纯 numpy。

为什么要换：32 维 bigram 哈希在长中文文本上会饱和——实测两两余弦均值 0.67，
等于所有句子长得都差不多。模型于是无法从文本判断"这句话会改变哪条事实"。

这里做的是标准的三步：字符 bigram 计数 → TF-IDF → SVD 降到 64 维，最后 L2 归一。
只用训练集拟合**是刻意的**：迁移实验里必须让编码器只见过源世界的文本，
否则"跨剧本"这个结论就掺了目标世界的答案。
"""

from __future__ import annotations

import math
import re
import zlib

import numpy as np

_KEEP = re.compile(r"[\u4e00-\u9fffA-Za-z0-9]")


def _grams(text: str) -> dict:
    chars = [ch for ch in str(text) if _KEEP.match(ch)]
    grams = {}
    if len(chars) < 2:
        return grams
    for first, second in zip(chars, chars[1:]):
        key = zlib.crc32((first + second).encode("utf-8"))
        grams[key] = grams.get(key, 0) + 1
    return grams


class TextVectorizer:
    """字符 bigram 的 TF-IDF + SVD。拟合一次，之后可存可读。"""

    def __init__(self, dim: int = 64, min_df: int = 2):
        self.dim = dim
        self.min_df = min_df
        self.vocab = {}          # crc32 -> 列号
        self.idf = np.zeros(0)
        self.components = np.zeros((0, 0))

    # ---------------------------------------------------------------- 拟合
    def fit(self, texts: list) -> "TextVectorizer":
        docs = [_grams(text) for text in texts]
        df = {}
        for grams in docs:
            for key in grams:
                df[key] = df.get(key, 0) + 1
        kept = [key for key, count in df.items() if count >= self.min_df]
        kept.sort()
        self.vocab = {key: index for index, key in enumerate(kept)}

        matrix = np.zeros((len(docs), len(kept)))
        for row, grams in enumerate(docs):
            for key, count in grams.items():
                column = self.vocab.get(key)
                if column is not None:
                    matrix[row, column] = 1.0 + math.log(count)
        self.idf = np.array([math.log((1.0 + len(docs)) / (1.0 + df[key])) + 1.0
                             for key in kept])
        matrix *= self.idf

        if matrix.shape[1] == 0 or matrix.shape[0] < 2:
            self.components = np.zeros((0, matrix.shape[1]))
            return self

        # 文档数远小于词表，走 Gram 矩阵的对称特征分解，别直接 SVD 大矩阵
        gram = matrix @ matrix.T
        values, vectors = np.linalg.eigh(gram)
        order = np.argsort(values)[::-1][:min(self.dim, len(values))]
        values, vectors = values[order], vectors[:, order]
        keep = values > 1e-9
        values, vectors = values[keep], vectors[:, keep]
        self.components = (vectors / np.sqrt(values)).T @ matrix
        return self

    # ---------------------------------------------------------------- 变换
    def transform(self, texts: list) -> np.ndarray:
        width = self.components.shape[1] if self.components.size else len(self.vocab)
        matrix = np.zeros((len(texts), width))
        for row, text in enumerate(texts):
            for key, count in _grams(text).items():
                column = self.vocab.get(key)
                if column is not None:
                    matrix[row, column] = (1.0 + math.log(count)) * self.idf[column]
        if self.components.size == 0:
            return np.zeros((len(texts), max(self.dim, 1)))
        out = matrix @ self.components.T
        norm = np.linalg.norm(out, axis=1, keepdims=True)
        return np.divide(out, np.maximum(norm, 1e-9))

    def covers(self, text: str) -> bool:
        """这句话的全部字符 bigram 都在拟合词表里。没有词表就读不了。"""
        grams = _grams(text)
        return bool(self.vocab) and bool(grams) and all(key in self.vocab for key in grams)

    # ---------------------------------------------------------------- 存取
    def save(self, path: str) -> None:
        np.savez(path, idf=self.idf, components=self.components,
                 meta=np.array(f"{self.dim}|{self.min_df}"),
                 keys=np.array(sorted(self.vocab), dtype=np.int64),
                 columns=np.array([self.vocab[k] for k in sorted(self.vocab)],
                                  dtype=np.int64))

    @classmethod
    def load(cls, path: str) -> "TextVectorizer":
        with np.load(path, allow_pickle=False) as data:
            dim, min_df = (int(x) for x in str(data["meta"]).split("|"))
            vector = cls(dim=dim, min_df=min_df)
            vector.idf = np.array(data["idf"])
            vector.components = np.array(data["components"])
            keys, columns = np.array(data["keys"]), np.array(data["columns"])
            vector.vocab = {int(k): int(c) for k, c in zip(keys, columns)}
        return vector


def mean_pairwise_cosine(vectors: np.ndarray, limit: int = 300) -> float:
    """诊断用：这批向量彼此有多像。越高说明区分度越差。"""
    if len(vectors) < 2:
        return 0.0
    sample = vectors[:limit]
    gram = sample @ sample.T
    upper = gram[np.triu_indices(len(sample), k=1)]
    return float(upper.mean())
