from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints


NonEmptyText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10000)]
Score = Annotated[int, Field(ge=0, le=10)]


class QuestionsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    jobId: NonEmptyText
    jobDescription: NonEmptyText
    questionCount: Annotated[int, Field(strict=True, ge=1, le=20)]
    jobTitle: NonEmptyText | None = None
    companyName: NonEmptyText | None = None


class Question(BaseModel):
    questionId: NonEmptyText
    content: NonEmptyText
    category: NonEmptyText
    difficulty: Annotated[int, Field(strict=True, ge=1, le=5)]


class QuestionsResponse(BaseModel):
    source: Literal["deepseek", "openai"] = "deepseek"
    questions: list[Question]


class FeedbackRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: NonEmptyText
    answer: NonEmptyText


class Scores(BaseModel):
    accuracy: Score
    completeness: Score
    expression: Score


class ConnectionResponse(BaseModel):
    source: Literal["deepseek", "openai"] = "deepseek"
    message: NonEmptyText


class FeedbackResponse(BaseModel):
    source: Literal["deepseek", "openai"] = "deepseek"
    scores: Scores
    core_issue: NonEmptyText
    improvement: NonEmptyText
    reference_answer: NonEmptyText
    tag: NonEmptyText