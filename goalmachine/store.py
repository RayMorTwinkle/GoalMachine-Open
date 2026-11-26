"""Local workspace persistence. Each request owns a short-lived SQLite connection."""

import hashlib
import hmac
import os
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta

SCHEMA = """
CREATE TABLE IF NOT EXISTS owner (id INTEGER PRIMARY KEY CHECK(id=1), salt BLOB, verifier BLOB);
CREATE TABLE IF NOT EXISTS goals (
 id INTEGER PRIMARY KEY, title TEXT NOT NULL, due INTEGER, recurrence TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'active', stage INTEGER NOT NULL DEFAULT -1);
CREATE TABLE IF NOT EXISTS captures (draft TEXT PRIMARY KEY, goal_id INTEGER NOT NULL,
 title TEXT NOT NULL, due INTEGER, recurrence TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS goal_deadlines ON goals(status, due);
CREATE TABLE IF NOT EXISTS preferences (id INTEGER PRIMARY KEY CHECK(id=1), paused INTEGER DEFAULT 0);
INSERT OR IGNORE INTO preferences VALUES(1,0);
CREATE TABLE IF NOT EXISTS notes (id INTEGER PRIMARY KEY CHECK(id=1), body TEXT NOT NULL);
INSERT OR IGNORE INTO notes VALUES(1,'');
CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY, stamp INTEGER NOT NULL, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS messages (id INTEGER PRIMARY KEY, role TEXT NOT NULL, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS calls (id INTEGER PRIMARY KEY, stamp INTEGER, task TEXT, model TEXT,
 elapsed_ms INTEGER, outcome TEXT, prompt TEXT, answer TEXT, usage TEXT);
CREATE TABLE IF NOT EXISTS inbox (id INTEGER PRIMARY KEY, stamp INTEGER NOT NULL, body TEXT NOT NULL,
 delivered INTEGER DEFAULT 0, attempts INTEGER DEFAULT 0, retry_at INTEGER DEFAULT 0);
"""


class InputError(ValueError):
    pass


def field(value, name, limit, empty=False):
    if (
        not isinstance(value, str)
        or (not empty and not value.strip())
        or len(value) > limit
    ):
        raise InputError(f"{name} must be text of at most {limit} characters.")
    return value.strip()


@contextmanager
def database(path):
    con = sqlite3.connect(path, timeout=10)
    con.row_factory = sqlite3.Row
    try:
        with con:
            yield con
    finally:
        con.close()


def initialize(path):
    with database(path) as con:
        con.execute("PRAGMA journal_mode=WAL")
        con.executescript(SCHEMA)


def install_owner(con, password):
    if not isinstance(password, str) or not 10 <= len(password) <= 256:
        raise InputError("Choose a passphrase between 10 and 256 characters.")
    salt = os.urandom(16)
    verifier = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 600000)
    con.execute("INSERT INTO owner VALUES (1, ?, ?)", (salt, verifier))


def verify_owner(con, password):
    owner = con.execute("SELECT * FROM owner WHERE id=1").fetchone()
    if not owner or not isinstance(password, str) or len(password) > 256:
        return False
    candidate = hashlib.pbkdf2_hmac("sha256", password.encode(), owner["salt"], 600000)
    return hmac.compare_digest(candidate, owner["verifier"])


def event(con, now, body):
    con.execute("INSERT INTO events(stamp, body) VALUES(?,?)", (now, body))


