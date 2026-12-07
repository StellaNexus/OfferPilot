from typing import Annotated, Literal
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from app.storage import connection

router = APIRouter()
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10000)]
Score = Annotated[float, Field(ge=0, le=10, allow_inf_nan=False)]


class JobInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: Text
    company: Text
    description: Text


class SessionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    job_id: int | None = None
    accuracy: Score
    completeness: Score
    expression: Score
    tag: Text


class PracticeInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    job_id: int | None = None
    mode: Literal["quick", "standard", "full_interview"]


class ProgressInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["IN_PROGRESS", "FINISHED"]
    question_index: Annotated[int, Field(strict=True, ge=1)]
    follow_up_count: Annotated[int, Field(strict=True, ge=0)]


class MessageInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sender: Literal["USER", "AI"]
    content: Text


def require_practice(db, session_id):
    row = db.execute("SELECT * FROM practice_sessions WHERE id=?", (session_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "练习不存在")
    return row


@router.post("/practice/sessions", status_code=201)
def create_practice(data: PracticeInput):
    with connection() as db:
        if data.job_id is not None and not db.execute("SELECT 1 FROM jobs WHERE id=?", (data.job_id,)).fetchone():
            raise HTTPException(404, "岗位不存在")
        cursor = db.execute("INSERT INTO practice_sessions(job_id,mode) VALUES(?,?)", (data.job_id, data.mode))
        return dict(require_practice(db, cursor.lastrowid))


@router.get("/practice/sessions")
def list_practices():
    with connection() as db:
        return [dict(row) for row in db.execute("SELECT * FROM practice_sessions ORDER BY updated_at DESC, id DESC")]


@router.get("/practice/sessions/{session_id}")
def get_practice(session_id: int):
    with connection() as db:
        return dict(require_practice(db, session_id))


@router.put("/practice/sessions/{session_id}/progress")
def update_practice(session_id: int, data: ProgressInput):
    with connection() as db:
        require_practice(db, session_id)
        db.execute("UPDATE practice_sessions SET status=?, question_index=?, follow_up_count=?, updated_at=CURRENT_TIMESTAMP WHERE id=?", (data.status, data.question_index, data.follow_up_count, session_id))
        return dict(require_practice(db, session_id))


@router.delete("/practice/sessions/{session_id}", status_code=204)
def delete_practice(session_id: int):
    with connection() as db:
        require_practice(db, session_id)
        db.execute("DELETE FROM practice_sessions WHERE id=?", (session_id,))


@router.post("/practice/sessions/{session_id}/messages", status_code=201)
def create_message(session_id: int, data: MessageInput):
    with connection() as db:
        require_practice(db, session_id)
        cursor = db.execute("INSERT INTO messages(session_id,sender,content) VALUES(?,?,?)", (session_id, data.sender, data.content))
        db.execute("UPDATE practice_sessions SET updated_at=CURRENT_TIMESTAMP WHERE id=?", (session_id,))
        return dict(db.execute("SELECT * FROM messages WHERE id=?", (cursor.lastrowid,)).fetchone())


@router.get("/practice/sessions/{session_id}/messages")
def list_messages(session_id: int):
    with connection() as db:
        require_practice(db, session_id)
        return [dict(row) for row in db.execute("SELECT * FROM messages WHERE session_id=? ORDER BY id", (session_id,))]


@router.get("/jobs")
def list_jobs():
    with connection() as db:
        return [dict(row) for row in db.execute("SELECT * FROM jobs ORDER BY id DESC")]


@router.post("/jobs", status_code=201)
def create_job(job: JobInput):
    with connection() as db:
        cursor = db.execute("INSERT INTO jobs(title,company,description) VALUES(?,?,?)", (job.title, job.company, job.description))
        return dict(db.execute("SELECT * FROM jobs WHERE id=?", (cursor.lastrowid,)).fetchone())


@router.get("/jobs/{job_id}")
def get_job(job_id: int):
    with connection() as db:
        row = db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "岗位不存在")
        return dict(row)


@router.put("/jobs/{job_id}")
def update_job(job_id: int, job: JobInput):
    with connection() as db:
        result = db.execute("UPDATE jobs SET title=?,company=?,description=? WHERE id=?", (job.title, job.company, job.description, job_id))
        if not result.rowcount:
            raise HTTPException(404, "岗位不存在")
        return dict(db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone())


@router.delete("/jobs/{job_id}", status_code=204)
def delete_job(job_id: int):
    with connection() as db:
        if not db.execute("DELETE FROM jobs WHERE id=?", (job_id,)).rowcount:
            raise HTTPException(404, "岗位不存在")


@router.post("/sessions", status_code=201)
def create_session(session: SessionInput):
    with connection() as db:
        if session.job_id is not None and not db.execute("SELECT 1 FROM jobs WHERE id=?", (session.job_id,)).fetchone():
            raise HTTPException(404, "岗位不存在")
        cursor = db.execute("INSERT INTO sessions(job_id,accuracy,completeness,expression,tag) VALUES(?,?,?,?,?)", (session.job_id, session.accuracy, session.completeness, session.expression, session.tag))
        return dict(db.execute("SELECT * FROM sessions WHERE id=?", (cursor.lastrowid,)).fetchone())


@router.get("/sessions")
def list_sessions():
    with connection() as db:
        return [dict(row) for row in db.execute("SELECT * FROM sessions ORDER BY id DESC")]


@router.delete("/sessions/{session_id}", status_code=204)
def delete_session(session_id: int):
    with connection() as db:
        if not db.execute("DELETE FROM sessions WHERE id=?", (session_id,)).rowcount:
            raise HTTPException(404, "练习记录不存在")


@router.get("/statistics")
def statistics():
    with connection() as db:
        row = db.execute("SELECT COUNT(*) AS count, AVG(accuracy) AS accuracy, AVG(completeness) AS completeness, AVG(expression) AS expression FROM sessions").fetchone()
        tags = [dict(item) for item in db.execute("SELECT tag, COUNT(*) AS count FROM sessions GROUP BY tag ORDER BY count DESC, tag")]
        result = dict(row)
        result["average"] = None if not result["count"] else (result["accuracy"] + result["completeness"] + result["expression"]) / 3
        result["weak_points"] = tags
        return result