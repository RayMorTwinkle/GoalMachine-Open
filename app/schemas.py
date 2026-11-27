"""请求/响应模型。"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class PlanningInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)


class Recurrence(PlanningInput):
    freq: Literal["daily", "weekly"]
    time: str = "20:00"
    byday: list[Literal["MO", "TU", "WE", "TH", "FR", "SA", "SU"]] | None = None
    horizon_days: int = Field(default=30, ge=1, le=3650)

    @field_validator("time")
    @classmethod
    def _check_time(cls, v: str) -> str:
        parts = str(v).split(":")
        if len(parts) != 2:
            raise ValueError("time 必须是 HH:MM")
        try:
            hh, mm = int(parts[0]), int(parts[1])
        except ValueError:
            raise ValueError("time 必须是 HH:MM") from None
        if not (0 <= hh < 24 and 0 <= mm < 60):
            raise ValueError("time 必须是合法的 HH:MM")
        return f"{hh:02d}:{mm:02d}"

    @field_validator("byday")
    @classmethod
    def _check_byday(cls, v: list | None) -> list | None:
        # 显式传 byday 时不能为空数组（空数组 = 零实例任务）
        if v is not None and not v:
            raise ValueError("byday 不能为空数组")
        return v


class TaskCreate(PlanningInput):
    title: str = Field(min_length=1, max_length=500)
    note: str | None = None
    planned_at: str | None = Field(default=None, description="ISO8601，无时区按 Asia/Shanghai")
    due_at: str | None = None
    goal_id: int | None = None
    priority: int = 0
    recurrence: Recurrence | None = None


class ParseIn(PlanningInput):
    mode: Literal["model", "offline", "auto"] = "model"
    text: str = Field(min_length=1, max_length=1000)


class PersonaIn(BaseModel):
    content_md: str = Field(min_length=1, max_length=50000)
    note: str | None = None


class MemIn(BaseModel):
    content: str = Field(min_length=1, max_length=2000)


class MemPatchIn(BaseModel):
    content: str = Field(min_length=1, max_length=2000)


class ChatIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


class GoalStatusIn(PlanningInput):
    status: Literal["active", "paused", "done", "archived", "deleted"]


class SettingsIn(BaseModel):
    values: dict[str, Any] = Field(description="要保存的设置项：key → value")


class SettingsResetIn(BaseModel):
    keys: list[str] | None = Field(default=None, description="要恢复默认的 key；空表示全部")


class ChannelTestIn(BaseModel):
    channel: Literal["feishu", "qq"]
    text: str | None = Field(default=None, max_length=500)


class DiaryIn(BaseModel):
    content_md: str = Field(min_length=1)
    status: Literal["draft", "approved"] = "approved"


class DiaryGenerateIn(BaseModel):
    day: str | None = None


class MessageIn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=8000)
    channel: str | None = None


class GoalCreate(PlanningInput):
    title: str = Field(min_length=1, max_length=300)
    motivation: str | None = None
    horizon_days: int | None = Field(None, ge=1, le=3650)


class ReportGenerateIn(BaseModel):
    days: int = 7


class TaskUpdate(PlanningInput):
    title: str | None = Field(default=None, min_length=1, max_length=500)
    note: str | None = None
    planned_at: str | None = None
    due_at: str | None = None
    priority: int | None = None
    status: Literal["active", "archived"] | None = None
    recurrence: Recurrence | None = None
    goal_id: int | None = None
    clear: list[Literal["planned_at", "due_at", "recurrence", "goal_id", "note"]] | None = None


class MuteRequest(PlanningInput):
    until: str | None = Field(default=None, description="ISO8601 静默截止时刻")
    preset: Literal["today", "3d", "1d"] | None = None


class OccurrenceAction(PlanningInput):
    action: Literal["complete", "skip", "snooze", "pin", "unpin"]
    snooze_to: str | None = Field(default=None, description="snooze 时显式指定新时间")
    preset: Literal["1h", "1d", "1w"] | None = Field(default=None, description="snooze 快捷档")
