"""AI 调用层：一个入口，三种 provider，统一错误语义。

设计要点（面试可以照这个讲）：
1. 超时分层：连接超时短、读超时长，避免慢连接拖垮整个请求；
2. 只对可重试错误重试：429 / 5xx / 网络抖动；4xx 参数错误不重试；
3. 结构化输出两次校验：提示词要 JSON，服务端再用 Pydantic 兜一层；
4. 错误信息脱敏：日志只记异常类型和状态码，绝不回显 Key 与用户内容；
5. mock provider：没有 Key 也能把整条链路跑通，方便本地开发和自动化测试。
"""
from __future__ import annotations

import asyncio
import json
import logging
import random
import re
import time
from dataclasses import dataclass
from typing import Any, AsyncIterator

import httpx
from pydantic import BaseModel, ValidationError

from app.config import PROVIDER_PRESETS, Settings, load as load_settings

logger = logging.getLogger("offerpilot.ai")

RETRY_STATUS = {408, 409, 425, 429, 500, 502, 503, 504}
FENCE = chr(96) * 3  # 三个反引号，模型偶尔会把 JSON 包在 Markdown 代码块里


class AIError(Exception):
    """带 HTTP 语义的 AI 错误，消息可以直接展示给用户。"""

    def __init__(self, message: str, *, status: int = 503, code: str = "ai_unavailable"):
        super().__init__(message)
        self.message = message
        self.status = status
        self.code = code


# 兼容旧模块名（历史代码 from app.deepseek import AIServiceError）
AIServiceError = AIError


@dataclass(frozen=True)
class AIContext:
    provider: str
    model: str
    base_url: str
    api_key: str


def context_for(settings: Settings, provider: str | None = None, model: str | None = None,
                key: str | None = None) -> AIContext:
    """把「用户请求头 > 环境变量」合并成一个调用上下文。"""
    name = (provider or settings.provider or "deepseek").strip().lower()
    if name == "mock":
        return AIContext(provider="mock", model="mock-1", base_url="mock://local", api_key="")
    if name not in ("deepseek", "openai", "custom"):
        raise AIError("不支持的 AI 服务商", status=400, code="bad_provider")

    if name == "custom":
        base_url = (settings.api_base or "").strip()
        if not base_url.startswith(("http://", "https://")):
            raise AIError("自定义服务商需要配置 OFFERPILOT_API_BASE", status=400, code="bad_base")
        default_model = settings.model or "custom-model"
    else:
        base_url, default_model = PROVIDER_PRESETS[name]

    api_key = (key if key is not None else settings.api_key).strip()
    if not api_key and name != "custom":
        raise AIError("AI 服务尚未配置", status=503, code="no_key")

    return AIContext(provider=name, model=(model or settings.model or default_model),
                     base_url=base_url, api_key=api_key)


def loads_json(text: str) -> Any:
    """容忍模型输出里的 Markdown 包裹和多余逗号。"""
    text = (text or "").strip()
    if text.startswith(FENCE):
        text = text[len(FENCE):].lstrip("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ\n ")
        text = text.rstrip()
        if text.endswith(FENCE):
            text = text[: -len(FENCE)]
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        raise AIError("AI 返回内容无法解析", status=502, code="bad_payload")
    candidate = text[start : end + 1]
    try:
        return json.loads(candidate)
    except json.JSONDecodeError:
        repaired = re.sub(r",\s*([}\]])", r"\1", candidate)
        try:
            return json.loads(repaired)
        except json.JSONDecodeError as exc:
            raise AIError("AI 返回内容无法解析", status=502, code="bad_payload") from exc


