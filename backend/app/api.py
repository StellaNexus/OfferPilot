"""v1 接口。

约定：
- 前缀 /api/v1，旧接口保留在 / 下不破坏老客户端；
- 写操作过限流，全部接口过口令（若配置了 OFFERPILOT_TOKEN）；
- 所有 AI 调用都通过 engine，路由不直接碰模型。
"""
from __future__ import annotations

import json
import re
from typing import Annotated, Iterator

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from app import db, engine, retrieval
from app.ai import AIError, AIContext, context_for
from app.config import MODE_QUESTION_COUNT, load as load_settings
from app.schemas import (
    AnswerOut,
    AnswerRequest,
    HealthOut,
    JobCreate,
    JobOut,
    QuestionOut,
    ReportOut,
    SessionOut,
    StartRequest,
    StatsOut,
)
from app.security import check_rate, require_token

router = APIRouter(prefix="/api/v1", dependencies=[Depends(require_token)])

VERSION = "1.0.0"
_MODEL_RE = re.compile(r"[A-Za-z0-9._:/-]{1,128}")


def _validate_key(key: str) -> str:
    if not key or len(key) > 512 or not key.isascii():
        raise HTTPException(400, "API Key 格式无效")
    if any(ord(char) < 33 or ord(char) > 126 for char in key):
        raise HTTPException(400, "API Key 格式无效")
    return key


async def ai_ctx(
    x_ai_provider: Annotated[str | None, Header()] = None,
    x_ai_model: Annotated[str | None, Header()] = None,
    x_ai_key: Annotated[str | None, Header()] = None,
) -> AIContext:
    """用户可以用自己的 Key 覆盖服务端配置：先校验格式，再合并上下文。"""
    if x_ai_model is not None and not _MODEL_RE.fullmatch(x_ai_model):
        raise HTTPException(400, "模型名称无效")
    key = _validate_key(x_ai_key) if x_ai_key is not None else None
    try:
        return context_for(load_settings(), provider=x_ai_provider, model=x_ai_model, key=key)
    except AIError as exc:
        raise HTTPException(exc.status, exc.message) from exc


# ------------------------------------------------------------------ 元信息
@router.get("/meta")
def meta() -> dict:
    settings = load_settings()
    return {
        "version": VERSION,
        "modes": MODE_QUESTION_COUNT,
        "providers": ["mock", "deepseek", "openai", "custom"],
        "ai_ready": bool(settings.api_key) or settings.provider == "mock",
        "mock": settings.provider == "mock" or not settings.api_key,
        "max_answer_chars": settings.max_answer_chars,
        "follow_up_threshold": settings.follow_up_threshold,
        "auth_required": settings.auth_required,
        "bank": retrieval.stats(),
    }


@router.get("/healthz")
def healthz() -> HealthOut:
    settings = load_settings()
    return HealthOut(
        status="ok", version=VERSION, provider=settings.provider,
        ai_ready=bool(settings.api_key) or settings.provider == "mock",
        mock_enabled=settings.provider == "mock" or not settings.api_key,
        db=settings.db_path,
    )


# ------------------------------------------------------------------ 岗位
def _job_out(row) -> JobOut:
    return JobOut(id=row["id"], title=row["title"], company=row["company"],
                  description=row["description"], created_at=row["created_at"] or "",
                  updated_at=row["updated_at"] or "")


@router.get("/jobs", response_model=list[JobOut])
def list_jobs() -> list[JobOut]:
    with db.connection() as conn:
        return [_job_out(row) for row in conn.execute("SELECT * FROM jobs ORDER BY id DESC")]


@router.post("/jobs", response_model=JobOut, status_code=201, dependencies=[Depends(check_rate)])
def create_job(body: JobCreate) -> JobOut:
    with db.connection() as conn:
        cursor = conn.execute(
            "INSERT INTO jobs(title,company,description,created_at,updated_at) VALUES(?,?,?,datetime('now','localtime'),datetime('now','localtime'))",
            (body.title, body.company, body.description),
        )
        return _job_out(conn.execute("SELECT * FROM jobs WHERE id=?", (cursor.lastrowid,)).fetchone())


@router.get("/jobs/{job_id}", response_model=JobOut)
def get_job(job_id: int) -> JobOut:
    with db.connection() as conn:
        row = conn.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "岗位不存在")
    return _job_out(row)


@router.put("/jobs/{job_id}", response_model=JobOut, dependencies=[Depends(check_rate)])
def update_job(job_id: int, body: JobCreate) -> JobOut:
    with db.connection() as conn:
        result = conn.execute(
            "UPDATE jobs SET title=?,company=?,description=?,updated_at=datetime('now','localtime') WHERE id=?",
            (body.title, body.company, body.description, job_id),
        )
        if not result.rowcount:
            raise HTTPException(404, "岗位不存在")
        return _job_out(conn.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone())


@router.delete("/jobs/{job_id}", status_code=204, response_class=Response,
             dependencies=[Depends(check_rate)])
