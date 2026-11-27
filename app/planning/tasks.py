from __future__ import annotations

import json, sqlite3
from typing import Any
from datetime import timedelta
from ..timeutil import now_utc, to_iso, parse_dt
from ..recurrence import next_occurrences
from .events import _event
from .reminders import DEFAULT_LEADS, _insert_reminders, _rebuild_reminders


SNOOZE_PRESETS = {"1h": timedelta(hours=1), "1d": timedelta(days=1), "1w": timedelta(weeks=1)}


MUTE_PRESETS = {"1d": timedelta(days=1), "3d": timedelta(days=3)}


CLEARABLE_FIELDS = {"planned_at", "due_at", "recurrence", "goal_id", "note"}


def _norm_dt(value: str | None) -> str | None:
    return to_iso(parse_dt(value)) if value else None


def get_task(conn: sqlite3.Connection, task_id: int) -> dict[str, Any] | None:
    task = conn.execute("SELECT * FROM task WHERE id=?", (task_id,)).fetchone()
    if task is None:
        return None
    out = dict(task)
    out["occurrences"] = [
        dict(r) for r in conn.execute(
            "SELECT * FROM occurrence WHERE task_id=? ORDER BY COALESCE(planned_at, due_at) IS NULL, planned_at, due_at",
            (task_id,),
        )
    ]
    return out


def create_task(conn, payload, leads=None) -> dict:
    with conn:
        return insert_task(conn, payload, leads)


def insert_task(conn: sqlite3.Connection, payload: Any, leads: dict | None = None, *, channel: str = "web") -> dict[str, Any]:
    now = to_iso(now_utc())
    leads = leads or DEFAULT_LEADS
    planned, due = _norm_dt(payload.planned_at), _norm_dt(payload.due_at)
    rec = getattr(payload, "recurrence", None)
    if rec is not None and hasattr(rec, "model_dump"):
        rec = rec.model_dump()
    elif rec is not None:
        rec = dict(rec)
    rec_json = json.dumps(rec, ensure_ascii=False) if rec else None

    occs = next_occurrences(rec) if rec else []
    if rec and not occs:
        raise ValueError("重复规则在展开窗口内没有产生任何实例")
    if rec and planned is None and occs:
        planned = to_iso(occs[0])

    cur = conn.execute(
        "INSERT INTO task(goal_id,title,note,planned_at,due_at,recurrence_json,priority,status,created_at,updated_at)"
        " VALUES(?,?,?,?,?,?,?,'active',?,?)",
        (payload.goal_id, payload.title, payload.note, planned, due, rec_json, payload.priority, now, now),
    )
    task_id = int(cur.lastrowid)
    if rec:
        for dt in occs:
            cur = conn.execute(
                "INSERT INTO occurrence(task_id,planned_at,status,created_at,updated_at)"
                " VALUES(?,?,'pending',?,?)",
                (task_id, to_iso(dt), now, now),
            )
            _insert_reminders(conn, int(cur.lastrowid), to_iso(dt), None, leads, now)
    else:
        cur = conn.execute(
            "INSERT INTO occurrence(task_id,planned_at,due_at,status,created_at,updated_at)"
            " VALUES(?,?,?,'pending',?,?)",
            (task_id, planned, due, now, now),
        )
        _insert_reminders(conn, int(cur.lastrowid), planned, due, leads, now)
    _event(conn, "task", task_id, "create", to_status="active", channel=channel, detail={"recurrence": rec} if rec else None)
    return get_task(conn, task_id)


def list_tasks(conn: sqlite3.Connection, status: str = "active") -> list[dict[str, Any]]:
    return [dict(r) for r in conn.execute(
        "SELECT * FROM task WHERE status=? ORDER BY priority DESC, COALESCE(planned_at, due_at) IS NULL, planned_at, due_at",
        (status,),
    )]