class AIClient:
    def __init__(self, settings: Settings | None = None):
        self._settings = settings or load_settings()

    # ------------------------------------------------------------------ 对外接口
    async def complete_json(self, *, purpose: str, system: str, data: dict, schema: type[BaseModel],
                            ctx: AIContext, session_id: int | None = None) -> BaseModel:
        if ctx.provider == "mock":
            payload = mock_payload(purpose, data)
            self._record(purpose, ctx, 0, True, 1, session_id)
            return schema.model_validate(payload)

        text = await self._chat(purpose, system, data, ctx, session_id)
        try:
            return schema.model_validate(loads_json(text))
        except ValidationError as exc:
            logger.warning("schema mismatch purpose=%s fields=%s", purpose,
                           [str(err["loc"]) for err in exc.errors()][:3])
            raise AIError("AI 返回格式不符合预期，请重试", status=502, code="bad_schema") from exc

    async def stream_json(self, *, purpose: str, system: str, data: dict, ctx: AIContext,
                          session_id: int | None = None) -> AsyncIterator[str]:
        """逐段吐出模型返回的原始文本，由调用方决定怎么解释。"""
        if ctx.provider == "mock":
            text = json.dumps(mock_payload(purpose, data), ensure_ascii=False)
            for index in range(0, len(text), 24):
                await asyncio.sleep(0.01)
                yield text[index : index + 24]
            return

        payload = self._payload(system, data, ctx, stream=True)
        started = time.perf_counter()
        ok = False
        try:
            async with httpx.AsyncClient(timeout=self._timeouts()) as client:
                async with client.stream("POST", ctx.base_url, headers=self._headers(ctx),
                                         json=payload) as response:
                    if response.status_code >= 400:
                        await response.aread()
                        raise AIError("AI 服务暂时不可用", status=503, code="upstream")
                    async for line in response.aiter_lines():
                        if not line.startswith("data:"):
                            continue
                        chunk = line[5:].strip()
                        if not chunk or chunk == "[DONE]":
                            continue
                        try:
                            event = json.loads(chunk)
                            delta = event["choices"][0]["delta"].get("content")
                        except (json.JSONDecodeError, KeyError, IndexError, TypeError):
                            continue
                        if delta:
                            ok = True
                            yield delta
        except httpx.TimeoutException as exc:
            raise AIError("AI 服务响应超时，请重试", status=504, code="timeout") from exc
        except httpx.HTTPError as exc:
            raise AIError("AI 服务暂时不可用", status=503, code="upstream") from exc
        finally:
            self._record(purpose, ctx, int((time.perf_counter() - started) * 1000), ok, 1, session_id)

    # ------------------------------------------------------------------ 内部实现
    def _timeouts(self) -> httpx.Timeout:
        return httpx.Timeout(self._settings.timeout, connect=10.0, pool=10.0)

    def _headers(self, ctx: AIContext) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if ctx.api_key:
            headers["Authorization"] = "Bearer " + ctx.api_key
        return headers

    def _payload(self, system: str, data: dict, ctx: AIContext, *, stream: bool) -> dict:
        payload: dict[str, Any] = {
            "model": ctx.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": json.dumps(data, ensure_ascii=False)},
            ],
            "temperature": 0.4,
            "max_tokens": 2048,
            "stream": stream,
        }
        if not stream:
            payload["response_format"] = {"type": "json_object"}
        return payload

    async def _chat(self, purpose: str, system: str, data: dict, ctx: AIContext,
                    session_id: int | None) -> str:
        attempts = 0
        last: AIError | None = None
        started = time.perf_counter()

        for attempt in range(self._settings.max_retries + 1):
            attempts = attempt + 1
            try:
                text = await self._post(system, data, ctx)
                self._record(purpose, ctx, int((time.perf_counter() - started) * 1000),
                             True, attempts, session_id)
                return text
            except AIError as exc:
                last = exc
                # 只有服务端可恢复的错误才值得重试
                if exc.status not in (502, 503, 504) or attempt >= self._settings.max_retries:
                    break
                await asyncio.sleep(min(4.0, 0.6 * (2 ** attempt)) * (0.7 + random.random() * 0.6))

        self._record(purpose, ctx, int((time.perf_counter() - started) * 1000), False, attempts, session_id)
        assert last is not None
        raise last

    async def _post(self, system: str, data: dict, ctx: AIContext) -> str:
        payload = self._payload(system, data, ctx, stream=False)
        try:
            async with httpx.AsyncClient(timeout=self._timeouts()) as client:
                response = await client.post(ctx.base_url, headers=self._headers(ctx), json=payload)
                if response.status_code == 400 and "response_format" in response.text:
                    # 部分兼容网关不支持 response_format，去掉再试一次
                    payload.pop("response_format", None)
                    response = await client.post(ctx.base_url, headers=self._headers(ctx), json=payload)
        except httpx.TimeoutException as exc:
            raise AIError("AI 服务响应超时，请重试", status=504, code="timeout") from exc
        except httpx.HTTPError as exc:
            logger.warning("upstream error type=%s", type(exc).__name__)
            raise AIError("AI 服务暂时不可用", status=503, code="upstream") from exc

        if response.status_code in RETRY_STATUS:
            raise AIError("AI 服务繁忙，请稍后重试", status=503, code="upstream_busy")
        if response.status_code >= 400:
            logger.warning("upstream status=%s body=%s", response.status_code, response.text[:200])
            raise AIError("AI 服务调用失败", status=502, code="upstream_4xx")
        try:
            return response.json()["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise AIError("AI 返回内容无法解析", status=502, code="bad_payload") from exc

    def _record(self, purpose: str, ctx: AIContext, latency_ms: int, ok: bool, attempts: int,
                session_id: int | None) -> None:
        """调用记录只用于统计，写失败不影响主流程。"""
        try:
            from app import db as db_module

            with db_module.connection() as conn:
                conn.execute(
                    "INSERT INTO ai_calls(purpose,provider,model,latency_ms,ok,error_type,attempts)"
                    " VALUES(?,?,?,?,?,?,?)",
                    (purpose, ctx.provider, ctx.model, latency_ms, 1 if ok else 0,
                     None if ok else "failed", attempts),
                )
        except Exception as exc:  # noqa: BLE001 - 统计失败必须静默
            logger.debug("record ai call failed: %s", type(exc).__name__)


# ---------------------------------------------------------------------- mock 实现
_MOCK_QUESTIONS = [
    "请结合「{title}」这个岗位，讲讲你最有代表性的一个项目，重点说你负责的部分。",
    "在「{title}」的工作里，你觉得最难的技术点会是什么？你做过哪些准备？",
    "如果上线后接口错误率突然升高，你会按什么顺序排查？",
    "请讲一次你和别人协作时出现分歧、最后达成一致的经历。",
    "你怎么验证 AI 输出的正确性？举一个你实际遇到的例子。",
    "如果让你把这个岗位的某项工作流程自动化，你会怎么拆解？",
    "你最近学了什么新技术？是怎么学的，怎么确认自己真的会了？",
    "你希望在这份实习里成长成什么样？",
]
_MOCK_CATEGORIES = ["项目经验", "技术基础", "问题解决", "团队协作", "AI应用", "系统设计", "学习成长", "岗位匹配"]


def mock_payload(purpose: str, data: dict) -> dict:
    """确定性 mock：同样的输入永远给同样的输出，方便测试。"""
    if purpose == "questions":
        count = int(data.get("count") or 3)
        title = (data.get("job") or {}).get("title") or "目标岗位"
        questions = []
        for index in range(count):
            template = _MOCK_QUESTIONS[index % len(_MOCK_QUESTIONS)]
            questions.append({
                "content": template.format(title=title),
                "category": _MOCK_CATEGORIES[index % len(_MOCK_CATEGORIES)],
                "difficulty": min(5, 2 + index % 4),
            })
        return {"questions": questions}

    if purpose in ("score", "score_answer", "score_follow_up"):
        answer = str(data.get("answer") or "")
        length = len(answer)
        accuracy = max(2, min(10, 4 + length // 120))
        completeness = max(2, min(10, 3 + length // 90))
        expression = max(2, min(10, 5 + (2 if "。" in answer or "，" in answer else 0)))
        weak = accuracy < 7
        return {
            "scores": {"accuracy": accuracy, "completeness": completeness, "expression": expression},
            "core_issue": "回答缺少具体的项目细节和量化结果" if weak else "整体达到要求，细节还可以更具体",
            "improvement": "用 STAR 结构组织答案：先讲背景，再讲你的动作，最后给结果和复盘。"
                           if weak else "可以在结尾补一句复盘，让回答更完整。",
            "reference_answer": "我会先说明项目背景和我的职责，再讲具体的实现方案与取舍，最后用数据说明结果。",
            "tag": "项目细节" if weak else "表达结构",
            "follow_up": "你刚才提到的方案，如果数据量再涨十倍，哪里会先撑不住？" if weak else "",
        }

    if purpose == "summary":
        return {
            "strengths": ["表达比较流畅，能听懂问题再作答", "对项目背景交代清楚"],
            "improvements": ["回答普遍缺少量化结果，建议补上具体数字",
                             "追问时容易发散，先给结论再展开"],
            "next_steps": ["用 STAR 结构重写两个最弱回答",
                           "准备三个可以被追问三层以上的项目细节"],
            "advice": "把每个回答都落到「我做了什么、结果如何」上，你的面试会明显更稳。",
        }
    return {}


CLIENT = AIClient()


async def generate(system_prompt: str, data: dict, response_type, *, provider="deepseek",
                   model=None, user_key=None):
    """旧接口的兼容包装：老调用方不用改。"""
    settings = load_settings()
    ctx = context_for(settings, provider=provider, model=model, key=user_key)
    result = await CLIENT.complete_json(purpose="legacy", system=system_prompt, data=data,
                                        schema=response_type, ctx=ctx)
    if hasattr(result, "source"):
        try:
            result.source = ctx.provider if ctx.provider != "mock" else "deepseek"
        except (AttributeError, ValueError):
            pass
    return result
