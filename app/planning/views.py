from __future__ import annotations

import sqlite3
from typing import Any
from datetime import timedelta
from ..timeutil import now_utc, to_iso, parse_dt, day_bounds
from .reminders import _stored_recurrence


def query_items(conn: sqlite3.Connection, scope: str = "today", date_str: str | None = None,
                status: str | None = None, goal_id: int | None = None,
                query: str | None = None, limit: int = 30) -> dict[str, Any]:
    """通用事项查询：返回扁平列表，每项同时带 task_id 与 occurrence_id。"""
    limit = max(1, min(int(limit or 30), 100))
    now = to_iso(now_utc())
    where: list[str] = []
    params: list[Any] = []
    if scope == "date":
        _, start, end = day_bounds(date_str)
        where.append("COALESCE(o.planned_at,o.due_at) >= ? AND COALESCE(o.planned_at,o.due_at) < ?")
        params += [start, end]
    elif scope == "overdue":
        where.append("COALESCE(o.planned_at,o.due_at) < ?")
        params.append(now)
    elif scope == "upcoming":
        where.append("(COALESCE(o.planned_at,o.due_at) IS NULL OR COALESCE(o.planned_at,o.due_at) >= ?)")
        params.append(now)
    elif scope == "week":
        _, start, _ = day_bounds(None)
        week_end = to_iso(parse_dt(start) + timedelta(days=7))
        where.append("COALESCE(o.planned_at,o.due_at) >= ? AND COALESCE(o.planned_at,o.due_at) < ?")
        params += [start, week_end]
    elif scope == "today":
        _, _, end = day_bounds(None)
        where.append("(COALESCE(o.planned_at,o.due_at) IS NULL OR COALESCE(o.planned_at,o.due_at) < ?)")
        params.append(end)
    where.append("t.status='active'")
    if status:
        where.append("o.status=?")
        params.append(status)
    elif scope in ("today", "date", "overdue", "upcoming", "week"):
        where.append("o.status='pending'")
    if goal_id:
        where.append("t.goal_id=?")
        params.append(int(goal_id))
    if query:
        where.append("(t.title LIKE ? OR COALESCE(t.note,'') LIKE ?)")
        params += [f"%{query}%", f"%{query}%"]
    sql = ("SELECT o.*, t.title, t.note, t.priority, t.mute_until, t.goal_id, t.recurrence_json"
           " FROM occurrence o JOIN task t ON t.id=o.task_id")
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += (" ORDER BY t.priority DESC, COALESCE(o.planned_at,o.due_at) IS NULL,"
            " o.planned_at, o.due_at LIMIT ?")
    params.append(limit)
    items = []
    for r in conn.execute(sql, params):
        it = _item(r)
        it["goal_id"] = r["goal_id"]
        it["recurrence"] = _stored_recurrence(r["recurrence_json"])
        ref = r["planned_at"] or r["due_at"]
        it["overdue"] = bool(ref and ref < now)
        items.append(it)
    return {"scope": scope, "count": len(items), "items": items}


def overview_view(conn: sqlite3.Connection) -> dict[str, Any]:
    """每日全览数据：未归档目标 + 每个目标下 active 任务的汇总 + 无目标 active 任务。

    按 task 聚合（重复任务逐条列 occurrence 会刷屏）：每个任务给出
    过期 pending 数 / 今天 pending 数 / 无时间 pending 数 / 下一个未来 pending 时刻。
    只含仍有 pending 实例的任务——实例全结清的任务对模型没有行动价值。
    """
    now = to_iso(now_utc())
    _, _, today_end = day_bounds(None)
    goals = [dict(r) for r in conn.execute(
        "SELECT * FROM goal WHERE status IN ('active','paused') ORDER BY id")]
    rows = conn.execute(
        "SELECT t.id, t.title, t.goal_id, t.recurrence_json, t.priority,"
        " SUM(CASE WHEN o.status='pending' AND COALESCE(o.planned_at,o.due_at) IS NOT NULL"
        "      AND COALESCE(o.planned_at,o.due_at) < ? THEN 1 ELSE 0 END) AS overdue_n,"
        " SUM(CASE WHEN o.status='pending' AND COALESCE(o.planned_at,o.due_at) >= ?"
        "      AND COALESCE(o.planned_at,o.due_at) < ? THEN 1 ELSE 0 END) AS today_n,"
        " SUM(CASE WHEN o.status='pending' AND COALESCE(o.planned_at,o.due_at) IS NULL"
        "      THEN 1 ELSE 0 END) AS anytime_n,"
        " MIN(CASE WHEN o.status='pending' AND COALESCE(o.planned_at,o.due_at) >= ?"
        "      THEN COALESCE(o.planned_at,o.due_at) END) AS next_at,"
        " COUNT(o.id) AS pending_n"
        " FROM task t LEFT JOIN occurrence o ON o.task_id=t.id AND o.status='pending'"
        " WHERE t.status='active' GROUP BY t.id ORDER BY t.id",
        (now, now, today_end, now)).fetchall()
    by_goal: dict[int, list[dict[str, Any]]] = {}
    standalone: list[dict[str, Any]] = []
    for r in rows:
        row = dict(r)
        if not row["pending_n"]:
            continue
        row["recurrence"] = _stored_recurrence(r["recurrence_json"])
        del row["recurrence_json"]
        if row["goal_id"] is None:
            standalone.append(row)
        else:
            by_goal.setdefault(row["goal_id"], []).append(row)
    for g in goals:
        g["tasks"] = by_goal.get(g["id"], [])
        g["expired"] = bool(g["ends_at"] and g["ends_at"] < now)
    return {"goals": goals, "standalone": standalone}


def _item(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "occurrence_id": row["id"],
        "task_id": row["task_id"],
        "title": row["title"],
        "note": row["note"],
        "planned_at": row["planned_at"],
        "due_at": row["due_at"],
        "status": row["status"],
        "priority": row["priority"],
        "pinned": bool(row["priority"] and row["priority"] > 0),
        "mute_until": row["mute_until"],
    }


def today_view(conn: sqlite3.Connection, date_str: str | None = None) -> dict[str, Any]:
    day, start, end = day_bounds(date_str)
    rows = conn.execute(
        "SELECT o.*, t.title, t.note, t.priority, t.mute_until"
        " FROM occurrence o JOIN task t ON t.id=o.task_id"
        " WHERE o.status='pending' AND t.status='active'"
        " AND COALESCE(NULLIF(o.planned_at,''),o.due_at,'') < ?"
        " ORDER BY t.priority DESC, COALESCE(o.planned_at, o.due_at) IS NULL, o.planned_at, o.due_at",
        (end,),
    ).fetchall()
    now_dt = now_utc()
    now_iso = to_iso(now_dt)
    timed, ddl, anytime = [], [], []

    for r in rows:
        item = _item(r)
        if r["planned_at"]:
            item["overdue"] = r["planned_at"] < start
            timed.append(item)
            continue
        if r["due_at"]:
            remaining = int((parse_dt(r["due_at"]) - now_dt).total_seconds())
            item["remaining_seconds"] = remaining
            item["overdue"] = remaining < 0
            ddl.append(item)
            continue
        anytime.append(item)

    return {
        "date": day,
        "now": now_iso,
        "timed": timed,
        "ddl": ddl,
        "anytime": anytime,
        "counts": {"timed": len(timed), "ddl": len(ddl), "anytime": len(anytime)},
    }
