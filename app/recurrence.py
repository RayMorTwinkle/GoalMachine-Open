"""重复规则：结构化 JSON → 未来若干次 Occurrence（M2 子集：daily / weekly）。"""
from __future__ import annotations

from datetime import datetime, time, timedelta

from .timeutil import LOCAL

WEEKDAYS = {"MO": 0, "TU": 1, "WE": 2, "TH": 3, "FR": 4, "SA": 5, "SU": 6}
DEFAULT_HORIZON_DAYS = 30
MAX_HORIZON_DAYS = 3650


def _parse_time(value: object) -> tuple[int, int]:
    parts = str(value).split(":")
    if len(parts) != 2:
        raise ValueError("recurrence.time 必须是 HH:MM")
    try:
        hh, mm = int(parts[0]), int(parts[1])
    except ValueError as exc:
        raise ValueError("recurrence.time 必须是 HH:MM") from exc
    if not (0 <= hh < 24 and 0 <= mm < 60):
        raise ValueError("recurrence.time 必须是合法的 HH:MM")
    return hh, mm


def next_occurrences(rec: dict, now: datetime | None = None) -> list[datetime]:
    """返回从现在起、按规则命中的未来时刻（本地时区），最多 horizon_days 天。"""
    freq = rec.get("freq", "daily")
    if freq not in ("daily", "weekly"):
        raise ValueError(f"未知重复频率: {freq}")
    hh, mm = _parse_time(rec.get("time", "20:00"))
    horizon = int(rec.get("horizon_days", DEFAULT_HORIZON_DAYS))
    if horizon < 1 or horizon > MAX_HORIZON_DAYS:
        raise ValueError(f"horizon_days 必须在 1..{MAX_HORIZON_DAYS}")
    now = now or datetime.now(LOCAL)
    # The scheduler supplies UTC. The horizon counts *local calendar days*.
    now = now.replace(tzinfo=LOCAL) if now.tzinfo is None else now.astimezone(LOCAL)
    today = now.date()
    byday = {WEEKDAYS[b] for b in (rec.get("byday") or ["MO"]) if b in WEEKDAYS}
    if freq == "weekly" and not byday:
        raise ValueError("weekly 需要至少一个合法 byday（MO..SU）")

    out: list[datetime] = []
    for i in range(horizon):
        d = today + timedelta(days=i)
        dt = datetime.combine(d, time(hh, mm), tzinfo=LOCAL)
        if dt <= now:
            continue
        if freq == "weekly" and d.weekday() not in byday:
            continue
        out.append(dt)
    return out
