from unittest.mock import AsyncMock
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health():
    assert client.get("/health").json() == {"status": "ok"}


def test_questions_return_requested_count(monkeypatch):
    from app.models import QuestionsResponse, Question
    monkeypatch.setattr("app.main.generate", AsyncMock(return_value=QuestionsResponse(questions=[Question(questionId=f"q{i}", content="问题", category="技术", difficulty=1) for i in range(3)])))
    response = client.post("/practice/questions", json={
        "jobId": "1", "jobDescription": "Android 开发", "questionCount": 3
    })
    assert response.status_code == 200
    assert response.json()["source"] == "deepseek"
    assert len(response.json()["questions"]) == 3
    assert response.json()["questions"][0]["questionId"] == "q0"


def test_question_request_validation():
    for count in (0, 21, "3", True):
        response = client.post("/practice/questions", json={
            "jobId": "1", "jobDescription": "Android", "questionCount": count
        })
        assert response.status_code == 422
    assert client.post("/practice/questions", json={}).status_code == 422
    assert client.post("/practice/questions", json={
        "jobId": "1", "jobDescription": "   ", "questionCount": 1
    }).status_code == 422


def test_feedback_and_validation(monkeypatch):
    from app.models import FeedbackResponse, Scores
    monkeypatch.setattr("app.main.generate", AsyncMock(return_value=FeedbackResponse(scores=Scores(accuracy=8, completeness=6, expression=7), core_issue="问题", improvement="建议", reference_answer="参考", tag="技术")))
    response = client.post("/practice/feedback", json={"question": "介绍项目", "answer": "我负责开发"})
    assert response.status_code == 200
    data = response.json()
    assert data["source"] == "deepseek"
    assert set(data["scores"]) == {"accuracy", "completeness", "expression"}
    assert all(0 <= value <= 10 for value in data["scores"].values())
    assert all(data[key] for key in ("core_issue", "improvement", "reference_answer", "tag"))
    assert client.post("/practice/feedback", json={"question": "问题", "answer": " "}).status_code == 422


def test_missing_key(monkeypatch):
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    response = client.post("/practice/feedback", json={"question": "问题", "answer": "回答"})
    assert response.status_code == 503
    assert response.json()["detail"] == "AI 服务尚未配置"


def test_custom_provider_and_key(monkeypatch):
    from app.models import FeedbackResponse, Scores
    mocked = AsyncMock(return_value=FeedbackResponse(source="openai", scores=Scores(accuracy=8, completeness=6, expression=7), core_issue="问题", improvement="建议", reference_answer="参考", tag="技术"))
    monkeypatch.setattr("app.main.generate", mocked)
    response = client.post("/practice/feedback", headers={"X-AI-Provider": "openai", "X-AI-Model": "test-model", "X-AI-Key": "test-secret"}, json={"question": "问题", "answer": "回答"})
    assert response.status_code == 200
    assert response.json()["source"] == "openai"
    assert mocked.await_args.kwargs == {"provider": "openai", "model": "test-model", "user_key": "test-secret"}
    assert "test-secret" not in response.text


def test_invalid_custom_settings():
    data = {"question": "问题", "answer": "回答"}
    assert client.post("/practice/feedback", headers={"X-AI-Provider": "unknown"}, json=data).status_code == 400
    assert client.post("/practice/feedback", headers={"X-AI-Model": "invalid model"}, json=data).status_code == 400
    assert client.post("/practice/feedback", headers={"X-AI-Key": " "}, json=data).status_code == 400


def test_connection_endpoint(monkeypatch):
    from app.models import ConnectionResponse
    mocked = AsyncMock(return_value=ConnectionResponse(message="连接成功"))
    monkeypatch.setattr("app.main.generate", mocked)
    response = client.post("/ai/test", headers={"X-AI-Key": "test-secret"})
    assert response.status_code == 200
    assert response.json()["message"] == "连接成功"
    assert "test-secret" not in response.text