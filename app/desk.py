"""Loopback-only desk with synthetic seed data and a durable, offline reminder inbox."""
import argparse
import asyncio
import logging
import sqlite3
import subprocess
from contextlib import asynccontextmanager, closing
from datetime import timedelta
from pathlib import Path

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.staticfiles import StaticFiles

from .api_errors import install_handlers
from .planning_routes import planning_router
from .sqlite_store import apply_migrations, open_database
from .desk_api import desk_router
from .planning.coalescer import coalesce
from .planning.reminders import DEFAULT_LEADS, expand_recurring
from .planning.repository import CANDIDATE, ELIGIBLE
from .timeutil import LOCAL, now_utc, to_iso

WEB = Path(__file__).resolve().parents[1] / "webapp"
VERSIONS = {"001_init.sql", "002_reminder_text.sql", "010_failure_tracking.sql",
            "014_sending_indexes.sql", "015_reminder_delivery.sql", "016_rolling_coverage.sql", "017_capture_receipt.sql"}


def initialize(path: Path):
    with closing(open_database(path)) as conn:
        apply_migrations(conn, WEB.parent / "migrations", versions=VERSIONS)
        now = now_utc().astimezone(LOCAL).replace(second=0, microsecond=0)
        # Seed in one transaction, including its completion marker.
        with conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("CREATE TABLE IF NOT EXISTS desk_seed (version INTEGER PRIMARY KEY)")
            if conn.execute("SELECT 1 FROM desk_seed").fetchone():
                return
            from .planning.goals import insert_goal
            from .planning.tasks import insert_task
            from .schemas import TaskCreate
            launch = insert_goal(conn, "发布个人作品集")
            reading = insert_goal(conn, "建立阅读习惯")
            for gid, title, priority, when in [
                (launch, "整理项目案例", 2, now + timedelta(minutes=45)),
                (launch, "校对首页文案", 1, now + timedelta(minutes=45)),
                (reading, "摘录本章的三个观点", 1, now.replace(hour=9, minute=30)),
                (reading, "列出下一本书的阅读问题", 0, None),
                (launch, "检查移动端排版", 0, now + timedelta(days=1)),
            ]:
                insert_task(conn, TaskCreate(goal_id=gid, title=title, priority=priority,
                                             planned_at=to_iso(when) if when else None))
            conn.execute("INSERT INTO desk_seed VALUES(1)")


def deliver_local(path: Path, now):
    stamp = to_iso(now)
    with closing(open_database(path)) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        expand_recurring(conn, now=now)
        rows = conn.execute(CANDIDATE + ELIGIBLE +
                            " AND (t.mute_until IS NULL OR t.mute_until<=?) AND r.fire_at<=?", (stamp, stamp)).fetchall()
        batch = coalesce(rows)
        if not batch.items:
            return
        conn.executemany("UPDATE reminder SET status='merged',merged_into=? WHERE id=?", batch.merged)
        conv = conn.execute("SELECT id FROM conversation ORDER BY id LIMIT 1").fetchone()
        cid = conv[0] if conv else conn.execute(
            "INSERT INTO conversation(title,created_at) VALUES('本地工作台',?)", (stamp,)).lastrowid
        content = " · ".join(r["title"] for r in batch.items)
        message = conn.execute("INSERT INTO message(conversation_id,role,channel,kind,content,created_at)"
                               " VALUES(?,'assistant','web','reminder',?,?)", (cid, content, stamp))
        conn.executemany("UPDATE reminder SET status='sent',channel='web',sent_at=?,web_message_id=?,"
                         "rendered_text=?,merged_count=? WHERE id=?",
                         [(stamp, message.lastrowid, content, len(batch.items), r["id"]) for r in batch.items])


def create_desk(path: Path, assets: Path | None = None):
    initialize(path)

    async def worker():
        while True:
            try:
                await asyncio.to_thread(deliver_local, path, now_utc())
            except sqlite3.OperationalError:
                logging.getLogger(__name__).exception("Local reminder tick failed")
            await asyncio.sleep(5)

    @asynccontextmanager
    async def lifespan(_):
        task = asyncio.create_task(worker())
        try:
            yield
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    app = FastAPI(title="GoalMachine Desk", lifespan=lifespan)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "[::1]"])

    @app.middleware("http")
    async def same_origin_writes(request: Request, call_next):
        origin = request.headers.get("origin")
        if request.method not in {"GET", "HEAD", "OPTIONS"} and (
            request.headers.get("sec-fetch-site") == "cross-site"
            or (origin and origin != str(request.base_url).rstrip("/"))
        ):
            return JSONResponse({"detail": "仅允许本机同源操作"}, status_code=403)
        return await call_next(request)

    def connection():
        with closing(open_database(path)) as conn:
            yield conn

    install_handlers(app)

    def leads_of(_):
        return DEFAULT_LEADS

    app.include_router(desk_router(connection, leads_of, demo=True))
    app.include_router(planning_router(connection, leads_of))
    if assets:
        @app.get("/", include_in_schema=False)
        def index():
            return FileResponse(assets / "desk.html")

        app.mount("/assets", StaticFiles(directory=assets / "assets"))
    return app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--data-dir", type=Path, default=Path("data/desk"))
    args = parser.parse_args()
    if not (WEB / "node_modules/.bin/vite").exists():
        subprocess.run(["npm", "ci", "--no-audit", "--no-fund"], cwd=WEB, check=True)
    subprocess.run(["npm", "run", "build:desk"], cwd=WEB, check=True)
    uvicorn.run(create_desk(args.data_dir / "desk.sqlite3", WEB / "dist-desk"),
                host="127.0.0.1", port=args.port)


if __name__ == "__main__":
    main()
