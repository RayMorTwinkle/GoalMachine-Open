"""Shared task, occurrence and goal HTTP endpoints."""
import sqlite3
from fastapi import APIRouter, Depends, HTTPException, Query
from .planning import goals, tasks, views
from .schemas import GoalCreate, GoalStatusIn, TaskCreate, TaskUpdate, MuteRequest, OccurrenceAction
from .timeutil import day_bounds, now_utc, parse_dt, to_iso


def planning_router(get_conn, leads_of):
    router = APIRouter()

    @router.get("/v1/today")
    def today(date: str | None = None, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
        return {"ok": True, **views.today_view(conn, date)}

    @router.post("/v1/tasks", status_code=201)
    def create_task(payload: TaskCreate, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
        return {"ok": True, "task": tasks.create_task(conn, payload, leads=leads_of(conn))}

    @router.get("/v1/tasks")
    def list_tasks(status: str = Query(default="active"), conn: sqlite3.Connection = Depends(get_conn)) -> dict:
        return {"ok": True, "tasks": tasks.list_tasks(conn, status)}

    @router.get("/v1/tasks/{task_id}")
    def get_task(task_id: int, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
        task = tasks.get_task(conn, task_id)
        if task is None:
            raise HTTPException(status_code=404, detail="task not found")
        return {"ok": True, "task": task}

    @router.patch("/v1/tasks/{task_id}")
    def update_task(task_id: int, payload: TaskUpdate, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
        task = tasks.update_task(conn, task_id, payload, leads=leads_of(conn))
        if task is None:
            raise HTTPException(status_code=404, detail="task not found")
        return {"ok": True, "task": task}

    @router.post("/v1/tasks/{task_id}/archive")
    def archive_task(task_id: int, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
        task = tasks.set_task_status(conn, task_id, "archived")
        if task is None:
            raise HTTPException(status_code=404, detail="task not found")
        return {"ok": True, "task": task}

    @router.delete("/v1/tasks/{task_id}")
    def delete_task(task_id: int, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
        task = tasks.set_task_status(conn, task_id, "deleted")
        if task is None:
            raise HTTPException(status_code=404, detail="task not found")
        return {"ok": True, "task": task}

    @router.post("/v1/tasks/{task_id}/mute")
    def mute_task(task_id: int, payload: MuteRequest, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
        if payload.until:
            until = to_iso(parse_dt(payload.until))
        elif payload.preset == "today":
            _, _, end = day_bounds()
            until = end
        elif payload.preset in tasks.MUTE_PRESETS:
            until = to_iso(now_utc() + tasks.MUTE_PRESETS[payload.preset])  # type: ignore[operator]
        else:
            raise HTTPException(status_code=400, detail="mute 需要 until 或 preset")
        task = tasks.mute_task(conn, task_id, until)
        if task is None:
            raise HTTPException(status_code=404, detail="task not found")
        return {"ok": True, "task": task}

    @router.post("/v1/occurrences/{occ_id}/actions")
    def occurrence_action(occ_id: int, payload: OccurrenceAction, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
        try:
            occ = tasks.occurrence_action(conn, occ_id, payload, leads=leads_of(conn))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if occ is None:
            raise HTTPException(status_code=404, detail="occurrence not found")
        return {"ok": True, "occurrence": occ}

    @router.post("/v1/goals", status_code=201)
    def create_goal(payload: GoalCreate, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
        gid = goals.create_goal(conn, payload.title, payload.motivation, payload.horizon_days)
        return {"ok": True, "goal_id": gid, **goals.goal_progress(conn, gid)}

    @router.get("/v1/goals")
    def list_goals(include_archived: bool = False, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
        return {"ok": True, "goals": goals.list_goals(conn, include_archived)}

    @router.get("/v1/goals/{goal_id}")
    def get_goal(goal_id: int, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
        goal = goals.goal_detail(conn, goal_id)
        if goal is None:
            raise HTTPException(status_code=404, detail="goal not found")
        return {"ok": True, "goal": goal}

    @router.post("/v1/goals/{goal_id}/status")
    def set_goal_status(goal_id: int, payload: GoalStatusIn,
                        conn: sqlite3.Connection = Depends(get_conn)) -> dict:
        if not goals.change_goal_status(conn, goal_id, payload.status, payload.status):
            raise HTTPException(status_code=404, detail="goal not found")
        return {"ok": True, "status": payload.status}

    @router.post("/v1/goals/{goal_id}/archive")
    def archive_goal(goal_id: int, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
        if not goals.change_goal_status(conn, goal_id, "archived", "archive"):
            raise HTTPException(status_code=404, detail="goal not found")
        return {"ok": True}

    return router
