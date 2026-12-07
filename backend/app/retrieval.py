"""轻量检索：把岗位描述和题库做匹配。

没有引入向量库，原因是：题库只有几十条，bm25 级别的字面匹配已经够用，
而且零依赖、可解释、可单测。真正的升级路径写在这里，方便后续替换：

    替换点只有 retrieve() 一个函数。
    上 bge-small-zh-v1.5 + Chroma 时，把 _score() 换成余弦相似度即可，
    调用方（engine）完全不用改。

中文没有空格，这里用"二元组 + 英文分词"做 token，配合 IDF 抑制高频词。
"""
from __future__ import annotations

import json
import math
import re
from functools import lru_cache
from pathlib import Path

_DATA = Path(__file__).parent / "data" / "question_bank.json"
_TOKEN = re.compile(r"[a-z0-9+#.]+|[\u4e00-\u9fff]")


@lru_cache(maxsize=1)
def bank() -> list[dict]:
    with _DATA.open(encoding="utf-8") as handle:
        return json.load(handle)


def tokenize(text: str) -> list[str]:
    """英文/数字保持原样，中文切成二元组（单字也保留，兜底短查询）。"""
    raw = _TOKEN.findall(text.lower())
    tokens: list[str] = []
    han: list[str] = []

    def flush() -> None:
        if not han:
            return
        if len(han) == 1:
            tokens.append(han[0])
        tokens.extend(han[i] + han[i + 1] for i in range(len(han) - 1))
        han.clear()

    for item in raw:
        if "\u4e00" <= item[0] <= "\u9fff" and len(item) == 1:
            han.append(item)
        else:
            flush()
            tokens.append(item)
            if len(item) > 3 and item.isascii():
                tokens.append(item[:3])  # 处理 k8s / rag 之类前缀
    flush()
    return tokens


@lru_cache(maxsize=1)
def _idf() -> dict[str, float]:
    docs = [tokenize(item["text"] + " " + item.get("tags", "")) for item in bank()]
    df: dict[str, int] = {}
    for tokens in docs:
        for token in set(tokens):
            df[token] = df.get(token, 0) + 1
    total = len(docs)
    return {token: math.log((total + 1) / (count + 0.5)) for token, count in df.items()}


def _score(query: set[str], item: dict) -> float:
    tokens = set(tokenize(item["text"] + " " + item.get("tags", "")))
    if not tokens:
        return 0.0
    idf = _idf()
    overlap = query & tokens
    if not overlap:
        return 0.0
    # 命中词的 IDF 之和 / 题目自身的词量，避免长题占便宜
    return sum(idf.get(token, 1.0) for token in overlap) / math.sqrt(len(tokens))


def retrieve(text: str, k: int = 6) -> list[dict]:
    """返回与文本最相关的 k 道历史题，作为出题时的考察角度参考。"""
    if not text or not text.strip():
        return bank()[:k]
    query = set(tokenize(text))
    ranked = sorted(bank(), key=lambda item: _score(query, item), reverse=True)
    picked = [item for item in ranked if _score(query, item) > 0][:k]
    return picked or bank()[:k]


def stats() -> dict:
    items = bank()
    categories: dict[str, int] = {}
    for item in items:
        categories[item["category"]] = categories.get(item["category"], 0) + 1
    return {"count": len(items), "categories": categories}
