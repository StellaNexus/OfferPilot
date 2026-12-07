from fastapi.testclient import TestClient
from app.main import app


def test_jobs_sessions_and_statistics(tmp_path, monkeypatch):
    monkeypatch.setenv("OFFERPILOT_DB", str(tmp_path / "test.sqlite3"))
    with TestClient(app) as client:
        job = {"title": "Android", "company": "公司", "description": "开发"}
        response = client.post("/jobs", json=job)
        assert response.status_code == 201
        job_id = response.json()["id"]
        assert client.get(f"/jobs/{job_id}").json()["title"] == "Android"
        assert client.put(f"/jobs/{job_id}", json={**job, "title": "Java"}).json()["title"] == "Java"
        assert len(client.get("/jobs").json()) == 1
        session = {"job_id": job_id, "accuracy": 8, "completeness": 6, "expression": 7, "tag": "表达"}
        created = client.post("/sessions", json=session)
        assert created.status_code == 201
        assert client.get("/statistics").json()["average"] == 7
        assert client.delete(f"/jobs/{job_id}").status_code == 204
        assert client.get("/sessions").json()[0]["job_id"] is None
        assert client.delete(f"/sessions/{created.json()['id']}").status_code == 204
        assert client.get("/statistics").json()["average"] is None
        assert client.get(f"/jobs/{job_id}").status_code == 404
        assert client.post("/sessions", json={**session, "accuracy": 11}).status_code == 422


def test_practice_messages_and_progress(tmp_path, monkeypatch):
    monkeypatch.setenv("OFFERPILOT_DB", str(tmp_path / "practice.sqlite3"))
    with TestClient(app) as client:
        created = client.post("/practice/sessions", json={"mode": "quick"})
        assert created.status_code == 201
        session_id = created.json()["id"]
        url = f"/practice/sessions/{session_id}"
        assert client.post(url + "/messages", json={"sender": "USER", "content": "回答"}).status_code == 201
        assert client.post(url + "/messages", json={"sender": "AI", "content": "反馈"}).status_code == 201
        assert [m["content"] for m in client.get(url + "/messages").json()] == ["回答", "反馈"]
        assert client.put(url + "/progress", json={"status": "IN_PROGRESS", "question_index": 2, "follow_up_count": 1}).json()["follow_up_count"] == 1
        assert len(client.get("/practice/sessions").json()) == 1
        assert client.delete(url).status_code == 204
        assert client.get(url + "/messages").status_code == 404