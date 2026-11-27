from __future__ import annotations

import json, logging, sqlite3
from datetime import timedelta
from typing import Any
from ..timeutil import now_utc, to_iso, parse_dt
from ..recurrence import next_occurrences

log = logging.getLogger(__name__)


DEFAULT_LEADS = {"planned": 20, "due_soon": 360, "due_imminent": 60}


ROLLING_HORIZON_DAYS = 30


ROLLING_MIN_COVER_DAYS = 7


def _stored_recurrence(raw: str | None) -> dict | None:
    """A malformed stored rule must not hide the task or block unrelated reminders."""
    if not raw:
        return None
    try:
        rule = json.loads(raw)
    except (TypeError, ValueError):
        return None
    return rule if isinstance(rule, dict) else None


ESCALATE_MINUTES = 5


def _insert_reminders(conn: sqlite3.Connection, occ_id: int, planned_at: str | None,
                      due_at: str | None, leads: dict, created_at: str) -> None:
    def add(fire_dt, lead, kind):
        # key 带 fire_at：改时间/snooze 后 fire_at 不同 → 新 key，不会被已 sent 的旧行吞掉
        conn.execute(
            "INSERT OR IGNORE INTO reminder(occurrence_id,fire_at,lead_minutes,kind,status,idempotency_key,created_at)"
            " VALUES(?,?,?,?,'pending',?,?)",
            (occ_id, to_iso(fire_dt), lead, kind, f"{occ_id}:{kind}:{to_iso(fire_dt)}", created_at),
        )
    def before(when, minutes):
        try:
            return when - timedelta(minutes=minutes)
        except OverflowError as exc:
            raise ValueError("提醒时间超出可支持范围") from exc

    if planned_at:
        p = parse_dt(planned_at)
        add(before(p, leads["planned"]), leads["planned"], "planned")
        # 升级档：用户没回应 -20min 提醒时，-5min 和到点再敲一次；创建时已不足
        # 20min 的，planned 档会因在补发窗口内而立刻触发，升级档照常兜底
        add(before(p, ESCALATE_MINUTES), ESCALATE_MINUTES, "minus5")
        add(p, 0, "at_time")
    if due_at:
        d = parse_dt(due_at)
        add(before(d, leads["due_soon"]), leads["due_soon"], "due_soon")
        add(before(d, leads["due_imminent"]), leads["due_imminent"], "due_imminent")
        # 截止时刻兜底：-1h 提醒后用户仍无动静，DDL 当天敲最后一次
        add(d, 0, "at_due")


def _rebuild_reminders(conn: sqlite3.Connection, where_sql: str, arg: int, leads: dict, now_iso: str) -> None:
    conn.execute(f"DELETE FROM reminder WHERE status='pending' AND occurrence_id IN (SELECT id FROM occurrence WHERE {where_sql})", (arg,))
    conn.execute(f"UPDATE reminder SET status='suppressed', claim_token=NULL, idempotency_key=NULL,"
                 f" error='计划已改变' WHERE status IN ('failed','sending') AND occurrence_id IN"
                 f" (SELECT id FROM occurrence WHERE {where_sql})", (arg,))
    for o in conn.execute(f"SELECT id, planned_at, due_at FROM occurrence WHERE {where_sql} AND status='pending'", (arg,)):
        _insert_reminders(conn, o["id"], o["planned_at"], o["due_at"], leads, now_iso)


def expand_recurring(conn: sqlite3.Connection, leads: dict | None = None,
                     now: Any = None, min_cover_days: int = ROLLING_MIN_COVER_DAYS) -> int:
    """滚动展开：为每个 active 重复任务补足未来实例，返回新增实例数（幂等）。

    创建任务时只物化 horizon 天内的实例；之后靠调度器每次 tick 调用本函数
    往前滚，否则重复任务会在 horizon 用尽后静默不再有提醒。
    """
    leads = leads or DEFAULT_LEADS
    now_dt = now or now_utc()
    now_iso = to_iso(now_dt)
    cover_end = to_iso(now_dt + timedelta(days=min_cover_days))
    added = 0
    tasks = conn.execute(
        "SELECT t.id, t.recurrence_json FROM task t"
        " WHERE t.status='active' AND t.recurrence_json IS NOT NULL"
        " AND NOT EXISTS (SELECT 1 FROM occurrence o WHERE o.task_id=t.id"
        " AND o.status='pending' AND o.planned_at>=?)", (cover_end,),
    ).fetchall()
    for t in tasks:
        rec = _stored_recurrence(t["recurrence_json"])
        if not rec:
            continue
        try:
            occs = next_occurrences(rec, now=now_dt)
        except (ValueError, TypeError, KeyError, OverflowError):
            log.warning("expand_recurring: task %s 的 recurrence 无法展开", t["id"])
            continue
        if not occs:
            continue
        # 去重要覆盖全部状态——只看 pending 会把用户已 done/skipped 的实例复活
        existing = {
            r["planned_at"] for r in conn.execute(
                "SELECT planned_at FROM occurrence WHERE task_id=? AND planned_at BETWEEN ? AND ?",
                (t["id"], to_iso(occs[0]), to_iso(occs[-1])))
        }
        for dt in occs:
            iso = to_iso(dt)
            if iso in existing:
                continue
            cur = conn.execute(
                "INSERT INTO occurrence(task_id,planned_at,status,created_at,updated_at) VALUES(?,?,'pending',?,?)",
                (t["id"], iso, now_iso, now_iso))
            _insert_reminders(conn, int(cur.lastrowid), iso, None, leads, now_iso)
            added += 1
    return added