def save_goal(con, data, now):
    title = field(data.get("title"), "Goal", 240)
    due = data.get("due")
    if due is not None and (type(due) is not int or not 0 <= due <= 253402214400):
        raise InputError("Choose a valid deadline.")
    recurrence = data.get("recurrence", "once")
    if recurrence not in ("once", "daily", "weekly") or (
        due is None and recurrence != "once"
    ):
        raise InputError(
            "A repeating goal needs a deadline and a daily or weekly interval."
        )
    ident = data.get("id")
    if not con.in_transaction:
        con.execute("BEGIN IMMEDIATE")
    if ident is None:
        draft = data.get("draft_id")
        if draft is not None:
            try:
                draft = str(uuid.UUID(field(draft, "Draft identifier", 36)))
            except ValueError:
                raise InputError("Invalid draft identifier.")
            previous = con.execute(
                "SELECT * FROM captures WHERE draft=?", (draft,)
            ).fetchone()
            if previous:
                if (previous["title"], previous["due"], previous["recurrence"]) != (
                    title,
                    due,
                    recurrence,
                ):
                    raise InputError(
                        "This draft was already saved. Open the goal to edit it."
                    )
                return previous["goal_id"]
        ident = con.execute(
            "INSERT INTO goals(title,due,recurrence) VALUES(?,?,?)",
            (title, due, recurrence),
        ).lastrowid
        if draft:
            con.execute(
                "INSERT INTO captures VALUES(?,?,?,?,?)",
                (draft, ident, title, due, recurrence),
            )
        verb = "Captured"
    else:
        ensure_id(ident)
        current = con.execute("SELECT * FROM goals WHERE id=?", (ident,)).fetchone()
        verify_view(current, data.get("previous"))
        changed = con.execute(
            """UPDATE goals SET title=?, stage=CASE WHEN due IS ? THEN stage ELSE -1 END,
                              due=?,recurrence=? WHERE id=? AND status='active'""",
            (title, due, due, recurrence, ident),
        ).rowcount
        if not changed:
            raise InputError("This goal is no longer active.")
        verb = "Updated"
    event(con, now, f"{verb} · {title}")
    return ident


def ensure_id(ident):
    if type(ident) is not int or not 1 <= ident < 2**63:
        raise InputError("Select an existing goal.")


def verify_view(goal, previous):
    if previous is None:
        return
    columns = ("status", "due", "title", "recurrence")
    if (
        not goal
        or not isinstance(previous, dict)
        or any(previous.get(key) != goal[key] for key in columns)
    ):
        raise InputError(
            "This goal changed. Reload the workspace and review the latest version."
        )


def change_goal(con, ident, action, now, previous=None):
    ensure_id(ident)
    con.execute("BEGIN IMMEDIATE")
    row = con.execute("SELECT * FROM goals WHERE id=?", (ident,)).fetchone()
    verify_view(row, previous)
    if row and (
        (action == "resume" and row["status"] == "paused")
        or (action == "pause" and row["status"] == "active")
    ):
        status = "active" if action == "resume" else "paused"
        con.execute("UPDATE goals SET status=? WHERE id=?", (status, ident))
        event(con, now, f"{action.capitalize()} · {row['title']}")
        return
    if not row or row["status"] != "active" or action not in ("done", "skip", "snooze"):
        raise InputError("This action requires an active goal.")
    if action == "snooze":
        updated_due = max(now, row["due"] or now) + 3600
        con.execute("UPDATE goals SET due=?,stage=-1 WHERE id=?", (updated_due, ident))
    elif row["recurrence"] != "once":
        interval = 1 if row["recurrence"] == "daily" else 7
        previous = datetime.fromtimestamp(row["due"])
        today = datetime.fromtimestamp(now)
        periods = max(1, (today.date() - previous.date()).days // interval)
        upcoming = previous + timedelta(days=periods * interval)
        if upcoming.timestamp() <= now:
            upcoming += timedelta(days=interval)
        con.execute(
            "UPDATE goals SET due=?,stage=-1 WHERE id=?",
            (int(upcoming.timestamp()), ident),
        )
    else:
        con.execute("UPDATE goals SET status=? WHERE id=?", (action, ident))
    verb = {"done": "Completed", "skip": "Skipped", "snooze": "Snoozed"}[action]
    event(con, now, f"{verb} · {row['title']}")


def rows(con, sql, args=()):
    return [dict(row) for row in con.execute(sql, args)]


def snapshot(con):
    # One read transaction presents a consistent snapshot across all panels.
    con.execute("BEGIN")
    return {
        "goals": rows(
            con, "SELECT * FROM goals ORDER BY status!='active',due IS NULL,due,id"
        ),
        "paused": bool(
            con.execute("SELECT paused FROM preferences WHERE id=1").fetchone()[0]
        ),
        "board": con.execute("SELECT body FROM notes WHERE id=1").fetchone()[0],
        "events": rows(con, "SELECT * FROM events ORDER BY id DESC LIMIT 200"),
        "inbox": rows(
            con, "SELECT id,stamp,body FROM inbox ORDER BY id DESC LIMIT 100"
        ),
        "messages": rows(
            con,
            "SELECT role,body FROM (SELECT * FROM messages ORDER BY id DESC LIMIT 40) ORDER BY id",
        ),
        "calls": rows(
            con,
            "SELECT id,stamp,task,model,elapsed_ms,outcome,usage FROM calls ORDER BY id DESC LIMIT 50",
        ),
    }
