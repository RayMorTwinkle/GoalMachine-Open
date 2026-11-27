from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.desk import create_desk, deliver_local, initialize
from app.planning.capture import Proposal, commit_capture
from app.planning.entries import extract_c2c, extract_text
from app.planning.offline import parse_offline
from app.planning.repository import collision_preview, desk_snapshot
from app.recurrence import next_occurrences
from app.sqlite_store import open_database
from app.timeutil import LOCAL, to_iso


@pytest.fixture
def desk(tmp_path):
    path = tmp_path / "desk.sqlite3"
    # Drive ticks explicitly for deterministic delivery and replay assertions.
    with closing_client(create_desk(path)) as client:
        yield client, path


def closing_client(app):
    return closing(TestClient(app, base_url="http://localhost"))


def test_offline_crosses_local_year_boundary():
    now = datetime.fromisoformat("2026-12-31T15:59:00+00:00")
    draft = parse_offline("明天 18:00 截止 提交作品集 #个人成长 高优先级", now)
    assert (draft.title, draft.goal_title, draft.priority) == ("提交作品集", "个人成长", 2)
    assert draft.due_at == "2027-01-01T10:00:00+00:00"
    assert draft.planned_at is None


@pytest.mark.parametrize("text", ["明天后天 讨论", "2026-02-30 复盘", "明天 26:00 写作",
                                  "每周 复盘", "下周四 开会", "每周一 08:00 截止 交稿", "明天 09:00"])
def test_unclear_drafts_cannot_create_tasks(desk, text):
    client, _ = desk
    draft = client.post("/v1/desk/preview", json={"text": text}).json()
    assert draft["clarify"]
    result = client.post("/v1/desk/capture", json={"proposal": draft, "request_id": "note"})
    assert result.status_code == 422
    assert len(client.get("/v1/desk").json()["tasks"]) == 5


@pytest.mark.parametrize(("text", "days"), [
    ("每周一三 00:05 读书", ["2027-01-04", "2027-01-06"]),
    ("每天 00:05 读书", ["2027-01-01", "2027-01-02"]),
])
def test_calendar_recurrence_from_utc(text, days):
    now = datetime.fromisoformat("2026-12-31T16:00:00+00:00")
    draft = parse_offline(text, now)
    result = next_occurrences(draft.recurrence.model_dump(), now)
    assert [dt.date().isoformat() for dt in result[:2]] == days
    assert all((dt.hour, dt.minute) == (0, 5) for dt in result)


def test_gateway_replays_share_goals_and_deduplicate_per_source(desk):
    client, path = desk
    text = "明天 18:00 读书 #阅读"
    feishu = extract_text(SimpleNamespace(content='{"text":"@_user 明天 18:00 读书 #阅读"}'))
    qq = extract_c2c({"t": "C2C_MESSAGE_CREATE", "d": {
        "id": "one", "author": {"user_openid": "demo"}, "content": text}})
    events = [
        {"source": "web", "request_id": "one", "text": text},
        {"source": "feishu", "message": {"message_id": "one", "text": feishu}},
        {"source": "qq", "message_id": qq["msg_id"], "content": qq["content"]},
    ]
    assert feishu == qq["content"] == text
    for event in events:
        first = client.post("/v1/desk/replay", json=event).json()
        assert first["replayed"] is False
        assert client.post("/v1/desk/replay", json=event).json() == {**first, "replayed": True}
    conflict = client.post("/v1/desk/replay", json={**events[0], "text": "别的事项"})
    assert conflict.status_code == 409
    assert client.post("/v1/desk/replay", json={**events[-1], "extra": True}).status_code == 422
    with closing(open_database(path)) as conn:
        assert conn.execute("SELECT COUNT(*) FROM goal WHERE title='阅读'").fetchone()[0] == 1
        assert {r[0] for r in conn.execute("SELECT channel FROM event WHERE entity_id IN "
                "(SELECT id FROM task WHERE title='读书') AND entity_type='task'")} == {"web", "feishu", "qq"}


def test_simultaneous_capture_and_restart(desk):
    _, path = desk
    def save(_):
        with closing(open_database(path)) as conn:
            return commit_capture(conn, Proposal(title="并发提交", goal_title="同步"), request_id="retry")
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(save, range(4)))
    assert sum(not r["replayed"] for r in results) == 1
    assert len({r["task"]["id"] for r in results}) == 1
    initialize(path)
    with closing_client(create_desk(path)) as client:
        state = client.get("/v1/desk").json()
        assert len(state["tasks"]) == 6 and len(state["goals"]) == 3
        occurrence = next(t["occurrence_id"] for t in state["tasks"] if t["title"] == "并发提交")
        assert client.post(f"/v1/desk/complete/{occurrence}").json()["status"] == "done"
        assert client.post(f"/v1/desk/complete/{occurrence}").status_code == 409


def test_preview_matches_delivery_and_concurrent_retry(desk):
    _, path = desk
    now = datetime(2030, 1, 7, 0, 0, tzinfo=LOCAL)
    with closing(open_database(path)) as conn:
        conn.execute("UPDATE reminder SET status='suppressed'")
        conn.commit()
        for title, seconds in [("甲", 0), ("乙", 0), ("丙", 25)]:
            stamp = to_iso(now + timedelta(minutes=20, seconds=seconds))
            commit_capture(conn, Proposal(title=title, planned_at=stamp))
        state = desk_snapshot(conn, now)
        batch = state["collision"]
        assert batch["at"] == to_iso(now)
        assert [r["title"] for r in batch["items"]] == ["甲", "乙"]
        assert len(batch["before"]) == 2 and batch["folded"] == 0
        assert [t["title"] for t in state["timeline"]] == ["甲", "乙", "丙"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda _: deliver_local(path, now), range(2)))
    with closing(open_database(path)) as conn:
        messages = conn.execute("SELECT content FROM message WHERE kind='reminder'").fetchall()
        assert [r[0] for r in messages] == ["甲 · 乙"]
        assert conn.execute("SELECT COUNT(DISTINCT web_message_id) FROM reminder WHERE status='sent'").fetchone()[0] == 1
        assert collision_preview(conn, to_iso(now), to_iso(now + timedelta(minutes=1))) is None
    deliver_local(path, now + timedelta(minutes=20, seconds=25))
    with closing(open_database(path)) as conn:
        assert conn.execute("SELECT COUNT(*) FROM reminder WHERE status='merged' AND merged_into IS NOT NULL").fetchone()[0] == 4
        assert conn.execute("SELECT COUNT(*) FROM message").fetchone()[0] == 2


