"""时间处理：库内一律 UTC ISO 字符串；展示/分日按 Asia/Shanghai。"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

LOCAL = ZoneInfo("Asia/Shanghai")


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def to_iso(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=LOCAL)
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def parse_dt(s: str) -> datetime:
    dt = datetime.fromisoformat(s)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=LOCAL)
    try:
        return dt.astimezone(timezone.utc)
    except OverflowError as exc:
        raise ValueError("时间超出可支持范围") from exc


def local_day(date_str: str | None = None) -> date:
    if date_str:
        return datetime.strptime(date_str, "%Y-%m-%d").date()
    return datetime.now(LOCAL).date()


def day_bounds(date_str: str | None = None) -> tuple[str, str, str]:
    """返回 (日期, 当日 00:00 的 UTC ISO, 次日 00:00 的 UTC ISO)。"""
    d = local_day(date_str)
    start = datetime.combine(d, time.min, tzinfo=LOCAL)
    end = start + timedelta(days=1)
    return d.isoformat(), to_iso(start), to_iso(end)
