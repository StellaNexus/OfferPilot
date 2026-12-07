"""练习引擎：把「出题 -> 作答 -> 评分 -> 追问 -> 报告」串成一条状态机。

为什么把 prepare / persist 拆开：
路由只负责鉴权、参数校验和序列化，业务规则集中在这里才能被单测覆盖；
拆开之后，普通请求和流式请求可以复用同一套落库与状态迁移逻辑，不会出现两份规则。

状态迁移：
    IN_PROGRESS --(最后一题答完)--> FINISHED
    每题内部：answer --overall<阈值且还有追问额度--> follow_up
              answer/follow_up --否则--> 下一题 或 结束
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import AsyncIterator

from pydantic import BaseModel, Field

from app import db, retrieval
from app.ai import AIError, AIClient, AIContext, CLIENT
from app.config import MODE_QUESTION_COUNT, load as load_settings
from app.prompts import (
    QUESTIONS_SYSTEM,
    SCORE_SYSTEM,
    SUMMARY_SYSTEM,
    questions_user_payload,
    score_user_payload,
    summary_user_payload,
)

logger = logging.getLogger("offerpilot.engine")


class PracticeError(Exception):
    def __init__(self, message: str, *, status: int = 400):
        super().__init__(message)
        self.message = message
        self.status = status


# ------------------------------------------------------------------ 内部契约
class _Question(BaseModel):
    content: str = Field(min_length=1, max_length=500)
    category: str = Field(default="技术基础", max_length=20)
    difficulty: int = Field(default=3, ge=1, le=5)


class _QuestionList(BaseModel):
    questions: list[_Question]


class _Scores(BaseModel):
    accuracy: int = Field(ge=0, le=10)
    completeness: int = Field(ge=0, le=10)
    expression: int = Field(ge=0, le=10)


class ScoreResult(BaseModel):
    scores: _Scores
    core_issue: str = Field(min_length=1, max_length=300)
    improvement: str = Field(min_length=1, max_length=500)
    reference_answer: str = Field(min_length=1, max_length=800)
    tag: str = Field(default="表达结构", max_length=30)
    follow_up: str = Field(default="", max_length=300)


class ReportResult(BaseModel):
    strengths: list[str] = []
    improvements: list[str] = []
    next_steps: list[str] = []
    advice: str = ""


DIFFICULTY_HINT = {
    "quick": "整体偏基础，2-3 档为主，最多一道 4 档",
    "standard": "2-4 档，覆盖基础与项目追问",
    "full_interview": "2-5 档，覆盖基础、项目、系统设计与岗位匹配",
}


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M:%S")


# ------------------------------------------------------------------ 出题
async def start_session(*, mode: str, job: dict, ctx: AIContext, client: AIClient | None = None,
                        session_id: int | None = None) -> int:
    count = MODE_QUESTION_COUNT.get(mode, 3)
    client = client or CLIENT

    # 检索这一层不调模型：先把岗位描述和历史题库做匹配，给模型一个"考察角度"的参考
    context = retrieval.retrieve(job["description"], 6)
    payload = questions_user_payload(
        job["title"], job["company"], job["description"], count, DIFFICULTY_HINT.get(mode, ""), context
    )
    result = await client.complete_json(
        purpose="questions", system=QUESTIONS_SYSTEM, data=payload, schema=_QuestionList,
        ctx=ctx, session_id=session_id,
    )
    questions = result.questions[:count]
    if not questions:
        raise AIError("AI 没有返回任何题目，请重试", status=502, code="empty_questions")

    with db.connection() as conn:
        cursor = conn.execute(
            "INSERT INTO practice_sessions(job_id,mode,status,question_index,follow_up_count,"
            "created_at,updated_at,total_questions,job_title,job_company)"
            " VALUES(NULL,?, 'IN_PROGRESS', 1, 0, ?, ?, ?, ?, ?)",
            (mode, _now(), _now(), len(questions), job["title"], job["company"]),
        )
        new_id = int(cursor.lastrowid)
        for index, item in enumerate(questions, start=1):
            conn.execute(
                "INSERT INTO session_questions(session_id,idx,qid,content,category,difficulty,source)"
                " VALUES(?,?,?,?,?,?,?)",
                (new_id, index, f"q{index}", item.content, item.category, item.difficulty, "generated"),
            )
    return new_id


# ------------------------------------------------------------------ 作答：分三步走
def prepare(session_id: int, question_idx: int | None = None) -> dict:
    """校验会话状态并取出当前题目。任何写库前的检查都在这里。"""
    with db.connection() as conn:
        session = conn.execute("SELECT * FROM practice_sessions WHERE id=?", (session_id,)).fetchone()
        if session is None:
            raise PracticeError("练习不存在", status=404)
        if session["status"] == "FINISHED":
            raise PracticeError("这次练习已经结束了", status=409)
        idx = question_idx or int(session["question_index"])
        question = conn.execute(
            "SELECT * FROM session_questions WHERE session_id=? AND idx=?", (session_id, idx)
        ).fetchone()
        if question is None:
            raise PracticeError("题目不存在", status=404)
        if int(session["question_index"]) != idx:
            raise PracticeError("题号已变化，请刷新后重试", status=409)
        return {
            "session_id": session_id,
            "question_row_id": int(question["id"]),
            "question": question["content"],
            "job_title": session["job_title"] or "目标岗位",
            "idx": idx,
            "total": int(session["total_questions"]),
            "follow_ups": int(session["follow_up_count"]),
            "kind": "follow_up" if int(session["follow_up_count"]) > 0 else "answer",
        }


def score_payload(meta: dict, content: str) -> dict:
    return score_user_payload(meta["question"], content, meta["job_title"], "", meta["kind"])


def persist(meta: dict, content: str, result: ScoreResult) -> dict:
    """把评分落库并推进状态机。纯函数式输入，方便单测直接喂 fixture。"""
    settings = load_settings()
    scores = result.scores
    overall = round((scores.accuracy + scores.completeness + scores.expression) / 3, 1)
    follow_text = result.follow_up.strip()
    can_follow = (
        bool(follow_text)
        and meta["follow_ups"] < settings.max_follow_ups
        and overall < settings.follow_up_threshold
    )
    if can_follow:
        next_action = "follow_up"
    elif meta["total"] and meta["idx"] < meta["total"]:
        next_action = "next_question"
    else:
        next_action = "finish"

    with db.connection() as conn:
        cursor = conn.execute(
            "INSERT INTO turns(session_id,question_row_id,kind,content,accuracy,completeness,"
            "expression,core_issue,improvement,reference_answer,tag)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (meta["session_id"], meta["question_row_id"], meta["kind"], content,
             scores.accuracy, scores.completeness, scores.expression,
             result.core_issue, result.improvement, result.reference_answer, result.tag),
        )
        turn_id = int(cursor.lastrowid)
        if next_action == "follow_up":
            conn.execute(
                "UPDATE practice_sessions SET follow_up_count=follow_up_count+1, updated_at=? WHERE id=?",
                (_now(), meta["session_id"]),
            )
            conn.execute(
                "INSERT INTO messages(session_id,sender,content) VALUES(?,?,?)",
                (meta["session_id"], "AI", follow_text),
            )
        elif next_action == "next_question":
            conn.execute(
                "UPDATE practice_sessions SET question_index=?, follow_up_count=0, updated_at=? WHERE id=?",
                (meta["idx"] + 1, _now(), meta["session_id"]),
            )
        else:
            conn.execute("UPDATE practice_sessions SET updated_at=? WHERE id=?",
                         (_now(), meta["session_id"]))
        answered = conn.execute(
            "SELECT COUNT(*) AS n FROM turns WHERE session_id=? AND kind='answer'",
            (meta["session_id"],),
        ).fetchone()["n"]

    return {
        "turn_id": turn_id,
        "scores": {"accuracy": scores.accuracy, "completeness": scores.completeness,
                   "expression": scores.expression, "overall": overall},
        "core_issue": result.core_issue,
        "improvement": result.improvement,
        "reference_answer": result.reference_answer,
        "tag": result.tag,
        "follow_up": follow_text if can_follow else None,
        "next_action": next_action,
        "question_idx": meta["idx"],
        "answered": int(answered),
        "total": meta["total"],
    }


async def submit_answer(*, session_id: int, content: str, question_idx: int | None = None,
                        ctx: AIContext, client: AIClient | None = None) -> dict:
    client = client or CLIENT
    meta = prepare(session_id, question_idx)
    result = await client.complete_json(
        purpose="score", system=SCORE_SYSTEM, data=score_payload(meta, content),
        schema=ScoreResult, ctx=ctx, session_id=session_id,
    )
    return persist(meta, content, result)


async def stream_answer(*, session_id: int, content: str, question_idx: int | None = None,
                        ctx: AIContext, client: AIClient | None = None) -> AsyncIterator[dict]:
    """流式版：一边收 token 一边吐 partial，最后一步才落库。

    落库仍然复用 persist，保证流式和非流式的判定规则完全一致。
    """
    from app.ai import loads_json
    from app.jsonstream import extract_strings

    client = client or CLIENT
    meta = prepare(session_id, question_idx)
    buffer = ""
    emitted = ""

    yield {"type": "stage", "stage": "scoring", "message": "面试官正在阅读你的回答"}

    async for delta in client.stream_json(
        purpose="score", system=SCORE_SYSTEM, data=score_payload(meta, content),
        ctx=ctx, session_id=session_id,
    ):
        buffer += delta
        fields = extract_strings(buffer, {"reference_answer"})
        partial = fields.get("reference_answer")
        if partial and partial[0] != emitted:
            emitted = partial[0]
            yield {"type": "partial", "field": "reference_answer",
                   "value": emitted, "done": partial[1]}

    result = ScoreResult.model_validate(loads_json(buffer))
    yield {"type": "result", "data": persist(meta, content, result)}


# ------------------------------------------------------------------ 报告
async def finish_session(*, session_id: int, ctx: AIContext | None = None,
                         client: AIClient | None = None) -> dict:
    client = client or CLIENT
    with db.connection() as conn:
        session = conn.execute("SELECT * FROM practice_sessions WHERE id=?", (session_id,)).fetchone()
        if session is None:
            raise PracticeError("练习不存在", status=404)
        turns = [dict(row) for row in conn.execute(
            "SELECT t.*, q.content AS question FROM turns t"
            " JOIN session_questions q ON q.id=t.question_row_id"
            " WHERE t.session_id=? ORDER BY t.id", (session_id,)
        )]

    if not turns:
        raise PracticeError("还没有作答记录", status=409)

    overall = round(sum((t["accuracy"] + t["completeness"] + t["expression"]) / 3 for t in turns) / len(turns), 1)
    dimensions = {
        "accuracy": round(sum(t["accuracy"] for t in turns) / len(turns), 1),
        "completeness": round(sum(t["completeness"] for t in turns) / len(turns), 1),
        "expression": round(sum(t["expression"] for t in turns) / len(turns), 1),
    }
    tags: dict[str, int] = {}
    for turn in turns:
        key = turn["tag"] or "未分类"
        tags[key] = tags.get(key, 0) + 1
    weak_tags = [tag for tag, _ in sorted(tags.items(), key=lambda kv: -kv[1])][:3]

    records = [
        {"question": t["question"][:120], "answer": t["content"][:200],
         "overall": round((t["accuracy"] + t["completeness"] + t["expression"]) / 3, 1),
         "tag": t["tag"] or ""}
        for t in turns
    ]

    report = ReportResult()
    if ctx is not None:
        try:
            report = await client.complete_json(
                purpose="summary", system=SUMMARY_SYSTEM,
                data=summary_user_payload(session["job_title"] or "目标岗位", session["mode"], records),
                schema=ReportResult, ctx=ctx, session_id=session_id,
            )
        except AIError as exc:
            # 复盘写失败不该让整场练习白做，降级成规则生成的结论
            logger.warning("summary fallback: %s", exc.code)
            report = _fallback_report(dimensions, weak_tags)

    payload = {
        "session_id": session_id,
        "generated_at": _now(),
        "overall": overall,
        "dimensions": dimensions,
        "strengths": report.strengths or ["完成了整场练习，节奏是完整的"],
        "improvements": report.improvements or ["继续补充项目细节"],
        "next_steps": report.next_steps or ["挑一个最弱的回答重写一遍"],
        "advice": report.advice or "先把结论说清楚，再展开细节。",
        "weak_tags": weak_tags,
        "turns": len(turns),
    }
    with db.connection() as conn:
        conn.execute(
            "UPDATE practice_sessions SET status='FINISHED', summary_json=?, finished_at=?, updated_at=?"
            " WHERE id=?",
            (json.dumps(payload, ensure_ascii=False), _now(), _now(), session_id),
        )
    return payload


def _fallback_report(dimensions: dict, weak_tags: list[str]) -> ReportResult:
    worst = min(dimensions.items(), key=lambda kv: kv[1])
    labels = {"accuracy": "准确性", "completeness": "完整性", "expression": "表达"}
    return ReportResult(
        strengths=["完成了整场练习"],
        improvements=[f"{labels.get(worst[0], worst[0])}是当前最短板（{worst[1]} 分）"],
        next_steps=[f"围绕「{weak_tags[0] if weak_tags else '项目细节'}」准备两个能讲三层的例子"],
        advice="先给结论，再补细节和结果。",
    )