def _reexpand(conn: sqlite3.Connection, task_id: int, leads: dict, now: str) -> None:
    """重复规则变化后重新展开：删掉未完成实例与它们的全部提醒，按新规则重建。
    reminder.occurrence_id 是强制 FK——已 sent/failed 的提醒也指着 pending occurrence，
    只删 pending reminder 会让 DELETE occurrence 撞外键（B2）。"""
    conn.execute("DELETE FROM reminder WHERE occurrence_id IN"
                 " (SELECT id FROM occurrence WHERE task_id=? AND status='pending')", (task_id,))
    conn.execute("DELETE FROM occurrence WHERE task_id=? AND status='pending'", (task_id,))
    row = conn.execute("SELECT planned_at, due_at, recurrence_json FROM task WHERE id=?", (task_id,)).fetchone()
    rec_json = row["recurrence_json"]
    rec = json.loads(rec_json) if rec_json else None
    planned, due = row["planned_at"], row["due_at"]
    if rec:
        occs = next_occurrences(rec)
        settled = {r["planned_at"] for r in conn.execute(
            "SELECT planned_at FROM occurrence WHERE task_id=?", (task_id,))}
        if planned is None and occs:
            planned = to_iso(occs[0])
            conn.execute("UPDATE task SET planned_at=? WHERE id=?", (planned, task_id))
        for dt in occs:
            if to_iso(dt) in settled:
                continue
            cur = conn.execute(
                "INSERT INTO occurrence(task_id,planned_at,status,created_at,updated_at) VALUES(?,?,'pending',?,?)",
                (task_id, to_iso(dt), now, now))
            _insert_reminders(conn, int(cur.lastrowid), to_iso(dt), None, leads, now)
    else:
        cur = conn.execute(
            "INSERT INTO occurrence(task_id,planned_at,due_at,status,created_at,updated_at) VALUES(?,?,?,'pending',?,?)",
            (task_id, planned, due, now, now))
        _insert_reminders(conn, int(cur.lastrowid), planned, due, leads, now)


def update_task(conn: sqlite3.Connection, task_id: int, payload: Any, leads: dict | None = None) -> dict[str, Any] | None:
    with conn:
        if not conn.in_transaction:
            conn.execute("BEGIN IMMEDIATE")
        if getattr(payload, "status", None) not in (None, "active", "archived"):
            raise ValueError("改计划只允许 active/archived；删除请走专用删除流程")
        row = conn.execute("SELECT * FROM task WHERE id=?", (task_id,)).fetchone()
        if row is None:
            return None
        leads = leads or DEFAULT_LEADS
        now = to_iso(now_utc())
        updates: dict[str, Any] = {}
        for field in ("title", "note", "priority", "status", "goal_id"):
            val = getattr(payload, field, None)
            if val is not None:
                updates[field] = val
        for field in ("planned_at", "due_at"):
            val = getattr(payload, field, None)
            if val is not None:
                updates[field] = _norm_dt(val)
        rec = getattr(payload, "recurrence", None)
        rec_changed = rec is not None
        if rec is not None:
            rec = rec.model_dump() if hasattr(rec, "model_dump") else dict(rec)
            updates["recurrence_json"] = json.dumps(rec, ensure_ascii=False) if rec else None
            if rec and not next_occurrences(rec):  # 与 create_task 同口径：展开为空直接拒
                raise ValueError("重复规则在展开窗口内没有产生任何实例")
        for field in (getattr(payload, "clear", None) or []):
            if field not in CLEARABLE_FIELDS:
                raise ValueError(f"clear 不支持的字段: {field}")
            if field == "recurrence":
                updates["recurrence_json"] = None
                rec_changed = True
            elif field == "goal_id":
                updates["goal_id"] = None
            else:
                updates[field] = None
        if not updates:
            return get_task(conn, task_id)
        updates["updated_at"] = now
        sets = ", ".join(f"{k}=?" for k in updates)
        conn.execute(f"UPDATE task SET {sets} WHERE id=?", (*updates.values(), task_id))
        is_recurring = bool(row["recurrence_json"]) or bool(updates.get("recurrence_json"))
        if rec_changed:
            _reexpand(conn, task_id, leads, now)
        elif is_recurring:
            # 重复任务的 planned_at/due_at 只是 task 行上的默认语义，不能把全部
            # pending 实例压平到同一时刻；要移动实例应改 recurrence（走 _reexpand）
            pass
        else:
            for field in ("planned_at", "due_at"):
                if field in updates:
                    conn.execute(
                        f"UPDATE occurrence SET {field}=?, updated_at=? WHERE task_id=? AND status='pending'",
                        (updates[field], now, task_id))
            if "planned_at" in updates or "due_at" in updates:
                _rebuild_reminders(conn, "task_id=?", task_id, leads, now)
        _event(conn, "task", task_id, "update", detail={k: v for k, v in updates.items() if k != "updated_at"})
        return get_task(conn, task_id)