def delete_job(job_id: int) -> Response:
    with db.connection() as conn:
        if not conn.execute("DELETE FROM jobs WHERE id=?", (job_id,)).rowcount:
            raise HTTPException(404, "岗位不存在")
    return Response(status_code=204)


def _resolve_job(body: StartRequest) -> dict:
    """岗位可以来自岗位库，也可以直接粘贴一份新的 JD。"""
    if body.job_id is not None:
        with db.connection() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE id=?", (body.job_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "岗位不存在")
        return {"title": row["title"], "company": row["company"], "description": row["description"]}
    if body.job is None:
        raise HTTPException(400, "请选择岗位或粘贴岗位描述")
    with db.connection() as conn:
        existing = conn.execute(
            "SELECT * FROM jobs WHERE title=? AND company=? ORDER BY id DESC LIMIT 1",
            (body.job.title, body.job.company),
        ).fetchone()
        if existing is not None and existing["description"] == body.job.description:
            return {"title": existing["title"], "company": existing["company"],
                    "description": existing["description"]}
        conn.execute(
            "INSERT INTO jobs(title,company,description,created_at,updated_at) VALUES(?,?,?,datetime('now','localtime'),datetime('now','localtime'))",
            (body.job.title, body.job.company, body.job.description),
        )
    return {"title": body.job.title, "company": body.job.company, "description": body.job.description}


# ------------------------------------------------------------------ 练习会话
def _session_out(conn, row, *, with_turns: bool = False) -> SessionOut:
    questions = [
        QuestionOut(idx=item["idx"], content=item["content"], category=item["category"],
                    difficulty=item["difficulty"], source=item["source"])
        for item in conn.execute(
            "SELECT * FROM session_questions WHERE session_id=? ORDER BY idx", (row["id"],)
        )
    ]
    stats = conn.execute(
        "SELECT COUNT(*) FILTER (WHERE kind='answer') AS answered,"
        " AVG((accuracy+completeness+expression)/3.0) AS avg_score"
        " FROM turns WHERE session_id=?", (row["id"],)
    ).fetchone()
    report = json.loads(row["summary_json"]) if row["summary_json"] else None
    out = SessionOut(
        id=row["id"], job_id=row["job_id"], job_title=row["job_title"] or "",
        job_company=row["job_company"] or "", mode=row["mode"], status=row["status"],
        total=int(row["total_questions"] or len(questions)),
        current_index=int(row["question_index"]), answered=int(stats["answered"] or 0),
        avg_score=round(stats["avg_score"], 1) if stats["avg_score"] is not None else None,
        created_at=row["created_at"] or "", updated_at=row["updated_at"] or "",
        questions=questions, report=report,
    )
    if with_turns:
        out.questions = out.questions
    return out


@router.post("/practice/sessions", response_model=SessionOut, status_code=201,
             dependencies=[Depends(check_rate)])
async def start_session(body: StartRequest, ctx: AIContext = Depends(ai_ctx)) -> SessionOut:
    job = _resolve_job(body)
    session_id = await engine.start_session(mode=body.mode, job=job, ctx=ctx)
    with db.connection() as conn:
        return _session_out(conn, conn.execute(
            "SELECT * FROM practice_sessions WHERE id=?", (session_id,)).fetchone())


@router.get("/practice/sessions", response_model=list[SessionOut])
def list_sessions(limit: Annotated[int, Query(ge=1, le=100)] = 30) -> list[SessionOut]:
    with db.connection() as conn:
        rows = conn.execute(
            "SELECT * FROM practice_sessions ORDER BY updated_at DESC, id DESC LIMIT ?", (limit,)
        ).fetchall()
        return [_session_out(conn, row) for row in rows]


