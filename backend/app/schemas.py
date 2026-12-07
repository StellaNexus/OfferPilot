"""接口契约（Pydantic）。

原则：入参一律 extra=forbid + 长度上限，避免脏数据进库；
出参一律显式声明，前端拿到的字段是稳定的。
"""
from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Body = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=8000)]
Answer = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=400)]

PracticeMode = Literal["quick", "standard", "full_interview"]


class JobCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Title
    company: Title
    description: Body


class JobOut(BaseModel):
    id: int
    title: str
    company: str
    description: str
    created_at: str = ""
    updated_at: str = ""


class QuestionOut(BaseModel):
    idx: int
    content: str
    category: str
    difficulty: int
    source: str = "generated"


class StartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: PracticeMode = "quick"
    job_id: int | None = None
    # 允许直接粘贴 JD 开场，不必先存岗位
    job: JobCreate | None = None


class SessionOut(BaseModel):
    id: int
    job_id: int | None = None
    job_title: str = ""
    job_company: str = ""
    mode: str
    status: str
    total: int
    current_index: int
    answered: int
    avg_score: float | None = None
    created_at: str = ""
    updated_at: str = ""
    questions: list[QuestionOut] = []
    report: dict | None = None


class AnswerRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: Answer
    question_idx: int | None = Field(default=None, ge=1, le=50)


class Scores(BaseModel):
    accuracy: int = Field(ge=0, le=10)
    completeness: int = Field(ge=0, le=10)
    expression: int = Field(ge=0, le=10)
    overall: float = Field(ge=0, le=10)


class AnswerOut(BaseModel):
    turn_id: int
    scores: Scores
    core_issue: str
    improvement: str
    reference_answer: str
    tag: str
    follow_up: str | None = None
    next_action: Literal["follow_up", "next_question", "finish"]
    question_idx: int
    answered: int
    total: int


class ReportOut(BaseModel):
    session_id: int
    generated_at: str
    overall: float
    dimensions: dict[str, float]
    strengths: list[str]
    improvements: list[str]
    next_steps: list[str]
    advice: str
    weak_tags: list[str]
    turns: int


class StatsOut(BaseModel):
    sessions: int
    finished: int
    avg_score: float | None = None
    dimensions: dict[str, float]
    weak_tags: list[dict]
    recent: list[dict]
    ai_calls: int
    ai_error_rate: float
    avg_latency_ms: int


class HealthOut(BaseModel):
    status: str
    version: str
    provider: str
    ai_ready: bool
    mock_enabled: bool
    db: str
