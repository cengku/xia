"""SQLite 持久化：解析缓存 + 任务记录。

内部工具规模用 SQLite 足够；所有查询都在毫秒级，不做异步包装。
"""
import json
import sqlite3
import time
import uuid

from ..config import get_settings
from ..models.schema import ParseResult

SCHEMA = """
CREATE TABLE IF NOT EXISTS parse_task (
    id          TEXT PRIMARY KEY,
    platform    TEXT NOT NULL,
    content_id  TEXT NOT NULL,
    source_url  TEXT NOT NULL,
    result_json TEXT,
    status      TEXT NOT NULL,
    error_code  INTEGER,
    created_at  INTEGER NOT NULL,
    expires_at  INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_task_cid ON parse_task(platform, content_id);
CREATE INDEX IF NOT EXISTS idx_task_exp ON parse_task(expires_at);
"""


def _conn() -> sqlite3.Connection:
    conn = sqlite3.connect(get_settings().db_path, check_same_thread=False, timeout=10)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with _conn() as conn:
        conn.executescript(SCHEMA)


def get_cached(platform: str, content_id: str) -> ParseResult | None:
    now = int(time.time())
    with _conn() as conn:
        row = conn.execute(
            "SELECT result_json FROM parse_task "
            "WHERE platform=? AND content_id=? AND status='success' "
            "AND expires_at>? ORDER BY created_at DESC LIMIT 1",
            (platform, content_id, now),
        ).fetchone()
    if not row or not row["result_json"]:
        return None
    try:
        return ParseResult.model_validate_json(row["result_json"])
    except Exception:  # noqa: BLE001
        return None


def save_success(platform: str, content_id: str, source_url: str, result: ParseResult) -> str:
    task_id = uuid.uuid4().hex[:16]
    ttl = get_settings().cache_ttl
    now = int(time.time())
    exclude = None if get_settings().enable_raw else {"raw"}
    payload = result.model_dump_json(exclude=exclude)
    with _conn() as conn:
        conn.execute(
            "INSERT INTO parse_task "
            "(id, platform, content_id, source_url, result_json, status, created_at, expires_at) "
            "VALUES (?,?,?,?,?,'success',?,?)",
            (task_id, platform, content_id, source_url, payload, now, now + ttl),
        )
    return task_id


def save_failure(platform: str, content_id: str, source_url: str, error_code: int) -> str:
    task_id = uuid.uuid4().hex[:16]
    now = int(time.time())
    with _conn() as conn:
        conn.execute(
            "INSERT INTO parse_task "
            "(id, platform, content_id, source_url, status, error_code, created_at, expires_at) "
            "VALUES (?,?,?,?,'failed',?,?,?)",
            (task_id, platform, content_id, source_url, error_code, now, now + 3600),
        )
    return task_id


def get_task_by_content(platform: str, content_id: str) -> str | None:
    """缓存命中时回填 task_id，前端行为保持一致。"""
    with _conn() as conn:
        row = conn.execute(
            "SELECT id FROM parse_task WHERE platform=? AND content_id=? "
            "AND status='success' ORDER BY created_at DESC LIMIT 1",
            (platform, content_id),
        ).fetchone()
    return row["id"] if row else None


def get_task(task_id: str) -> dict | None:
    with _conn() as conn:
        row = conn.execute(
            "SELECT * FROM parse_task WHERE id=?", (task_id,)
        ).fetchone()
    return dict(row) if row else None


def purge_expired(older_than: int | None = None) -> int:
    cutoff = older_than or (int(time.time()) - 7 * 86400)
    with _conn() as conn:
        cur = conn.execute("DELETE FROM parse_task WHERE expires_at < ?", (cutoff,))
        return cur.rowcount


def stats() -> dict:
    with _conn() as conn:
        total = conn.execute("SELECT COUNT(*) c FROM parse_task").fetchone()["c"]
        ok = conn.execute(
            "SELECT COUNT(*) c FROM parse_task WHERE status='success'"
        ).fetchone()["c"]
    return {"total": total, "success": ok, "failed": total - ok}
