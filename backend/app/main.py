"""应用入口。

三层结构：
    /api/v1/*   —— 新接口（前端、Android 用这套）
    /health /ai/test /practice/questions /practice/feedback
                —— V1 旧接口，保持可用，老客户端不受影响
    /           —— 内置网页版，静态资源在 /static
"""
from __future__ import annotations

import logging
import os
import re
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app import db, engine
from app.ai import AIError
from app.api import router as api_router
from app.config import load as load_settings
from app.deepseek import AIServiceError, FEEDBACK_PROMPT, QUESTIONS_PROMPT, generate
from app.models import (
    ConnectionResponse,
    FeedbackRequest,
    FeedbackResponse,
    QuestionsRequest,
    QuestionsResponse,
)
from app.routes import router as legacy_router

VERSION = "1.0.0"
WEB_DIR = Path(__file__).resolve().parent.parent / "web"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("offerpilot")


@asynccontextmanager
async def lifespan(application: FastAPI):
    with db.connection():
        pass  # 启动即完成建表/补列，避免首个请求承担迁移成本
    settings = load_settings()
    logger.info(
        "OfferPilot %s 启动 provider=%s mock=%s auth=%s db=%s",
        VERSION, settings.provider, settings.allow_mock, settings.auth_required, settings.db_path,
    )
    yield
    logger.info("OfferPilot 已停止")


# 反向代理挂了子路径（如 http://host/offerpilot/）时，用它让文档和链接指向正确位置。
ROOT_PATH = os.environ.get("OFFERPILOT_ROOT_PATH", "").strip().rstrip("/")

app = FastAPI(title="OfferPilot API", version=VERSION, lifespan=lifespan, root_path=ROOT_PATH)
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(load_settings().cors_origins) or ["*"],
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["*"],
    expose_headers=["X-Request-Id", "X-Response-Time"],
)


@app.middleware("http")
async def trace(request: Request, call_next):
    """给每个请求一个 id 和耗时，排障时不用再猜是哪一次调用。"""
    rid = request.headers.get("x-request-id") or uuid.uuid4().hex[:12]
    started = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        logger.exception("请求异常 rid=%s %s %s", rid, request.method, request.url.path)
        raise
    elapsed = (time.perf_counter() - started) * 1000
    response.headers["X-Request-Id"] = rid
    response.headers["X-Response-Time"] = f"{elapsed:.0f}ms"
    if request.url.path.startswith("/api/v1") or elapsed > 3000:
        logger.info("%s %s %s %.0fms", request.method, request.url.path, response.status_code, elapsed)
    return response


# ------------------------------------------------------------------ 异常
@app.exception_handler(AIError)
async def handle_ai_error(request: Request, exc: AIError) -> JSONResponse:
    logger.warning("AI 调用失败 %s: %s", exc.code, exc.message)
    return JSONResponse(status_code=exc.status,
                        content={"detail": exc.message, "code": exc.code})


@app.exception_handler(engine.PracticeError)
async def handle_practice_error(request: Request, exc: engine.PracticeError) -> JSONResponse:
    return JSONResponse(status_code=exc.status, content={"detail": exc.message})


# ------------------------------------------------------------------ 路由
app.include_router(api_router)
app.include_router(legacy_router)


def ai_options(provider: str | None, model: str | None, key: str | None) -> dict:
    """旧接口的请求头校验，保持 V1 语义：只允许 deepseek / openai。"""
    provider = provider or "deepseek"
    if provider not in ("deepseek", "openai"):
        raise HTTPException(status_code=400, detail="不支持的 AI 服务商")
    if model is not None and not re.fullmatch(r"[A-Za-z0-9._:/-]{1,128}", model):
        raise HTTPException(status_code=400, detail="模型名称无效")
    if key is not None and (
        not key.strip() or len(key) > 512 or not key.isascii()
        or any(ord(char) < 33 or ord(char) > 126 for char in key)
    ):
        raise HTTPException(status_code=400, detail="API Key 格式无效")
    return {"provider": provider, "model": model, "user_key": key}


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/version")
def version() -> dict[str, object]:
    settings = load_settings()
    return {"version": VERSION, "provider": settings.provider,
            "mock": settings.allow_mock, "auth_required": settings.auth_required}


@app.post("/ai/test", response_model=ConnectionResponse)
async def test_connection(
    x_ai_provider: str | None = Header(default=None),
    x_ai_model: str | None = Header(default=None),
    x_ai_key: str | None = Header(default=None),
) -> ConnectionResponse:
    try:
        return await generate(
            '请仅输出 JSON，例如 {"message":"连接成功"}。',
            {"task": "连接测试"},
            ConnectionResponse,
            **ai_options(x_ai_provider, x_ai_model, x_ai_key),
        )
    except AIServiceError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.post("/practice/questions", response_model=QuestionsResponse)
async def generate_questions(
    request: QuestionsRequest,
    x_ai_provider: str | None = Header(default=None),
    x_ai_model: str | None = Header(default=None),
    x_ai_key: str | None = Header(default=None),
) -> QuestionsResponse:
    try:
        payload = request.model_dump()
        payload.setdefault("jobTitle", request.jobTitle)
        result = await generate(QUESTIONS_PROMPT, payload, QuestionsResponse,
                                **ai_options(x_ai_provider, x_ai_model, x_ai_key))
        if len(result.questions) != request.questionCount:
            raise AIServiceError("AI 返回的题目数量不正确，请重试")
        return result
    except AIServiceError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.post("/practice/feedback", response_model=FeedbackResponse)
async def generate_feedback(
    request: FeedbackRequest,
    x_ai_provider: str | None = Header(default=None),
    x_ai_model: str | None = Header(default=None),
    x_ai_key: str | None = Header(default=None),
) -> FeedbackResponse:
    try:
        return await generate(FEEDBACK_PROMPT, request.model_dump(), FeedbackResponse,
                              **ai_options(x_ai_provider, x_ai_model, x_ai_key))
    except AIServiceError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


# ------------------------------------------------------------------ 网页版
if WEB_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=str(WEB_DIR)), name="static")


@app.get("/", include_in_schema=False)
def index():
    page = WEB_DIR / "index.html"
    if page.is_file():
        return FileResponse(page)
    return {"service": "OfferPilot API", "version": VERSION, "docs": "/docs"}