def test_routes_validate_and_rollback_failed_capture(desk):
    client, path = desk
    assert client.post("/v1/tasks", json={"title": "    "}).status_code == 422
    payload = {"title": "回滚", "goal_title": "失败的目标", "planned_at": "0001-01-01T00:00:00Z"}
    assert client.post("/v1/desk/capture", json={"proposal": payload, "request_id": "bad"}).status_code == 422
    with closing(open_database(path)) as conn:
        assert not conn.execute("SELECT 1 FROM goal WHERE title='失败的目标'").fetchone()
        assert not conn.execute("SELECT 1 FROM capture_receipt WHERE request_id='bad'").fetchone()
    gid = client.post("/v1/goals", json={"title": "研究"}).json()["goal_id"]
    result = client.post("/v1/tasks", json={"goal_id": gid, "title": "整理笔记"})
    assert result.status_code == 201
    assert client.get(f"/v1/goals/{gid}").json()["goal"]["tasks"][0]["title"] == "整理笔记"
    assert client.post(f"/v1/goals/{gid}/archive", headers={"Origin": "https://example.org"}).status_code == 403
    assert client.post(f"/v1/goals/{gid}/archive").status_code == 200
    assert gid not in [g["id"] for g in client.get("/v1/desk").json()["goals"]]
    assert client.post("/v1/goals/99999/archive").status_code == 404


def test_capture_preserves_title_and_named_goal():
    draft = parse_offline("每周一、三、五 09:00 前往图书馆 #紧急事项")
    assert draft.title == "前往图书馆"
    assert draft.goal_title == "紧急事项" and draft.priority == 0
    assert draft.recurrence.byday == ["MO", "WE", "FR"]
    assert parse_offline("明天 12:3 开会").clarify


def test_latest_stage_wins_even_if_storage_order_changes():
    from app.planning.coalescer import coalesce

    rows = [
        {"id": 3, "occurrence_id": 1, "kind": "minus5", "fire_at": "10:25"},
        {"id": 2, "occurrence_id": 1, "kind": "at_time", "fire_at": "10:30"},
        {"id": 1, "occurrence_id": 1, "kind": "at_due", "fire_at": "10:30"},
        {"id": 4, "occurrence_id": 2, "kind": "at_time", "fire_at": "10:30"},
    ]
    for order in (rows, reversed(rows)):
        result = coalesce(order)
        assert [row["id"] for row in result.items] == [1, 4]
        assert result.merged == [(1, 3), (1, 2)]


def test_upgrade_preserves_data_and_failed_migration_can_retry(tmp_path):
    from app.desk import VERSIONS, WEB
    from app.sqlite_store import apply_migrations

    path = tmp_path / "older.sqlite3"
    with closing(open_database(path)) as conn:
        apply_migrations(conn, WEB.parent / "migrations", versions=VERSIONS - {"017_capture_receipt.sql"})
        task_id = commit_capture(conn, Proposal(title="旧版数据"))["task"]["id"]
        assert apply_migrations(conn, WEB.parent / "migrations", versions=VERSIONS) == ["017_capture_receipt.sql"]
        assert not apply_migrations(conn, WEB.parent / "migrations", versions=VERSIONS)
        assert conn.execute("SELECT title FROM task WHERE id=?", (task_id,)).fetchone()[0] == "旧版数据"
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        migration = tmp_path / "018_fixture.sql"
        migration.write_text("BEGIN; CREATE TABLE fixture (note TEXT); INSERT INTO missing VALUES(1); COMMIT;")
        with pytest.raises(RuntimeError, match="018_fixture"):
            apply_migrations(conn, tmp_path)
        assert not conn.execute("SELECT 1 FROM sqlite_master WHERE name='fixture'").fetchone()
        migration.write_text("BEGIN; CREATE TABLE fixture (note TEXT); INSERT INTO fixture VALUES('a;b'); COMMIT;")
        assert apply_migrations(conn, tmp_path) == [migration.name]
        assert conn.execute("SELECT note FROM fixture").fetchone()[0] == "a;b"


def test_task_update_rolls_back_before_connection_reuse(desk):
    from app.planning.tasks import update_task
    from app.schemas import TaskUpdate

    _, path = desk
    with closing(open_database(path)) as conn:
        task = commit_capture(conn, Proposal(title="原计划", due_at="2030-01-01T10:00:00Z"))["task"]
        with pytest.raises(ValueError):
            update_task(conn, task["id"], TaskUpdate(title="部分更改", due_at="0001-01-01T00:00:00Z"))
        commit_capture(conn, Proposal(title="后续操作"))
        stored = conn.execute("SELECT title,due_at FROM task WHERE id=?", (task["id"],)).fetchone()
        assert tuple(stored) == ("原计划", task["due_at"])
        rows = conn.execute("SELECT status FROM reminder WHERE occurrence_id=?",
                            (task["occurrences"][0]["id"],)).fetchall()
        assert [r[0] for r in rows] == ["pending"] * 3
