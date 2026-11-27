"""The same planning endpoints power the authenticated app and the loopback demo."""
import sqlite3
from fastapi import APIRouter, Depends, HTTPException

from .planning.capture import CaptureConflict, Proposal, commit_capture
from .planning.entries import Entry, EventId, Replay, Text, unpack
from .planning.offline import parse_offline
from .planning.repository import desk_snapshot
from .planning.tasks import occurrence_action
from .schemas import OccurrenceAction
from .timeutil import now_utc


class Preview(Entry):
    text: Text


class Save(Entry):
    request_id: EventId
    proposal: Proposal


def desk_router(get_conn, leads_of, *, demo=False):
    router = APIRouter(prefix="/v1/desk")

    @router.get("")
    def state(conn: sqlite3.Connection = Depends(get_conn)):
        return {"demo": demo, **desk_snapshot(conn, now_utc())}

    @router.post("/preview", response_model=Proposal)
    def preview(data: Preview):
        return parse_offline(data.text)

    def save(conn, draft, source, key, replay_text=None):
        try:
            result = commit_capture(conn, draft, source=source, request_id=key,
                                    reuse_goal=True, leads=leads_of(conn), replay_text=replay_text)
        except CaptureConflict as exc:
            raise HTTPException(409, str(exc)) from exc
        except (ValueError, sqlite3.IntegrityError) as exc:
            raise HTTPException(422, "提案无法保存，请检查目标、时间及循环规则") from exc
        return {"task_id": result["task"]["id"], "replayed": result["replayed"]}

    @router.post("/capture")
    def capture(data: Save, conn: sqlite3.Connection = Depends(get_conn)):
        return save(conn, data.proposal, "web", data.request_id)

    @router.post("/complete/{occurrence_id}")
    def complete(occurrence_id: int, conn: sqlite3.Connection = Depends(get_conn)):
        try:
            row = occurrence_action(conn, occurrence_id, OccurrenceAction(action="complete"))
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        if not row:
            raise HTTPException(404, "实例不存在")
        return {"id": row["id"], "status": row["status"]}

    if demo:
        @router.post("/replay")
        def replay(data: Replay, conn: sqlite3.Connection = Depends(get_conn)):
            key, text = unpack(data)
            return save(conn, parse_offline(text), data.source, key, text)

    return router
