"""Small, deterministic Chinese capture grammar. Unknown dates require clarification."""
import re
from datetime import date, datetime, time, timedelta

from ..recurrence import WEEKDAYS
from ..schemas import Recurrence
from ..timeutil import LOCAL
from .capture import Proposal

DAY = re.compile(r'今天|明天|后天|\d{4}-\d{2}-\d{2}')
CLOCK = re.compile(r'(?<!\d)(\d{1,2})[:：](\d{2})(?!\d)')
REPEAT = re.compile(r'每天|每周([一二三四五六日天](?:[、,，和]?[一二三四五六日天])*)')
GROUP = re.compile(r'(?:^|\s)#([^\s#]{1,80})(?=\s|$)')
PRIORITY = re.compile(r'优先级[高中低]|高优先级|中优先级|低优先级|紧急')
WEEKDAY_CODES = dict(zip("一二三四五六日", WEEKDAYS, strict=True))
OFFSETS = {"今天": 0, "明天": 1, "后天": 2}
UNPARSED_TIME = re.compile(
    r'下周|下月|每周|周末|星期[一二三四五六日天]|周[一二三四五六日天]|(?:\d+|[一二三四五六七八九十两]+)点'
    r'|\d+月\d+日|[上下]午|晚上|早上|\d[:：]\d'
)


def parse_offline(text: str, now: datetime | None = None) -> Proposal:
    now = now or datetime.now(LOCAL)
    today = now.astimezone(LOCAL).date() if now.tzinfo else now.date()
    body = text.strip()
    if not body or len(body) > 1000:
        raise ValueError("速记需要 1 至 1000 个字符")
    group = GROUP.search(body)
    body = GROUP.sub(" ", body)
    priority = PRIORITY.search(body)
    priority_value = 0
    if priority:
        marker = priority[0]
        if "高" in marker or marker == "紧急":
            priority_value = 2
        elif "中" in marker:
            priority_value = 1
    body = PRIORITY.sub(" ", body).strip()
    dates, clocks, repeats = DAY.findall(body), CLOCK.findall(body), list(REPEAT.finditer(body))
    deadline = bool(re.search(r'截止|截至|前提交|前完成', body))
    fields = dict(raw_text=text, goal_title=group[1] if group else None, priority=priority_value)
    unclear = "请写明一个日期和时间，例如「明天 18:00」，或「每周一三 09:30」。"
    title = DAY.sub("", CLOCK.sub("", REPEAT.sub("", body)))
    title = re.sub(r'截至|截止|前(?=提交|完成)|^提醒我', '', title.strip()).strip(" ，,：:")
    if (len(dates) + len(repeats) > 1 or len(clocks) > 1 or (deadline and repeats) or
            UNPARSED_TIME.search(title)):
        return Proposal(title=text.strip()[:500], clarify=unclear, **fields)
    if len(title) > 500:
        return Proposal(title=title[:500], clarify="请将事项标题缩短至 500 字以内", **fields)
    if not title:
        return Proposal(title="待补充事项", clarify="要提醒你做什么？", **fields)
    try:
        clock = time(*map(int, clocks[0])) if clocks else time(23, 59) if deadline else time(20)
        if repeats:
            days = repeats[0][1]
            recurrence = Recurrence(freq="weekly" if days else "daily", time=clock.strftime("%H:%M"),
                                    byday=[WEEKDAY_CODES[d] for d in dict.fromkeys(days.replace("天", "日")) if d in WEEKDAY_CODES]
                                    if days else None)
            return Proposal(title=title, recurrence=recurrence, **fields)
        if dates or clocks or deadline:
            if not dates and not clocks:
                raise ValueError()
            day = today
            if dates:
                day = today + timedelta(days=OFFSETS[dates[0]]) if dates[0] in OFFSETS else date.fromisoformat(dates[0])
            stamp = datetime.combine(day, clock, LOCAL).isoformat()
            fields["due_at" if deadline else "planned_at"] = stamp
    except (ValueError, OverflowError):
        return Proposal(title=title[:500], clarify=unclear, **fields)
    return Proposal(title=title, **fields)
