from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, Field

from app.tools.base import Tool, ToolError


class DateTimeInput(BaseModel):
    timezone: str = Field("UTC", description="IANA timezone, e.g. Europe/Oslo")
    add_days: int | None = Field(None, ge=-3650, le=3650, description="Return the date this many days from today")
    business_days: bool = Field(False, description="Count add_days as Mon-Fri working days")
    date_a: str | None = Field(None, description="ISO date for a difference calculation")
    date_b: str | None = Field(None, description="ISO date; defaults to today")


def _parse(d: str) -> date:
    try:
        return date.fromisoformat(d[:10])
    except ValueError as e:
        raise ToolError(f"invalid ISO date {d!r}") from e


def add_business_days(start: date, n: int) -> date:
    step = 1 if n >= 0 else -1
    d, left = start, abs(n)
    while left:
        d += timedelta(days=step)
        if d.weekday() < 5:
            left -= 1
    return d


class CurrentDateTimeTool(Tool):
    name = "current_datetime"
    description = "Current date/time in an IANA timezone; date N days (or working days) from today; days between two dates."
    input_model = DateTimeInput
    output_description = "{now, today, weekday, timezone, target_date?, days_between?}"
    selection_signals = [
        "today's date or current time",
        "date a number of days from today",
        "expected arrival or completion date from a lead time",
        "days remaining until a deadline",
    ]
    timeout_s = 1.0

    async def run(self, args, ctx):
        try:
            tz = ZoneInfo(args["timezone"])
        except (ZoneInfoNotFoundError, ValueError) as e:
            raise ToolError(f"unknown timezone {args['timezone']!r}") from e
        now = datetime.now(tz)
        today = now.date()
        out = {"now": now.isoformat(timespec="seconds"), "today": today.isoformat(), "weekday": now.strftime("%A"), "timezone": args["timezone"]}
        if args.get("add_days") is not None:
            n = args["add_days"]
            target = add_business_days(today, n) if args.get("business_days") else today + timedelta(days=n)
            out["target_date"] = target.isoformat()
            out["target_weekday"] = target.strftime("%A")
        if args.get("date_a"):
            a = _parse(args["date_a"])
            b = _parse(args["date_b"]) if args.get("date_b") else today
            out["days_between"] = (b - a).days
        return out
