"""数据访问层：单文件 SQLite，够用且零运维。

所有建表和加字段都写成幂等迁移，老库（V1 只有 jobs / sessions）可以直接升级，
不需要手工清库。
"""
from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

_SCHEMA = [
    """CREATE TABLE IF NOT EXISTS jobs (
        id INTEGER PRIMARY KEY,
        title TEXT NOT NULL,
        company TEXT NOT NULL,
        description TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS practice_sessions (
        id INTEGER PRIMARY KEY,
        job_id INTEGER REFERENCES jobs(id) ON DELETE SET NULL,
        mode TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'IN_PROGRESS',
        question_index INTEGER NOT NULL DEFAULT 1,
        follow_up_count INTEGER NOT NULL DEFAULT 0
    )""",
    """CREATE TABLE IF NOT EXISTS messages (
        id INTEGER PRIMARY KEY,
        session_id INTEGER NOT NULL REFERENCES practice_sessions(id) ON DELETE CASCADE,
        sender TEXT NOT NULL,
        content TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )""",
    """CREATE TABLE IF NOT EXISTS sessions (
        id INTEGER PRIMARY KEY,
        job_id INTEGER REFERENCES jobs(id) ON DELETE SET NULL,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        accuracy REAL NOT NULL,
        completeness REAL NOT NULL,
        expression REAL NOT NULL,
        tag TEXT NOT NULL
    )""",
    # 每个练习会话生成出来的题目，服务端持有，客户端只做展示
    """CREATE TABLE IF NOT EXISTS session_questions (
        id INTEGER PRIMARY KEY,
        session_id INTEGER NOT NULL REFERENCES practice_sessions(id) ON DELETE CASCADE,
        idx INTEGER NOT NULL,
        qid TEXT NOT NULL,
        content TEXT NOT NULL,
        category TEXT NOT NULL,
        difficulty INTEGER NOT NULL DEFAULT 3,
        source TEXT NOT NULL DEFAULT 'generated',
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )""",
    # 一次作答及其评分；kind=answer 是首答，kind=follow_up 是追问后的补充回答
    """CREATE TABLE IF NOT EXISTS turns (
        id INTEGER PRIMARY KEY,
        session_id INTEGER NOT NULL REFERENCES practice_sessions(id) ON DELETE CASCADE,
        question_row_id INTEGER NOT NULL REFERENCES session_questions(id) ON DELETE CASCADE,
        kind TEXT NOT NULL DEFAULT 'answer',
        content TEXT NOT NULL,
        accuracy REAL,
        completeness REAL,
        expression REAL,
        core_issue TEXT,
        improvement TEXT,
        reference_answer TEXT,
        tag TEXT,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )""",
    # 每次上游调用留一条记录，用于统计延迟、失败率和成本
    """CREATE TABLE IF NOT EXISTS ai_calls (
        id INTEGER PRIMARY KEY,
        hit_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        purpose TEXT NOT NULL,
        provider TEXT NOT NULL,
        model TEXT NOT NULL,
        latency_ms INTEGER NOT NULL DEFAULT 0,
        ok INTEGER NOT NULL DEFAULT 1,
        error_type TEXT,
        attempts INTEGER NOT NULL DEFAULT 1
    )""",
]

# 老表补列：(表, 列, 列定义)
_COLUMNS = [
    ("jobs", "created_at", "TEXT NOT NULL DEFAULT ''"),
    ("jobs", "updated_at", "TEXT NOT NULL DEFAULT ''"),
    ("practice_sessions", "created_at", "TEXT NOT NULL DEFAULT ''"),
    ("practice_sessions", "updated_at", "TEXT NOT NULL DEFAULT ''"),
    ("practice_sessions", "total_questions", "INTEGER NOT NULL DEFAULT 0"),
    ("practice_sessions", "job_title", "TEXT NOT NULL DEFAULT ''"),
    ("practice_sessions", "job_company", "TEXT NOT NULL DEFAULT ''"),
    ("practice_sessions", "summary_json", "TEXT"),
    ("practice_sessions", "finished_at", "TEXT"),
]

_INDEXES = [
    "CREATE INDEX IF NOT EXISTS idx_questions_session ON session_questions(session_id, idx)",
    "CREATE INDEX IF NOT EXISTS idx_turns_session ON turns(session_id, question_row_id)",
    "CREATE INDEX IF NOT EXISTS idx_sessions_updated ON practice_sessions(updated_at DESC)",
]


def _path() -> str:
    return os.environ.get("OFFERPILOT_DB", "offerpilot.sqlite3")


@contextmanager
def connection():
    """一次请求一个连接；WAL 模式让读写互不阻塞。"""
    path = _path()
    if path != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=15, isolation_level=None)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=5000")
        migrate(conn)
        conn.execute("BEGIN")
        yield conn
        conn.execute("COMMIT")
    except Exception:
        try:
            conn.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise
    finally:
        conn.close()


_migrated_for: str | None = None


def migrate(conn: sqlite3.Connection) -> None:
    """幂等迁移：建表 + 补列 + 建索引。"""
    global _migrated_for
    path = _path()
    if _migrated_for == path:
        return  # 同一进程内只做一次，避免每个请求都跑 DDL

    for statement in _SCHEMA:
        conn.execute(statement)
    for table, column, ddl in _COLUMNS:
        existing = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}
        if column not in existing:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")
    for statement in _INDEXES:
        conn.execute(statement)
    _migrated_for = path


def reset_migrations() -> None:
    """测试切库时调用，强制下一次重新迁移。"""
    global _migrated_for
    _migrated_for = None


def row_to_dict(row: sqlite3.Row | None) -> dict | None:
    return dict(row) if row is not None else None
