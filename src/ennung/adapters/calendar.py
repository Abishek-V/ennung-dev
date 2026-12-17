"""Calendar through EventKit (PyObjC): list a day's events and add an event.

macOS asks once for Calendar access (System Settings > Privacy & Security > Calendars;
EnNunG needs Full Access). Event titles and notes can come from other people's invites, so
anything read back is marked untrusted. Date parsing is pure Python and tested.
"""

from __future__ import annotations

import re
import threading
from datetime import date, datetime, time, timedelta
from typing import ClassVar

from pydantic import BaseModel, Field

from ennung.adapters.base import Adapter, Result, ToolSpec
from ennung.safety.levels import Severity

WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


class DayArgs(BaseModel):
    day: str = Field(default="today", description="today, tomorrow, a weekday, or YYYY-MM-DD")


class EventArgs(BaseModel):
    title: str = Field(min_length=1, description="Event title")
    start: str = Field(
        min_length=1, description="Start as YYYY-MM-DDTHH:MM in local time, e.g. 2026-12-18T15:00"
    )
    duration_minutes: int = Field(default=60, ge=5, le=24 * 60, description="Length in minutes")
    calendar: str = Field(default="", description="Calendar name; empty means the default")


def parse_day(text: str, today: date | None = None) -> date:
    today = today or date.today()
    t = text.strip().lower()
    if t in ("", "today"):
        return today
    if t == "tomorrow":
        return today + timedelta(days=1)
    if t == "yesterday":
        return today - timedelta(days=1)
    t = t.removeprefix("next ").removeprefix("this ")
    if t in WEEKDAYS:
        ahead = (WEEKDAYS.index(t) - today.weekday()) % 7
        return today + timedelta(days=ahead or 7)
    return date.fromisoformat(text.strip())


_CLOCK = re.compile(r"^(\d{1,2})(?::(\d{2}))?\s*(am|pm)?$")


def parse_start(text: str, today: date | None = None) -> datetime:
    """ISO local time, or "<day> <clock>" such as "tomorrow 3pm" or "friday 09:30"."""
    text = text.strip()
    try:
        return datetime.fromisoformat(text).replace(tzinfo=None)
    except ValueError:
        pass
    day_part, _, clock_part = text.rpartition(" ")
    m = _CLOCK.match(clock_part.lower())
    if not m:
        raise ValueError(f"can't read the start time {text!r}; use YYYY-MM-DDTHH:MM")
    hour, minute = int(m.group(1)), int(m.group(2) or 0)
    if m.group(3) == "pm" and hour < 12:
        hour += 12
    if m.group(3) == "am" and hour == 12:
        hour = 0
    return datetime.combine(parse_day(day_part or "today", today), time(hour, minute))


class CalendarAdapter(Adapter):
    name: ClassVar[str] = "calendar"
    bundle_id: ClassVar[str] = "com.apple.iCal"
    tools: ClassVar[list[ToolSpec]] = [
        ToolSpec(
            "calendar.list_events",
            "List the events on one day.",
            DayArgs,
            Severity.LOOK,
            reads_untrusted=True,
        ),
        ToolSpec("calendar.add_event", "Add an event to the calendar.", EventArgs, Severity.EDIT),
    ]

    _store = None

    def store(self):
        if self._store is not None:
            return self._store
        import EventKit

        store = EventKit.EKEventStore.alloc().init()
        done, answer = threading.Event(), {}

        def handler(granted, error):
            answer["granted"] = bool(granted)
            done.set()

        if hasattr(store, "requestFullAccessToEventsWithCompletion_"):  # macOS 14+
            store.requestFullAccessToEventsWithCompletion_(handler)
        else:
            store.requestAccessToEntityType_completion_(EventKit.EKEntityTypeEvent, handler)
        done.wait(120)
        if not answer.get("granted"):
            raise PermissionError(
                "EnNunG needs Calendar access. In System Settings > Privacy & Security > "
                "Calendars, give your terminal Full Access."
            )
        self._store = store
        return store

    @staticmethod
    def _nsdate(dt: datetime):
        from Foundation import NSDate

        return NSDate.dateWithTimeIntervalSince1970_(dt.timestamp())

    def do_list_events(self, args: DayArgs, dry_run: bool = False) -> Result:
        day = parse_day(args.day)
        store = self.store()
        start = datetime.combine(day, time(0, 0))
        pred = store.predicateForEventsWithStartDate_endDate_calendars_(
            self._nsdate(start), self._nsdate(start + timedelta(days=1)), None
        )
        events = sorted(store.eventsMatchingPredicate_(pred) or [], key=lambda e: e.startDate())
        lines = []
        for ev in events:
            when = (
                "all day"
                if ev.isAllDay()
                else datetime.fromtimestamp(ev.startDate().timeIntervalSince1970()).strftime(
                    "%H:%M"
                )
            )
            lines.append(f"{when} {ev.title()}")
        if not lines:
            return Result(True, f"nothing on {day:%a %d %b}", [])
        return Result(True, f"{day:%a %d %b}: " + "; ".join(lines), lines, untrusted=True)

    def do_add_event(self, args: EventArgs, dry_run: bool = False) -> Result:
        start = parse_start(args.start)
        end = start + timedelta(minutes=args.duration_minutes)
        where = f" in {args.calendar}" if args.calendar else ""
        summary = f'"{args.title}" {start:%a %d %b %H:%M}-{end:%H:%M}{where}'
        if dry_run:
            return Result(True, f"would add {summary}")
        import EventKit

        store = self.store()
        cal = store.defaultCalendarForNewEvents()
        if args.calendar:
            named = [
                c
                for c in store.calendarsForEntityType_(EventKit.EKEntityTypeEvent)
                if c.title() == args.calendar
            ]
            if not named:
                return Result(False, f"no calendar called {args.calendar}")
            cal = named[0]
        ev = EventKit.EKEvent.eventWithEventStore_(store)
        ev.setTitle_(args.title)
        ev.setStartDate_(self._nsdate(start))
        ev.setEndDate_(self._nsdate(end))
        ev.setCalendar_(cal)
        ok, error = store.saveEvent_span_error_(ev, EventKit.EKSpanThisEvent, None)
        if not ok:
            return Result(False, f"Calendar refused the event: {error}")
        return Result(True, f"added {summary}")
