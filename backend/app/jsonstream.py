"""流式 JSON 字段提取。

模型返回的是 JSON，但在流式场景下我们拿到的是半截字符串。
这里做一个轻量状态机，把"已经能确定"的字符串字段先取出来，
前端就能边收边渲染参考回答，而不是盯着转圈。
"""
from __future__ import annotations

import re

_KEY = re.compile(r'"([A-Za-z_][A-Za-z0-9_]*)"\s*:\s*"')


def extract_strings(buffer: str, keys: set[str] | None = None) -> dict[str, tuple[str, bool]]:
    """从可能不完整的 JSON 文本里取出字符串字段。

    返回 {字段名: (已确定的值, 是否已经读到结束引号)}。
    尚未出现的字段不会出现在结果里。
    """
    found: dict[str, tuple[str, bool]] = {}
    pos = 0
    while True:
        match = _KEY.search(buffer, pos)
        if match is None:
            break
        name = match.group(1)
        i = match.end()
        chunk: list[str] = []
        closed = False
        while i < len(buffer):
            char = buffer[i]
            if char == "\\" and i + 1 < len(buffer):
                # 转义序列：直接透传，交给 json 解析最终处理
                chunk.append(buffer[i : i + 2])
                i += 2
                continue
            if char == '"':
                closed = True
                i += 1
                break
            chunk.append(char)
            i += 1
        if keys is None or name in keys:
            found[name] = ("".join(chunk), closed)
        pos = i
        if not closed:
            break
    return found
