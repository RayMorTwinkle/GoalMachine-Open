from __future__ import annotations

import sqlite3
from typing import Any
from datetime import timedelta
from ..timeutil import now_utc, to_iso
from .events import _event


def create_goal(conn, title, motivation=None, horizon_days=None) -> int:
    with conn:
        return insert_goal(conn, title, motivation, horizon_days)


def insert_goal(
    conn: sqlite3.Connection,
    title: str,
    motivation: str | None = None,
    horizon_days: int | None = None,
    *, channel: str = "web",
) -> int:
    now_dt = now_utc()
    now = to_iso(now_dt)
    # ends_at 由 horizon_days 推算——全览的「已过期目标」标记依赖它
    ends_at = to_iso(now_dt + timedelta(days=horizon_days)) if horizon_days else None
    cur = conn.execute(
        "INSERT INTO goal(title,motivation,horizon_days,ends_at,status,created_at,updated_at)"
        " VALUES(?,?,?,?,'active',?,?)",
        (title, motivation, horizon_days, ends_at, now, now),
    )
    goal_id = int(cur.lastrowid)
    _event(conn, "goal", goal_id, "create", to_status="active", channel=channel)
    return goal_id


def update_goal(conn: sqlite3.Connection, goal_id: int, title: str | None = None,
                motivation: str | None = None, horizon_days: int | None = None,
                status: str | None = None) -> dict[str, Any] | None:
    row = conn.execute("SELECT * FROM goal WHERE id=?", (goal_id,)).fetchone()
    if row is None:
        return None
    updates: dict[str, Any] = {}
    for k, v in (("title", title), ("motivation", motivation),
                 ("horizon_days", horizon_days), ("status", status)):
        if v is not None:
            updates[k] = v
    if horizon_days is not None:  # 改了期限就同步重算 ends_at
        updates["ends_at"] = to_iso(now_utc() + timedelta(days=horizon_days))
    if updates:
        updates["updated_at"] = to_iso(now_utc())
        sets = ", ".join(f"{k}=?" for k in updates)
        conn.execute(f"UPDATE goal SET {sets} WHERE id=?", (*updates.values(), goal_id))
        _event(conn, "goal", goal_id, "update", from_status=row["status"],
               to_status=updates.get("status", row["status"]),
               detail={k: v for k, v in updates.items() if k != "updated_at"})
        conn.commit()
    return dict(conn.execute("SELECT * FROM goal WHERE id=?", (goal_id,)).fetchone())


def goal_progress(conn: sqlite3.Connection, goal_id: int) -> dict:
    row = conn.execute("""
        SELECT COUNT(DISTINCT t.id) AS tasks, COUNT(o.id) AS total,
               COUNT(*) FILTER (WHERE o.status='done') AS done,
               COUNT(*) FILTER (WHERE o.status='skipped') AS skipped,
               COUNT(*) FILTER (WHERE o.status='expired') AS expired
        FROM task t LEFT JOIN occurrence o ON o.task_id=t.id AND (
            o.status IN ('done','skipped') OR COALESCE(o.planned_at,o.due_at) IS NULL
            OR COALESCE(o.planned_at,o.due_at)<=?)
        WHERE t.goal_id=? AND t.status!='deleted'
    """, (to_iso(now_utc()), goal_id)).fetchone()
    total = row["total"]
    return {
        **row, "goal_id": goal_id,
        "pending": total - row["done"] - row["skipped"] - row["expired"],
        "progress_basis": "elapsed_occurrences",
        "progress": round(row["done"] * 100 / total) if total else 0,
    }


def list_goals(conn: sqlite3.Connection, include_archived: bool = False,
               include_deleted: bool = False) -> list[dict]:
    sql = "SELECT * FROM goal"
    conds = []
    if not include_archived:
        conds.append("status!='archived'")
    if not include_deleted:
        conds.append("status!='deleted'")
    if conds:
        sql += " WHERE " + " AND ".join(conds)
    sql += " ORDER BY id DESC"
    out = []
    for g in conn.execute(sql):
        row = dict(g)
        row.update(goal_progress(conn, g["id"]))
        out.append(row)
    return out

def goal_detail(conn: sqlite3.Connection, goal_id: int) -> dict | None:
    row = conn.execute("SELECT * FROM goal WHERE id=?", (goal_id,)).fetchone()
    if row is None:
        return None
    tasks = conn.execute(
        "SELECT * FROM task WHERE goal_id=? AND status!='deleted' ORDER BY id", (goal_id,))
    return {**row, **goal_progress(conn, goal_id), "tasks": [dict(t) for t in tasks]}


def change_goal_status(conn, goal_id: int, status: str, action: str) -> bool:
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT status FROM goal WHERE id=?", (goal_id,)).fetchone()
        if row is None:
            return False
        conn.execute("UPDATE goal SET status=?, updated_at=? WHERE id=?", (status, to_iso(now_utc()), goal_id))
        _event(conn, "goal", goal_id, action, from_status=row["status"], to_status=status)
    return True
