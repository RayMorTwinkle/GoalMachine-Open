from __future__ import annotations

import json, sqlite3
from typing import Any
from ..timeutil import now_utc, to_iso


def _event(
    conn: sqlite3.Connection,
    entity_type: str,
    entity_id: int,
    action: str,
    from_status: str | None = None,
    to_status: str | None = None,
    channel: str = "web",
    actor: str = "user",
    detail: dict[str, Any] | None = None,
) -> None:
    conn.execute(
        "INSERT INTO event(entity_type,entity_id,action,from_status,to_status,channel,actor,detail_json,created_at)"
        " VALUES(?,?,?,?,?,?,?,?,?)",
        (entity_type, entity_id, action, from_status, to_status, channel, actor,
         json.dumps(detail, ensure_ascii=False) if detail else None, to_iso(now_utc())),
    )


def list_events(conn: sqlite3.Connection, entity_type: str | None = None,
                entity_id: int | None = None, limit: int = 100) -> list[dict[str, Any]]:
    where, params = [], []
    if entity_type:
        where.append("entity_type=?")
        params.append(entity_type)
    if entity_id is not None:
        where.append("entity_id=?")
        params.append(entity_id)
    sql = "SELECT * FROM event" + (" WHERE " + " AND ".join(where) if where else "")
    cur = conn.execute(sql + " ORDER BY id DESC LIMIT ?", (*params, limit))
    return [dict(r) for r in cur]


def export_events(conn: sqlite3.Connection, fmt: str = "jsonl", limit: int = 2000) -> str:
    """导出事件留痕：jsonl（逐行 JSON，便于再处理）或 markdown（便于人看）。"""
    rows = [dict(r) for r in conn.execute("SELECT * FROM event ORDER BY id DESC LIMIT ?", (limit,))]
    if fmt in ("md", "markdown"):
        lines = ["# 目标机 · 事件导出", "", f"共 {len(rows)} 条（倒序）", "",
                 "| 时间 | 实体 | 动作 | 状态变化 | 渠道 |", "|---|---|---|---|---|"]
        for r in rows:
            change = f"{r['from_status'] or ''}→{r['to_status'] or ''}".strip("→") or ""
            lines.append(f"| {r['created_at']} | {r['entity_type']}#{r['entity_id']} | {r['action']} | {change} | {r['channel'] or ''} |")
        return "\n".join(lines) + "\n"
    if not rows:
        return ""
    return "\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n"
