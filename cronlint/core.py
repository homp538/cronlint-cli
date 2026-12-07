'''Parse crontab lines and flag invalid or overlapping schedules.'''
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Iterable

MONTHS = {'jan': 1, 'feb': 2, 'mar': 3, 'apr': 4, 'may': 5, 'jun': 6, 'jul': 7, 'aug': 8, 'sep': 9, 'oct': 10, 'nov': 11, 'dec': 12}
WEEKDAYS = {'sun': 0, 'mon': 1, 'tue': 2, 'wed': 3, 'thu': 4, 'fri': 5, 'sat': 6}


class CronError(ValueError):
    '''Raised when a cron expression cannot be parsed.'''


@dataclass(frozen=True)
class FieldSpec:
    label: str
    low: int
    high: int
    names: dict[str, int] = field(default_factory=dict)


FIELDS = (
    FieldSpec('minute', 0, 59),
    FieldSpec('hour', 0, 23),
    FieldSpec('day-of-month', 1, 31),
    FieldSpec('month', 1, 12, MONTHS),
    FieldSpec('day-of-week', 0, 7, WEEKDAYS),
)


@dataclass(frozen=True)
class Schedule:
    minute: frozenset[int]
    hour: frozenset[int]
    day: frozenset[int]
    month: frozenset[int]
    weekday: frozenset[int]
    dom_restricted: bool
    dow_restricted: bool
    command: str
    line_no: int


@dataclass(frozen=True)
class Issue:
    line_no: int | None
    code: str
    message: str

    def as_dict(self) -> dict[str, object]:
        return {'line': self.line_no, 'code': self.code, 'message': self.message}


def _value(token: str, spec: FieldSpec) -> int:
    text = token.strip().lower()
    if text in spec.names:
        return spec.names[text]
    if not text.isdigit():
        raise CronError(f'{spec.label} value {token!r} is not a number')
    value = int(text)
    if value < spec.low or value > spec.high:
        raise CronError(f'{spec.label} value {value} outside {spec.low}..{spec.high}')
    return value


def parse_field(text: str, spec: FieldSpec) -> frozenset[int]:
    values: set[int] = set()
    for chunk in text.split(','):
        if not chunk:
            raise CronError(f'empty {spec.label} list item')
        base, slash, step_text = chunk.partition('/')
        step = 1
        if slash:
            try:
                step = int(step_text)
            except ValueError as exc:
                raise CronError(f'invalid {spec.label} step {step_text!r}') from exc
            if step < 1:
                raise CronError(f'{spec.label} step must be positive')
        if base == '*':
            start, end = spec.low, spec.high
        elif '-' in base:
            left, right = base.split('-', 1)
            start, end = _value(left, spec), _value(right, spec)
            if start > end:
                raise CronError(f'{spec.label} range {base!r} is reversed')
        else:
            start = _value(base, spec)
            end = spec.high if slash else start
        values.update(range(start, end + 1, step))
    if spec.label == 'day-of-week':
        values = {0 if value == 7 else value for value in values}
    return frozenset(values)


def parse_expression(expression: str, command: str = '', line_no: int = 0) -> Schedule:
    parts = expression.split()
    if len(parts) != 5:
        raise CronError(f'expected 5 fields, got {len(parts)}')
    expanded = [parse_field(part, spec) for part, spec in zip(parts, FIELDS)]
    return Schedule(*expanded, parts[2] != '*', parts[4] != '*', command, line_no)


def _day_matches(schedule: Schedule, moment: datetime) -> bool:
    if moment.month not in schedule.month:
        return False
    dom = moment.day in schedule.day
    dow = ((moment.weekday() + 1) % 7) in schedule.weekday
    if schedule.dom_restricted and schedule.dow_restricted:
        return dom or dow
    return dom and dow


def matches(schedule: Schedule, moment: datetime) -> bool:
    return moment.minute in schedule.minute and moment.hour in schedule.hour and _day_matches(schedule, moment)


def iter_occurrences(schedule: Schedule, start: datetime, horizon_days: int = 62, limit: int = 20000) -> Iterable[datetime]:
    current = start.replace(second=0, microsecond=0)
    end = current + timedelta(days=horizon_days)
    count = 0
    while current < end and count < limit:
        if matches(schedule, current):
            yield current
            count += 1
        current += timedelta(minutes=1)


def _is_env(line: str) -> bool:
    name = line.split('=', 1)[0].strip()
    return '=' in line and bool(name) and not name[0].isdigit() and name.replace('_', '').isalnum()


def parse_crontab(path: str | Path) -> tuple[list[Schedule], list[Issue]]:
    schedules: list[Schedule] = []
    issues: list[Issue] = []
    text = Path(path).read_text(encoding='utf-8')
    for line_no, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith('#'):
            continue
        if _is_env(line):
            continue
        if line.startswith('@'):
            issues.append(Issue(line_no, 'unsupported', 'macro schedules are not supported'))
            continue
        parts = line.split(maxsplit=5)
        if len(parts) < 6:
            issues.append(Issue(line_no, 'syntax', 'expected five fields and a command'))
            continue
        try:
            schedule = parse_expression(' '.join(parts[:5]), command=parts[5], line_no=line_no)
            schedules.append(schedule)
        except CronError as exc:
            issues.append(Issue(line_no, 'field', str(exc)))
    return schedules, issues


def _within(left: list[datetime], right: list[datetime], window: int) -> bool:
    i = j = 0
    while i < len(left) and j < len(right):
        delta = (left[i] - right[j]).total_seconds() / 60
        if abs(delta) <= window:
            return True
        if left[i] < right[j]:
            i += 1
        else:
            j += 1
    return False


def find_overlaps(schedules: list[Schedule], window: int = 60, horizon_days: int = 62) -> list[Issue]:
    issues: list[Issue] = []
    start = datetime(2024, 1, 1)
    runs = [list(iter_occurrences(schedule, start, horizon_days)) for schedule in schedules]
    for index, first in enumerate(schedules):
        for other_index in range(index + 1, len(schedules)):
            second = schedules[other_index]
            if _within(runs[index], runs[other_index], window):
                message = f'line {first.line_no} overlaps line {second.line_no} within {window} minutes'
                issues.append(Issue(first.line_no, 'overlap', message))
    return issues


def lint_file(path: str | Path, window: int = 60, horizon_days: int = 62) -> list[Issue]:
    schedules, issues = parse_crontab(path)
    issues.extend(find_overlaps(schedules, window, horizon_days))
    return sorted(issues, key=lambda issue: (issue.line_no or 0, issue.code))