@router.get("/practice/sessions/{session_id}", response_model=SessionOut)
def get_session(session_id: int) -> SessionOut:
    with db.connection() as conn:
        row = conn.execute("SELECT * FROM practice_sessions WHERE id=?", (session_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "练习不存在")
        return _session_out(conn, row)


@router.get("/practice/sessions/{session_id}/turns")
def list_turns(session_id: int) -> list[dict]:
    """历史回放用：每题的作答、评分和反馈都在这里。"""
    with db.connection() as conn:
        if conn.execute("SELECT 1 FROM practice_sessions WHERE id=?", (session_id,)).fetchone() is None:
            raise HTTPException(404, "练习不存在")
        return [dict(row) for row in conn.execute(
            "SELECT t.id, t.kind, t.content, t.accuracy, t.completeness, t.expression,"
            " t.core_issue, t.improvement, t.reference_answer, t.tag, t.created_at,"
            " q.idx AS question_idx, q.content AS question"
            " FROM turns t JOIN session_questions q ON q.id=t.question_row_id"
            " WHERE t.session_id=? ORDER BY t.id", (session_id,)
        )]


@router.delete("/practice/sessions/{session_id}", status_code=204, response_class=Response,
             dependencies=[Depends(check_rate)])
def delete_session(session_id: int) -> Response:
    with db.connection() as conn:
        if not conn.execute("DELETE FROM practice_sessions WHERE id=?", (session_id,)).rowcount:
            raise HTTPException(404, "练习不存在")
    return Response(status_code=204)


@router.post("/practice/sessions/{session_id}/answer", response_model=AnswerOut,
             dependencies=[Depends(check_rate)])
async def submit_answer(session_id: int, body: AnswerRequest,
                        ctx: AIContext = Depends(ai_ctx)) -> AnswerOut:
    try:
        payload = await engine.submit_answer(
            session_id=session_id, content=body.content, question_idx=body.question_idx, ctx=ctx
        )
    except engine.PracticeError as exc:
        raise HTTPException(exc.status, exc.message) from exc
    return AnswerOut(**payload)


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.post("/practice/sessions/{session_id}/answer/stream",
             dependencies=[Depends(check_rate)])
async def submit_answer_stream(session_id: int, body: AnswerRequest,
                               ctx: AIContext = Depends(ai_ctx)) -> StreamingResponse:
    """SSE 流式评分：先推 stage，再推参考回答的增量文本，最后推结构化结果。"""

    async def event_stream():
        try:
            async for item in engine.stream_answer(
                session_id=session_id, content=body.content, question_idx=body.question_idx, ctx=ctx
            ):
                kind = item.get("type")
                if kind == "result":
                    yield _sse("result", item["data"])
                else:
                    yield _sse(str(kind), item)
            yield _sse("done", {"ok": True})
        except (AIError, engine.PracticeError) as exc:
            yield _sse("error", {"message": getattr(exc, "message", str(exc))})

    return StreamingResponse(event_stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.post("/practice/sessions/{session_id}/finish", response_model=ReportOut,
             dependencies=[Depends(check_rate)])
async def finish_session(session_id: int, ctx: AIContext = Depends(ai_ctx)) -> ReportOut:
    try:
        payload = await engine.finish_session(session_id=session_id, ctx=ctx)
    except engine.PracticeError as exc:
        raise HTTPException(exc.status, exc.message) from exc
    return ReportOut(**payload)


# ------------------------------------------------------------------ 统计
@router.get("/stats", response_model=StatsOut)
def stats() -> StatsOut:
    with db.connection() as conn:
        totals = conn.execute(
            "SELECT COUNT(*) AS total,"
            " COUNT(*) FILTER (WHERE status='FINISHED') AS finished"
            " FROM practice_sessions"
        ).fetchone()
        dims = conn.execute(
            "SELECT AVG(accuracy) AS accuracy, AVG(completeness) AS completeness,"
            " AVG(expression) AS expression, AVG((accuracy+completeness+expression)/3.0) AS overall"
            " FROM turns"
        ).fetchone()
        weak = [
            {"tag": row["tag"], "count": row["count"], "avg": round(row["avg"], 1)}
            for row in conn.execute(
                "SELECT tag, COUNT(*) AS count, AVG((accuracy+completeness+expression)/3.0) AS avg"
                " FROM turns WHERE tag IS NOT NULL GROUP BY tag ORDER BY count DESC, avg ASC LIMIT 5"
            )
        ]
        recent = [
            {"id": row["id"], "job_title": row["job_title"], "mode": row["mode"],
             "status": row["status"], "updated_at": row["updated_at"],
             "avg_score": round(row["avg_score"], 1) if row["avg_score"] is not None else None}
            for row in conn.execute(
                "SELECT s.id, s.job_title, s.mode, s.status, s.updated_at,"
                " (SELECT AVG((accuracy+completeness+expression)/3.0) FROM turns"
                "  WHERE session_id=s.id) AS avg_score"
                " FROM practice_sessions s ORDER BY s.updated_at DESC, s.id DESC LIMIT 8"
            )
        ]
        calls = conn.execute(
            "SELECT COUNT(*) AS total,"
            " COALESCE(SUM(CASE WHEN ok=0 THEN 1 ELSE 0 END),0) AS failed,"
            " COALESCE(AVG(latency_ms),0) AS latency FROM ai_calls"
        ).fetchone()

    total_calls = int(calls["total"] or 0)
    return StatsOut(
        sessions=int(totals["total"] or 0),
        finished=int(totals["finished"] or 0),
        avg_score=round(dims["overall"], 1) if dims["overall"] is not None else None,
        dimensions={
            "accuracy": round(dims["accuracy"] or 0, 1),
            "completeness": round(dims["completeness"] or 0, 1),
            "expression": round(dims["expression"] or 0, 1),
        },
        weak_tags=weak,
        recent=recent,
        ai_calls=total_calls,
        ai_error_rate=round(int(calls["failed"] or 0) / total_calls, 3) if total_calls else 0.0,
        avg_latency_ms=int(calls["latency"] or 0),
    )
