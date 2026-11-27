"""Read models for the desk. All panels observe the same SQLite snapshot."""
from datetime import datetime, time, timedelta

from ..timeutil import LOCAL, to_iso
from .coalescer import coalesce

ELIGIBLE = """FROM reminder r JOIN occurrence o ON o.id=r.occurrence_id
    JOIN task t ON t.id=o.task_id LEFT JOIN goal g ON g.id=t.goal_id
    WHERE r.status='pending' AND o.status='pending' AND t.status='active'
    AND (g.id IS NULL OR g.status='active')"""
CANDIDATE = "SELECT r.id,r.kind,r.fire_at,r.occurrence_id,t.title "


def collision_preview(conn, now: str, end: str):
    slot = conn.execute("SELECT r.fire_at " + ELIGIBLE +
                        " AND (t.mute_until IS NULL OR t.mute_until<=r.fire_at) AND r.fire_at>=? AND r.fire_at<? GROUP BY r.fire_at HAVING COUNT(*)>1 ORDER BY r.fire_at LIMIT 1",
                        (now, end)).fetchone()
    if slot is None:
        return None
    rows = conn.execute(CANDIDATE + ELIGIBLE + " AND (t.mute_until IS NULL OR t.mute_until<=r.fire_at) AND r.fire_at=? ORDER BY r.id",
                        (slot["fire_at"],)).fetchall()
    batch = coalesce(rows)
    return {"at": rows[0]["fire_at"], "before": [dict(r) for r in rows],
            "items": [dict(r) for r in batch.items], "folded": len(batch.merged)}


def desk_snapshot(conn, now: datetime):
    local = now.astimezone(LOCAL)
    monday = local.date() - timedelta(days=local.weekday())
    start = datetime.combine(monday, time.min, LOCAL)
    with conn:
        conn.execute("BEGIN")
        goals = conn.execute("SELECT id,title FROM goal WHERE status='active' ORDER BY id").fetchall()
        tasks = conn.execute("""
            WITH ranked AS (
                SELECT id,task_id,COALESCE(planned_at,due_at) AS at,
                       ROW_NUMBER() OVER (PARTITION BY task_id ORDER BY COALESCE(planned_at,due_at) IS NULL,
                                          COALESCE(planned_at,due_at),id) AS position
                FROM occurrence WHERE status='pending'
            )
            SELECT t.id,t.title,t.goal_id,t.priority,t.recurrence_json IS NOT NULL AS recurring,
                   r.id AS occurrence_id,r.at
            FROM task t LEFT JOIN ranked r ON r.task_id=t.id AND r.position=1
            LEFT JOIN goal g ON g.id=t.goal_id
            WHERE t.status='active' AND (g.id IS NULL OR g.status='active')
            ORDER BY t.priority DESC,r.at IS NULL,r.at,t.id""").fetchall()
        timeline = conn.execute("""
            SELECT o.id,o.status,t.title,COALESCE(o.planned_at,o.due_at) AS at
            FROM occurrence o JOIN task t ON t.id=o.task_id LEFT JOIN goal g ON g.id=t.goal_id
            WHERE t.status='active' AND (g.id IS NULL OR g.status='active') AND o.status IN ('pending','done')
            AND COALESCE(o.planned_at,o.due_at)>=? AND COALESCE(o.planned_at,o.due_at)<?
            ORDER BY at,o.id""", (to_iso(start), to_iso(start + timedelta(weeks=1)))).fetchall()
        return {
            "day": local.date().isoformat(), "goals": [dict(r) for r in goals],
            "tasks": [dict(r) for r in tasks], "timeline": [dict(r) for r in timeline],
            "collision": collision_preview(conn, to_iso(now), to_iso(now + timedelta(days=7))),
            "inbox": [dict(r) for r in conn.execute("SELECT id,content,created_at FROM message"
                       " WHERE kind='reminder' ORDER BY id DESC LIMIT 5")],
        }
