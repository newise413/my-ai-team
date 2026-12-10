"""A tiny 5-field cron parser for routines.

Supports ``*``, ``a``, ``a-b``, ``a-b/n``, ``*/n`` and comma lists for
minute/hour/day-of-month/month/day-of-week. Day-of-week 0 and 7 are Sunday.
When both day-of-month and day-of-week are restricted, the standard cron OR
rule applies.

No external dependency, so the worker and the tests run anywhere Python does.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import List, Optional, Sequence

FIELDS = (
    ("minute", 0, 59),
    ("hour", 0, 23),
    ("day", 1, 31),
    ("month", 1, 12),
    ("weekday", 0, 7),
)
MAX_MINUTES = 60 * 24 * 400


def _parse_field(text: str, low: int, high: int) -> Optional[List[int]]:
    text = (text or "").strip()
    if not text:
        return None
    values = set()
    for part in text.split(","):
        part = part.strip()
        if not part:
            return None
        step = 1
        if "/" in part:
            part, step_text = part.split("/", 1)
            if not step_text.isdigit() or int(step_text) <= 0:
                return None
            step = int(step_text)
        if part == "*":
            start, end = low, high
        elif "-" in part:
            a, b = part.split("-", 1)
            if not a.isdigit() or not b.isdigit():
                return None
            start, end = int(a), int(b)
        else:
            if not part.isdigit():
                return None
            start = end = int(part)
        if start > end or start < low or end > high:
            return None
        values.update(range(start, end + 1, step))
    if not values:
        return None
    return sorted(values)


def parse_cron(expr: str) -> Optional[Sequence[List[int]]]:
    parts = (expr or "").split()
    if len(parts) != 5:
        return None
    parsed = []
    for (name, low, high), text in zip(FIELDS, parts):
        values = _parse_field(text, low, high)
        if values is None:
            return None
        if name == "weekday":
            values = sorted({0 if v == 7 else v for v in values})
        parsed.append(values)
    return parsed


def validate_cron(expr: str) -> bool:
    return parse_cron(expr) is not None


def _matches(parsed: Sequence[List[int]], when: datetime) -> bool:
    minutes, hours, days, months, weekdays = parsed
    if when.minute not in minutes or when.hour not in hours or when.month not in months:
        return False
    day_ok = when.day in days
    weekday = (when.weekday() + 1) % 7  # Monday=0 -> 1, Sunday=6 -> 0
    weekday_ok = weekday in weekdays
    day_any = len(days) == 31
    weekday_any = len(weekdays) == 7
    if day_any and weekday_any:
        return True
    if day_any:
        return weekday_ok
    if weekday_any:
        return day_ok
    return day_ok or weekday_ok


def next_run(expr: str, after: datetime) -> Optional[datetime]:
    """First matching minute strictly after ``after`` (seconds are dropped)."""
    parsed = parse_cron(expr)
    if parsed is None:
        return None
    when = (after + timedelta(minutes=1)).replace(second=0, microsecond=0)
    for _ in range(MAX_MINUTES):
        if _matches(parsed, when):
            return when
        when += timedelta(minutes=1)
    return None


def previous_or_next(expr: str, now: datetime) -> Optional[datetime]:
    return next_run(expr, now)


def due(expr: str, last_run: Optional[datetime], now: datetime) -> bool:
    """True when a scheduled minute passed since ``last_run``.

    With no previous run we only fire if the current minute itself matches, so
    enabling a routine does not immediately replay weeks of missed slots.
    """
    parsed = parse_cron(expr)
    if parsed is None:
        return False
    current = now.replace(second=0, microsecond=0)
    if last_run is None:
        return _matches(parsed, current)
    last = last_run.replace(second=0, microsecond=0)
    if last >= current:
        return False
    candidate = last + timedelta(minutes=1)
    while candidate <= current:
        if _matches(parsed, candidate):
            return True
        candidate += timedelta(minutes=1)
    return False


def describe(expr: str) -> str:
    """Short human text for the UI (Korean labels, keeps the raw expression)."""
    parts = (expr or "").split()
    if len(parts) != 5:
        return expr or "-"
    minute, hour, day, month, weekday = parts
    names = ["일", "월", "화", "수", "목", "금", "토"]
    if minute.isdigit() and hour.isdigit() and day == "*" and month == "*":
        time_text = f"{int(hour):02d}:{int(minute):02d}"
        if weekday == "*":
            return f"매일 {time_text}"
        if weekday == "1-5":
            return f"평일 {time_text}"
        if weekday.isdigit() and int(weekday) <= 7:
            return f"매주 {names[int(weekday) % 7]} {time_text}"
        return f"{weekday}요일 {time_text}"
    if minute == "*":
        return f"매분 ({expr})"
    return expr
