"""Validated proposals and atomic capture across the desk and conversational tools."""
from __future__ import annotations

import hashlib
import sqlite3
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from ..schemas import Recurrence, TaskCreate
from ..timeutil import parse_dt, to_iso
from .goals import insert_goal
from .tasks import get_task, insert_task

Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
Source = Literal["web", "feishu", "qq"]


class Proposal(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    title: Title
    intent: Literal["create_task", "create_goal"] = "create_task"
    note: str | None = Field(None, max_length=4000)
    goal_id: int | None = Field(None, gt=0)
    goal_title: Title | None = None
    goal_motivation: str | None = Field(None, max_length=4000)
    goal_horizon_days: int | None = Field(None, ge=1, le=3650)
    planned_at: str | None = None
    due_at: str | None = None
    priority: int = Field(0, ge=0, le=2)
    recurrence: Recurrence | None = None
    confidence: float | None = Field(None, ge=0, le=1)
    clarify: str | None = None
    raw_text: str | None = Field(None, max_length=1000)

    @field_validator("planned_at", "due_at")
    @classmethod
    def normalize_time(cls, value):
        return to_iso(parse_dt(value)) if value is not None else None


class ParseCommitIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    proposal: Proposal


class CaptureConflict(ValueError):
    pass


def commit_capture(conn: sqlite3.Connection, draft: Proposal, *, leads=None,
                   source: Source = "web", request_id: str | None = None,
                   reuse_goal: bool = False, replay_text: str | None = None) -> dict:
    if draft.clarify:
        raise ValueError(draft.clarify)
    identity = replay_text if replay_text is not None else draft.model_dump_json()
    digest = hashlib.sha256(identity.encode()).hexdigest()
    with conn:
        if not conn.in_transaction:
            conn.execute("BEGIN IMMEDIATE")
        if request_id:
            prior = conn.execute("SELECT digest,task_id FROM capture_receipt WHERE source=? AND request_id=?",
                                 (source, request_id)).fetchone()
            if prior:
                if prior["digest"] != digest:
                    raise CaptureConflict("同一消息已保存为不同的任务")
                task = get_task(conn, prior["task_id"])
                return {"task": task, "goal_id": task["goal_id"], "replayed": True}

        gid = draft.goal_id
        goal_title = draft.goal_title or (draft.title if draft.intent == "create_goal" else None)
        if goal_title and gid is None:
            existing = conn.execute("SELECT id FROM goal WHERE status='active' AND title=? ORDER BY id LIMIT 1",
                                    (goal_title,)).fetchone() if reuse_goal else None
            gid = existing["id"] if existing else insert_goal(
                conn, goal_title, draft.goal_motivation, draft.goal_horizon_days, channel=source)
        task = insert_task(conn, TaskCreate(title=draft.title, note=draft.note, goal_id=gid,
                           priority=draft.priority, planned_at=draft.planned_at, due_at=draft.due_at,
                           recurrence=draft.recurrence), leads, channel=source)
        if request_id:
            conn.execute("INSERT INTO capture_receipt(source,request_id,digest,task_id) VALUES(?,?,?,?)",
                         (source, request_id, digest, task["id"]))
        return {"task": task, "goal_id": gid, "replayed": False}
