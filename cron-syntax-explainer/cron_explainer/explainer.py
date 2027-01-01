import calendar
import datetime
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set, Tuple


class CronSyntaxError(ValueError):
    """Raised for any malformed cron expression. Subclasses ValueError."""


@dataclass
class CronSchedule:
    minutes: Set[int]
    hours: Set[int]
    days_of_month: Set[int]
    months: Set[int]
    days_of_week: Set[int]
    raw_expression: str
    is_dom_wildcard: bool  # the field starts with "*", as in "*" or "*/2"
    is_dow_wildcard: bool
    fields: Tuple[str, ...] = ()
    special: Optional[str] = None
    is_reboot: bool = False


@dataclass(frozen=True)
class _FieldSpec:
    name: str
    plural: str
    prefix: str
    min_val: int
    max_val: int
    aliases: Dict[str, int] = field(default_factory=dict)


MAX_EXPRESSION_LENGTH = 1024
# Dates and weekdays repeat every 400 years (146097 days, a whole number of
# weeks), so a search that finds nothing in that time will never find anything.
SEARCH_HORIZON_DAYS = 146_097

_NUMBER = re.compile(r"[0-9]+\Z")
_NAME = re.compile(r"[A-Z]+\Z")


class POSIXCronEngine:
    """
    IEEE Std 1003.1 (POSIX) Cron parser and recurrence engine.
    Supports step expressions, ranges, lists, month and weekday names,
    the Vixie special strings (@daily, @hourly, ...) and the POSIX
    day-of-month / day-of-week union rule with leap year compensation.
    Steps are not part of POSIX; as in Vixie cron and cronie, a day field that
    starts with "*" does not count as restricted for the union rule, so with
    "*/2" in one day field both day fields have to match.
    """
    MONTH_MAP = {"JAN": 1, "FEB": 2, "MAR": 3, "APR": 4, "MAY": 5, "JUN": 6,
                 "JUL": 7, "AUG": 8, "SEP": 9, "OCT": 10, "NOV": 11, "DEC": 12}
    DOW_MAP = {"SUN": 0, "MON": 1, "TUE": 2, "WED": 3, "THU": 4, "FRI": 5, "SAT": 6}

    SPECIAL_STRINGS = {
        "@yearly": "0 0 1 1 *",
        "@annually": "0 0 1 1 *",
        "@monthly": "0 0 1 * *",
        "@weekly": "0 0 * * 0",
        "@daily": "0 0 * * *",
        "@midnight": "0 0 * * *",
        "@hourly": "0 * * * *",
    }

    FIELD_SPECS = (
        _FieldSpec("minute", "minutes", "at", 0, 59),
        _FieldSpec("hour", "hours", "at", 0, 23),
        _FieldSpec("day-of-month", "days-of-month", "on", 1, 31),
        _FieldSpec("month", "months", "in", 1, 12, MONTH_MAP),
        _FieldSpec("day-of-week", "days-of-week", "on", 0, 6, DOW_MAP),
    )

    # ------------------------------------------------------------------ parsing

    @classmethod
    def _parse_value(cls, text: str, spec: _FieldSpec, allow_seven: bool) -> int:
        if _NUMBER.match(text):
            if len(text) > 4:
                raise CronSyntaxError(f"{spec.name} value {text!r} is out of range")
            val = int(text)
        elif _NAME.match(text) and text in spec.aliases:
            val = spec.aliases[text]
        else:
            raise CronSyntaxError(f"invalid {spec.name} value {text!r}")
        upper = spec.max_val + 1 if (allow_seven and spec.max_val == 6) else spec.max_val
        if not spec.min_val <= val <= upper:
            raise CronSyntaxError(
                f"{spec.name} value {val} out of bounds [{spec.min_val}, {spec.max_val}]")
        return val

    @classmethod
    def _parse_token(cls, tok: str, spec: _FieldSpec) -> Tuple[Set[int], Tuple]:
        """Parses one comma-separated token. Returns the values and a shape
        tuple used for the English description."""
        if not tok:
            raise CronSyntaxError(f"empty element in {spec.name} field")
        step = 1
        base = tok
        has_step = "/" in tok
        if has_step:
            base, _, step_text = tok.partition("/")
            if "/" in step_text or not _NUMBER.match(step_text):
                raise CronSyntaxError(f"invalid step {step_text!r} in {spec.name} field")
            step = int(step_text) if len(step_text) <= 4 else 0
            if step < 1 or step > spec.max_val - spec.min_val + 1:
                raise CronSyntaxError(f"step {step_text} out of range in {spec.name} field")

        is_dow = spec.max_val == 6
        if base == "*":
            start, end = spec.min_val, spec.max_val
            values = set(range(start, end + 1, step))
            shape = ("every", step) if has_step else ("any",)
            return values, shape

        if "-" in base:
            start_text, _, end_text = base.partition("-")
            start = cls._parse_value(start_text, spec, allow_seven=is_dow)
            end = cls._parse_value(end_text, spec, allow_seven=is_dow)
            if start > end:
                raise CronSyntaxError(f"range {base} is reversed in {spec.name} field")
            values = {v % 7 if is_dow else v for v in range(start, end + 1, step)}
            shape = ("range", start, end, step)
            return values, shape

        start = cls._parse_value(base, spec, allow_seven=is_dow)
        if has_step:
            # Vixie extension: "N/step" means from N to the end of the range.
            end = max(spec.max_val, start)
            values = {v % 7 if is_dow else v for v in range(start, end + 1, step)}
            return values, ("from", start, step)
        return {start % 7 if is_dow else start}, ("value", start)

    @classmethod
    def _parse_field(cls, field_str: str, min_val: int, max_val: int,
                     alias_map: Optional[dict] = None) -> Set[int]:
        spec = _FieldSpec("field", "fields", "at", min_val, max_val, dict(alias_map or {}))
        for candidate in cls.FIELD_SPECS:
            if (candidate.min_val, candidate.max_val) == (min_val, max_val):
                spec = _FieldSpec(candidate.name, candidate.plural, candidate.prefix,
                                  min_val, max_val, dict(alias_map or candidate.aliases))
                break
        values, _ = cls._parse_field_with_shapes(field_str, spec)
        return values

    @classmethod
    def _parse_field_with_shapes(cls, field_str: str, spec: _FieldSpec) -> Tuple[Set[int], List[Tuple]]:
        s = field_str.strip().upper()
        result: Set[int] = set()
        shapes: List[Tuple] = []
        for tok in s.split(","):
            values, shape = cls._parse_token(tok, spec)
            result.update(values)
            shapes.append(shape)
        return result, shapes

    @classmethod
    def _split(cls, expression: str) -> Tuple[List[str], Optional[str]]:
        if not isinstance(expression, str):
            raise CronSyntaxError("cron expression must be a string")
        if len(expression) > MAX_EXPRESSION_LENGTH:
            raise CronSyntaxError(f"cron expression longer than {MAX_EXPRESSION_LENGTH} characters")
        stripped = expression.strip()
        if stripped.startswith("@"):
            key = stripped.lower()
            if key == "@reboot":
                return [], "@reboot"
            if key not in cls.SPECIAL_STRINGS:
                raise CronSyntaxError(f"unknown special string {stripped!r}")
            return cls.SPECIAL_STRINGS[key].split(), key
        parts = stripped.split()
        if len(parts) != 5:
            raise CronSyntaxError(
                "Cron expression must have exactly 5 fields: minute hour dom month dow")
        return parts, None

    @classmethod
    def parse(cls, expression: str) -> CronSchedule:
        parts, special = cls._split(expression)
        if special == "@reboot":
            return CronSchedule(set(), set(), set(), set(), set(), expression,
                                True, True, (), special, True)

        parsed = [cls._parse_field_with_shapes(p, spec)[0]
                  for p, spec in zip(parts, cls.FIELD_SPECS)]
        return CronSchedule(
            minutes=parsed[0],
            hours=parsed[1],
            days_of_month=parsed[2],
            months=parsed[3],
            days_of_week=parsed[4],
            raw_expression=expression,
            is_dom_wildcard=parts[2].startswith("*"),
            is_dow_wildcard=parts[4].startswith("*"),
            fields=tuple(parts),
            special=special,
        )

    # -------------------------------------------------------------- description

    @classmethod
    def _describe_shape(cls, shape: Tuple, spec: _FieldSpec) -> str:
        kind = shape[0]
        if kind == "any":
            if spec.name in ("minute", "hour"):
                return f"every {spec.name}"
            return f"{spec.prefix} every {spec.name}"
        if kind == "every":
            text = f"every {shape[1]} {spec.plural}"
            if spec.name in ("minute", "hour") and (spec.max_val + 1) % shape[1]:
                # "*/45" runs at minutes 0 and 45, not every 45 minutes.
                text += f" from {spec.name} 0 of each {'hour' if spec.name == 'minute' else 'day'}"
            return text
        if kind == "range":
            _, start, end, step = shape
            text = f"from {spec.name} {start} through {end}"
            return text if step == 1 else f"every {step} {spec.plural} {text}"
        if kind == "from":
            _, start, step = shape
            return f"every {step} {spec.plural} starting at {spec.name} {start}"
        return f"{spec.prefix} {spec.name} {shape[1]}"

    @classmethod
    def _describe_field(cls, field_str: str, spec: _FieldSpec) -> str:
        _, shapes = cls._parse_field_with_shapes(field_str, spec)
        if len(shapes) > 1 and all(s[0] == "value" for s in shapes):
            nums = [str(s[1]) for s in shapes]
            return f"{spec.prefix} {spec.plural} {', '.join(nums[:-1])} and {nums[-1]}"
        parts = [cls._describe_shape(s, spec) for s in shapes]
        if len(parts) == 1:
            return parts[0]
        return ", ".join(parts[:-1]) + " and " + parts[-1]

    @classmethod
    def describe(cls, expression: str) -> str:
        parts, special = cls._split(expression)
        if special == "@reboot":
            return "Runs once at system startup."
        clauses = [cls._describe_field(p, spec) for p, spec in zip(parts, cls.FIELD_SPECS)]
        sentence = ", ".join(clauses[:-1]) + ", and " + clauses[-1]
        if parts[2] != "*" and parts[4] != "*":
            both = parts[2].startswith("*") or parts[4].startswith("*")
            sentence += " (both day conditions must hold)" if both else " (either day condition is enough)"
        return f"Runs {sentence}."

    # --------------------------------------------------------------- recurrence

    @staticmethod
    def _day_matches(schedule: CronSchedule, day: datetime.date) -> bool:
        cron_dow = (day.weekday() + 1) % 7
        dom_match = day.day in schedule.days_of_month
        dow_match = cron_dow in schedule.days_of_week
        if not schedule.is_dom_wildcard and not schedule.is_dow_wildcard:
            return dom_match or dow_match
        return dom_match and dow_match

    @classmethod
    def next_occurrences(cls, schedule: CronSchedule, start_dt: datetime.datetime,
                         count: int = 5) -> List[datetime.datetime]:
        """Calculates exact subsequent firing timestamps according to POSIX specification.

        Raises ValueError for @reboot schedules, for schedules that can never
        fire (for example "0 0 30 2 *") and for runs after the year 9999.
        """
        if schedule.is_reboot:
            raise CronSyntaxError("@reboot has no calendar occurrences")
        if count < 0:
            raise ValueError("count must be non-negative")
        try:
            return cls._search(schedule, start_dt, count)
        except OverflowError:
            raise CronSyntaxError(
                f"schedule {schedule.raw_expression!r} has no further run before the year 10000") from None

    @classmethod
    def _search(cls, schedule: CronSchedule, start_dt: datetime.datetime,
                count: int) -> List[datetime.datetime]:
        tz = start_dt.tzinfo
        hours = sorted(schedule.hours)
        minutes = sorted(schedule.minutes)
        curr = start_dt.replace(second=0, microsecond=0) + datetime.timedelta(minutes=1)
        day = curr.date()
        occurrences: List[datetime.datetime] = []
        last_hit = day

        while len(occurrences) < count:
            if (day - last_hit).days > SEARCH_HORIZON_DAYS:
                raise CronSyntaxError(
                    f"schedule {schedule.raw_expression!r} never fires")
            if day.month not in schedule.months:
                # Skip straight to the first day of the next month.
                last_day = calendar.monthrange(day.year, day.month)[1]
                day = day.replace(day=last_day) + datetime.timedelta(days=1)
                continue
            if not cls._day_matches(schedule, day):
                day += datetime.timedelta(days=1)
                continue
            first_day = day == curr.date()
            for hour in hours:
                if first_day and hour < curr.hour:
                    continue
                for minute in minutes:
                    if first_day and hour == curr.hour and minute < curr.minute:
                        continue
                    occurrences.append(datetime.datetime(
                        day.year, day.month, day.day, hour, minute, tzinfo=tz))
                    last_hit = day
                    if len(occurrences) == count:
                        return occurrences
            day += datetime.timedelta(days=1)
        return occurrences


def explain_cron(expression: str) -> str:
    """Returns a plain English description of a cron expression."""
    return POSIXCronEngine.describe(expression)
