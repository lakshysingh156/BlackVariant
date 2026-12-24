"""Stateful fake world for the example calendar agent.

The fake owns the day table from ``initial_state["days"]`` and exposes
``get_availability`` and ``book_meeting`` with the same validation rules as the
real example agent. Replays receive a fresh deep copy of the state every time.
"""

from collections.abc import Callable, Mapping
from copy import deepcopy
from typing import Any, cast

from blackvariant.examples.calendar_agent import ToolError
from blackvariant.sim.fakes import StatefulFake


class CalendarWorldFake(StatefulFake):
    def tools(self) -> Mapping[str, Callable[..., Any]]:
        return {
            "get_availability": self.get_availability,
            "book_meeting": self.book_meeting,
        }

    def _days(self) -> dict[str, Any]:
        days = self.state.get("days")
        if not isinstance(days, dict):
            raise ToolError("Fake world state has no 'days' mapping.")
        return cast("dict[str, Any]", days)

    def _day(self, day: str) -> dict[str, Any]:
        record = self._days().get(day)
        if not isinstance(record, dict):
            raise ToolError(f"Calendar day {day} was not found.")
        return cast("dict[str, Any]", record)

    def get_availability(self, day: str) -> dict[str, Any]:
        record = self._day(day)
        slots = record.get("slots")
        booked = record.get("booked")
        if not isinstance(slots, list) or not isinstance(booked, list):
            raise ToolError("Calendar day must contain slot and booked lists.")
        return {
            "day": day,
            "available": [slot for slot in slots if slot not in booked],
        }

    def book_meeting(self, day: str, time: str, attendee: str) -> dict[str, Any]:
        record = self._day(day)
        slots = record.get("slots")
        booked = record.get("booked")
        if not isinstance(slots, list) or not isinstance(booked, list):
            raise ToolError("Calendar day must contain slot and booked lists.")
        if not attendee.strip():
            raise ToolError("Attendee must not be empty.")
        if time not in slots or time in booked:
            raise ToolError(f"Slot {time} on {day} is not available.")
        booked.append(time)
        return {
            "day": day,
            "time": time,
            "attendee": attendee,
            "status": "booked",
        }


def make_fake_world(initial_state: Mapping[str, Any]) -> StatefulFake:
    return CalendarWorldFake(deepcopy(dict(initial_state)))


__all__ = ["CalendarWorldFake", "make_fake_world"]
