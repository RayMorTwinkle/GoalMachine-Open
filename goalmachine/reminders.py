"""A reminder is durable in the inbox before optional adapter delivery."""

import importlib
from typing import Protocol
from .store import database

STAGES = ((-600, "In 10 minutes"), (0, "Due"), (900, "Overdue"))


class NotificationAdapter(Protocol):
    def deliver(self, delivery_id: str, text: str) -> None:
        """Return on success. Raise to retry. Use delivery_id for deduplication."""


def load_adapter(spec):
    if not spec:
        return None
    module, _, name = spec.partition(":")
    if not module or not name:
        raise ValueError("Use --adapter package.module:ClassName.")
    adapter = getattr(importlib.import_module(module), name)()
    if not callable(getattr(adapter, "deliver", None)):
        raise ValueError("Adapter must implement deliver(delivery_id, text).")
    return adapter


def schedule(con, now, has_adapter):
    # Serializing selection and stage updates also protects simultaneous ticks.
    con.execute("BEGIN IMMEDIATE")
    if con.execute("SELECT paused FROM preferences WHERE id=1").fetchone()[0]:
        return
    grouped = {}
    candidates = con.execute(
        """SELECT id,title,due,stage FROM goals WHERE status='active'
                                AND due<=? AND stage<2 ORDER BY due,id""",
        (now + 600,),
    )
    for goal in candidates:
        stage = max(
            i for i, (offset, _) in enumerate(STAGES) if goal["due"] + offset <= now
        )
        if stage <= goal["stage"]:
            continue
        offset, label = STAGES[stage]
        minute = (goal["due"] + offset) // 60
        grouped.setdefault(minute, []).append(f"{label} · {goal['title']}")
        con.execute("UPDATE goals SET stage=? WHERE id=?", (stage, goal["id"]))
    for lines in grouped.values():
        con.execute(
            "INSERT INTO inbox(stamp,body,delivered) VALUES(?,?,?)",
            (now, "\n".join(lines), int(not has_adapter)),
        )


def tick(path, adapter, now):
    with database(path) as con:
        schedule(con, now, adapter is not None)
    if adapter is None:
        return
    with database(path) as con:
        if con.execute("SELECT paused FROM preferences WHERE id=1").fetchone()[0]:
            return
        pending = con.execute(
            """SELECT id,body,attempts FROM inbox WHERE delivered=0 AND retry_at<=?
                                 ORDER BY id LIMIT 20""",
            (now,),
        ).fetchall()
    for message in pending:
        try:
            adapter.deliver(str(message["id"]), message["body"])
        except Exception:
            delay = min(3600, 15 * 2 ** min(message["attempts"], 8))
            with database(path) as con:
                con.execute(
                    "UPDATE inbox SET attempts=attempts+1,retry_at=? WHERE id=?",
                    (now + delay, message["id"]),
                )
        else:
            with database(path) as con:
                con.execute("UPDATE inbox SET delivered=1 WHERE id=?", (message["id"],))