def set_task_status(conn: sqlite3.Connection, task_id: int, status: str) -> dict[str, Any] | None:
    row = conn.execute("SELECT status FROM task WHERE id=?", (task_id,)).fetchone()
    if row is None:
        return None
    now = to_iso(now_utc())
    conn.execute("UPDATE task SET status=?, updated_at=? WHERE id=?", (status, now, task_id))
    if status in ("deleted", "archived"):
        # 级联收尾：pending 实例/提醒不该以 pending 形态永久挂着（查询虽被 t.status 挡住，但留垃圾行）
        conn.execute("UPDATE occurrence SET status='expired', updated_at=?"
                     " WHERE task_id=? AND status='pending'", (now, task_id))
        conn.execute("UPDATE reminder SET status='suppressed', claim_token=NULL WHERE status IN ('pending','sending','failed')"
                     " AND occurrence_id IN (SELECT id FROM occurrence WHERE task_id=?)", (task_id,))
    _event(conn, "task", task_id, status, from_status=row["status"], to_status=status)
    conn.commit()
    return get_task(conn, task_id)


def mute_task(conn: sqlite3.Connection, task_id: int, until: str | None) -> dict[str, Any] | None:
    row = conn.execute("SELECT id, mute_until FROM task WHERE id=?", (task_id,)).fetchone()
    if row is None:
        return None
    conn.execute("UPDATE task SET mute_until=?, updated_at=? WHERE id=?", (until, to_iso(now_utc()), task_id))
    resume = until or to_iso(now_utc())
    if until or row["mute_until"]:
        conn.execute(
            "UPDATE reminder SET fire_at=?, status='pending', sending_at=NULL, claim_token=NULL, retry_count=0"
            " WHERE occurrence_id IN (SELECT id FROM occurrence WHERE task_id=? AND status='pending')"
            " AND status IN ('pending','failed','sending') AND fire_at<=?",
            (resume, task_id, max(until or "", row["mute_until"] or "")))
    _event(conn, "task", task_id, "mute", detail={"until": until})
    conn.commit()
    return get_task(conn, task_id)


def occurrence_action(conn: sqlite3.Connection, occ_id: int, payload: Any, channel: str = "web", leads: dict | None = None) -> dict[str, Any] | None:
    with conn:
        if not conn.in_transaction:
            conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT o.*, t.priority, t.mute_until, t.status AS task_status"
            " FROM occurrence o JOIN task t ON t.id=o.task_id WHERE o.id=?",
            (occ_id,),
        ).fetchone()
        if row is None:
            return None
        now = to_iso(now_utc())
        action = payload.action
        # 状态机守卫：complete/skip/snooze 只作用于 pending 实例（pin/unpin 是 task 级，不限）
        if action in ("complete", "skip", "snooze") and row["status"] != "pending":
            raise ValueError(f"实例已是 {row['status']} 状态，不能 {action}")
        if action in ("complete", "skip", "snooze") and row["task_status"] != "active":
            raise ValueError(f"任务已是 {row['task_status']} 状态，不能动它的实例")

        if action in ("complete", "skip"):
            new_status = "done" if action == "complete" else "skipped"
            conn.execute("UPDATE occurrence SET status=?, updated_at=? WHERE id=?", (new_status, now, occ_id))
            conn.execute("UPDATE reminder SET status='suppressed', claim_token=NULL WHERE occurrence_id=?"
                         " AND status IN ('pending','failed','sending')", (occ_id,))
            _event(conn, "occurrence", occ_id, action, from_status=row["status"], to_status=new_status, channel=channel)

        elif action == "snooze":
            target = None
            if payload.snooze_to:
                target = _norm_dt(payload.snooze_to)
            elif payload.preset:
                target = to_iso(now_utc() + SNOOZE_PRESETS[payload.preset])
            if target is None:
                raise ValueError("snooze 需要 snooze_to 或 preset")
            if target <= now:
                raise ValueError("snooze 目标必须是将来的时间")
            field = "planned_at" if row["planned_at"] else "due_at"
            conn.execute(
                f"UPDATE occurrence SET {field}=?, status='pending', snooze_count=snooze_count+1, updated_at=? WHERE id=?",
                (target, now, occ_id),
            )
            _event(conn, "occurrence", occ_id, "snooze", detail={"field": field, "to": target}, channel=channel)
            _rebuild_reminders(conn, "id=?", occ_id, leads or DEFAULT_LEADS, now)

        elif action in ("pin", "unpin"):
            # 幂等：pin = 提到正优先级（重复点不再涨），unpin = 归零
            if action == "pin":
                conn.execute("UPDATE task SET priority=MAX(priority,1), updated_at=? WHERE id=?", (now, row["task_id"]))
            else:
                conn.execute("UPDATE task SET priority=0, updated_at=? WHERE id=?", (now, row["task_id"]))
            _event(conn, "task", row["task_id"], action, channel=channel)

        else:  # pragma: no cover - schema 已限制
            raise ValueError(f"unknown action {action}")

        return dict(conn.execute("SELECT * FROM occurrence WHERE id=?", (occ_id,)).fetchone())
