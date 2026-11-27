"""SQLite 连接与迁移。迁移文件放 migrations/*.sql，按文件名排序执行一次。"""
from __future__ import annotations

import sqlite3
import re
from pathlib import Path

from .timeutil import now_utc, to_iso



def _statements(script: str):
    """Use SQLite's parser for boundaries (including quoted semicolons and triggers)."""
    pending = ""
    for char in script:
        pending += char
        if char == ";" and sqlite3.complete_statement(pending):
            yield pending
            pending = ""
    if pending.strip():
        yield pending


def _transaction_wrapper(statement: str) -> bool:
    plain = re.sub(r"--[^\n]*|/\*.*?\*/", "", statement, flags=re.S).strip().rstrip(";").strip().upper()
    return plain in {"BEGIN", "BEGIN TRANSACTION", "COMMIT", "END"}


def open_database(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    # check_same_thread=False 是必须的：FastAPI 对「同步生成器依赖」的进入/退出
    # 会跑在不同的线程池线程里，get_conn 建连接与 conn.close() 因此可能不在同一线程。
    # 每个请求各有自己的连接、顺序使用，不存在并发共享。
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def apply_migrations(conn: sqlite3.Connection, directory: Path, *, versions: set[str] | None = None) -> list[str]:
    if conn.in_transaction:
        raise RuntimeError("迁移需要独立连接，不能提交调用方尚未完成的事务")
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations ("
        " version TEXT PRIMARY KEY, applied_at TEXT NOT NULL)"
    )
    done: list[str] = []
    for f in sorted(directory.glob("*.sql")):
        if versions is not None and f.name not in versions:
            continue
        try:
            conn.execute("BEGIN IMMEDIATE")
            if conn.execute("SELECT 1 FROM schema_migrations WHERE version=?", (f.name,)).fetchone():
                conn.commit()
                continue
            # executescript commits a pending transaction before running. Execute each
            # statement ourselves and own the transaction, including the version row.
            for statement in _statements(f.read_text(encoding="utf-8")):
                if not _transaction_wrapper(statement):
                    conn.execute(statement)
            conn.execute(
                "INSERT INTO schema_migrations (version, applied_at) VALUES (?, ?)",
                (f.name, to_iso(now_utc())))
            conn.commit()
        except Exception as exc:
            conn.rollback()
            raise RuntimeError(
                f"迁移 {f.name} 失败，本次迁移事务已回滚（不影响此前已提交的迁移）: {exc}"
            ) from exc
        done.append(f.name)
    return done
