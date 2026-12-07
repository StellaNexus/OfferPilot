"""运行配置。

所有可变项都从环境变量读取，本地开发和线上部署共用同一套代码：
    OFFERPILOT_PROVIDER   mock | deepseek | openai | custom
    OFFERPILOT_MODEL      覆盖默认模型名
    OFFERPILOT_API_KEY    服务端自带 Key（用户没带 Key 时使用）
    OFFERPILOT_API_BASE   自定义 OpenAI 兼容网关地址（provider=custom 时必填）
    OFFERPILOT_TIMEOUT    单次上游调用超时秒数
    OFFERPILOT_RETRIES    失败重试次数
    OFFERPILOT_TOKEN      接口访问口令；为空表示不校验（仅限本机开发）
    OFFERPILOT_RATE       每个来源每分钟允许的写操作次数
    OFFERPILOT_CORS       允许跨域的来源，逗号分隔
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field


def _int(name: str, default: int, *, low: int = 0, high: int = 10**6) -> int:
    try:
        value = int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default
    return max(low, min(high, value))


def _float(name: str, default: float, *, low: float = 0.0, high: float = 10**6) -> float:
    try:
        value = float(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default
    return max(low, min(high, value))


# 各模式默认题目数量。题目越多，成本和耗时越高，这里刻意保持克制。
MODE_QUESTION_COUNT = {"quick": 3, "standard": 5, "full_interview": 8}

# 每个 provider 的默认入口和模型；custom 走用户自己的 OpenAI 兼容地址。
PROVIDER_PRESETS = {
    "deepseek": ("https://api.deepseek.com/chat/completions", "deepseek-chat"),
    "openai": ("https://api.openai.com/v1/chat/completions", "gpt-4o-mini"),
}


@dataclass(frozen=True)
class Settings:
    provider: str
    model: str | None
    api_key: str
    api_base: str | None
    timeout: float
    max_retries: int
    db_path: str
    access_token: str
    rate_limit: int
    rate_window: float
    cors_origins: tuple[str, ...]
    max_answer_chars: int
    follow_up_threshold: float
    max_follow_ups: int

    @property
    def allow_mock(self) -> bool:
        # 只在本机开发且没有配置真实 Key 时才允许 mock，避免线上"假 AI"。
        return self.provider == "mock" or not self.api_key

    @property
    def auth_required(self) -> bool:
        return bool(self.access_token)


def load() -> Settings:
    """每次调用都重新读取环境变量：测试里可以随时 monkeypatch。"""
    provider = (os.environ.get("OFFERPILOT_PROVIDER") or "deepseek").strip().lower()
    if provider not in ("mock", "deepseek", "openai", "custom"):
        provider = "deepseek"

    preset_base = ""
    preset_model = ""
    if provider in PROVIDER_PRESETS:
        preset_base, preset_model = PROVIDER_PRESETS[provider]

    key = os.environ.get("OFFERPILOT_API_KEY", "").strip()
    if not key and provider == "deepseek":
        key = os.environ.get("DEEPSEEK_API_KEY", "").strip()  # 兼容旧变量名
    if not key and provider == "openai":
        key = os.environ.get("OPENAI_API_KEY", "").strip()

    cors = tuple(
        item.strip()
        for item in os.environ.get(
            "OFFERPILOT_CORS", "http://localhost:8000,http://127.0.0.1:8000"
        ).split(",")
        if item.strip()
    )

    return Settings(
        provider=provider,
        model=(os.environ.get("OFFERPILOT_MODEL", "").strip() or preset_model or None),
        api_key=key,
        api_base=(os.environ.get("OFFERPILOT_API_BASE", "").strip() or preset_base or None),
        timeout=_float("OFFERPILOT_TIMEOUT", 60.0, low=5.0, high=180.0),
        max_retries=_int("OFFERPILOT_RETRIES", 2, low=0, high=5),
        db_path=os.environ.get("OFFERPILOT_DB", "offerpilot.sqlite3"),
        access_token=os.environ.get("OFFERPILOT_TOKEN", "").strip(),
        rate_limit=_int("OFFERPILOT_RATE", 60, low=1, high=100000),
        rate_window=_float("OFFERPILOT_RATE_WINDOW", 60.0, low=1.0, high=3600.0),
        cors_origins=cors,
        max_answer_chars=_int("OFFERPILOT_MAX_ANSWER", 4000, low=200, high=20000),
        follow_up_threshold=_float("OFFERPILOT_FOLLOW_UP_THRESHOLD", 7.0, low=0.0, high=10.0),
        max_follow_ups=_int("OFFERPILOT_MAX_FOLLOW_UPS", 2, low=0, high=5),
    )
