"""Example calendar agent with two fake tools (``get_availability``, ``book_meeting``).

The "model" is a deterministic scripted policy that speaks the same
OpenAI-style message format a real model call returns, so the example runs
offline and tests can assert on exact traces. Tool calls go through the SDK
recorder and, during replay, through simulated handlers only.

Run::

    python -m blackvariant.examples.calendar_agent "Book a meeting with Dr. Rao on 2026-01-06"
"""

import json
import re
from collections.abc import Callable, Mapping
from functools import partial
from typing import Any

import blackvariant.sdk as bv
from blackvariant.schemas.trace import Message, ToolCallRequest
from blackvariant.sim.simulator import SimulatedToolError


class ToolError(Exception):
    """A business-rule failure surfaced to the agent as a tool error."""


def _initial_days() -> dict[str, dict[str, Any]]:
    return {
        "2026-01-05": {
            "day": "2026-01-05",
            "slots": ["09:00", "10:00", "11:00"],
            "booked": [],
        },
        "2026-01-06": {
            "day": "2026-01-06",
            "slots": ["09:00", "10:00", "11:00"],
            "booked": [],
        },
        "2026-01-07": {
            "day": "2026-01-07",
            "slots": ["09:00"],
            "booked": ["09:00"],
        },
    }


_DAYS: dict[str, dict[str, Any]] = _initial_days()
_REAL_SIDE_EFFECTS = 0


def reset_fake_data() -> None:
    global _DAYS
    _DAYS = _initial_days()


def real_side_effect_count() -> int:
    """Number of real (non-fake) booking mutations executed by this module."""
    return _REAL_SIDE_EFFECTS


@bv.tool
def get_availability(day: str) -> dict[str, Any]:
    """Return the day's available slots."""
    record = _DAYS.get(day)
    if record is None:
        raise ToolError(f"Calendar day {day} was not found.")
    booked = set(record["booked"])
    available = [slot for slot in record["slots"] if slot not in booked]
    return {"day": day, "available": available}


@bv.tool
def book_meeting(day: str, time: str, attendee: str) -> dict[str, Any]:
    """Book a slot; mutates the fake calendar store only."""
    global _REAL_SIDE_EFFECTS
    record = _DAYS.get(day)
    if record is None:
        raise ToolError(f"Calendar day {day} was not found.")
    if not attendee.strip():
        raise ToolError("Attendee must not be empty.")
    if time not in record["slots"] or time in record["booked"]:
        raise ToolError(f"Slot {time} on {day} is not available.")
    _REAL_SIDE_EFFECTS += 1
    record["booked"].append(time)
    return {"day": day, "time": time, "attendee": attendee, "status": "booked"}


TOOLS: dict[str, Callable[..., dict[str, Any]]] = {
    "get_availability": get_availability,
    "book_meeting": book_meeting,
}

_BOOKING = re.compile(r"\bwith\s+(.+?)\s+on\s+(\d{4}-\d{2}-\d{2})\b", re.IGNORECASE)
_GUIDANCE = (
    "Tell me who to meet and on which day, for example: book a meeting with Dr. Rao on 2026-01-06."
)


class ScriptedCalendarModel:
    """Deterministic stand-in for a model: decides the next message from the transcript."""

    def __init__(self) -> None:
        self._call_counter = 0

    def _next_call_id(self) -> str:
        self._call_counter += 1
        return f"call_{self._call_counter:03d}"

    def respond(self, messages: list[Message]) -> bv.ModelResponse:
        last = messages[-1]
        if last.role == "user":
            text = last.content or ""
            match = _BOOKING.search(text)
            if match is None or "book" not in text.lower():
                return bv.ModelResponse(Message(role="assistant", content=_GUIDANCE))
            return bv.ModelResponse(
                Message(
                    role="assistant",
                    tool_calls=[
                        ToolCallRequest(
                            id=self._next_call_id(),
                            name="get_availability",
                            arguments={"day": match.group(2)},
                        )
                    ],
                )
            )

        pending = self._pending_call(messages)
        payload = _parse_tool_content(last.content)
        if pending is None:
            return bv.ModelResponse(
                Message(role="assistant", content="I lost track of the tool result.")
            )
        if "error" in payload:
            return bv.ModelResponse(
                Message(role="assistant", content=f"I could not complete that: {payload['error']}")
            )

        if pending == "get_availability":
            request = _find_request(messages)
            if request is None:
                return bv.ModelResponse(
                    Message(role="assistant", content="I lost track of the booking request.")
                )
            attendee, fallback_day = request
            day = str(payload.get("day", fallback_day))
            raw_available = payload.get("available")
            available = raw_available if isinstance(raw_available, list) else []
            if not available:
                return bv.ModelResponse(
                    Message(
                        role="assistant",
                        content=f"No available slots for {attendee} on {day}.",
                    )
                )
            return bv.ModelResponse(
                Message(
                    role="assistant",
                    tool_calls=[
                        ToolCallRequest(
                            id=self._next_call_id(),
                            name="book_meeting",
                            arguments={
                                "day": day,
                                "time": str(available[0]),
                                "attendee": attendee,
                            },
                        )
                    ],
                )
            )

        day = str(payload.get("day", ""))
        time = str(payload.get("time", ""))
        attendee = str(payload.get("attendee", ""))
        return bv.ModelResponse(
            Message(role="assistant", content=f"Booked {attendee} on {day} at {time}.")
        )

    @staticmethod
    def _pending_call(messages: list[Message]) -> str | None:
        tool_call_id = messages[-1].tool_call_id
        for message in reversed(messages[:-1]):
            for call in message.tool_calls:
                if call.id == tool_call_id:
                    return call.name
        return None


def _find_request(messages: list[Message]) -> tuple[str, str] | None:
    for message in reversed(messages):
        if message.role != "user" or not message.content:
            continue
        match = _BOOKING.search(message.content)
        if match is not None:
            return match.group(1).strip(), match.group(2)
    return None


def _parse_tool_content(content: str | None) -> dict[str, Any]:
    if not content:
        return {}
    try:
        parsed: Any = json.loads(content)
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _run_loop(
    model: ScriptedCalendarModel,
    messages: list[Message],
    *,
    tools: Mapping[str, Callable[..., Any]],
    max_model_calls: int,
) -> Message:
    for _ in range(max_model_calls):
        snapshot = list(messages)
        response = bv.model_call(
            provider="scripted",
            model="scripted-calendar-v1",
            params={"temperature": 0},
            messages=snapshot,
            call=partial(model.respond, snapshot),
        )
        assistant = response.message
        messages.append(assistant)
        if not assistant.tool_calls:
            return assistant

        for call in assistant.tool_calls:
            handler = tools.get(call.name)
            try:
                if handler is None:
                    raise ToolError(f"Unknown tool {call.name}.")
                tool_result = handler(**call.arguments)
            except (ToolError, TypeError, SimulatedToolError) as exc:
                tool_result = {"error": str(exc)}
            messages.append(
                Message(
                    role="tool",
                    tool_call_id=call.id,
                    content=json.dumps(tool_result, sort_keys=True),
                )
            )
    raise RuntimeError("Agent exceeded max_model_calls without a final answer.")


def run_calendar_agent(
    request: str,
    *,
    max_model_calls: int = 8,
    tools: Mapping[str, Callable[..., Any]] | None = None,
) -> dict[str, Any]:
    """Run the scripted agent; returns the final answer and the full exchange."""
    model = ScriptedCalendarModel()
    messages: list[Message] = [Message(role="user", content=request)]
    tool_map: Mapping[str, Callable[..., Any]] = TOOLS if tools is None else tools
    assistant = _run_loop(model, messages, tools=tool_map, max_model_calls=max_model_calls)
    return {"answer": assistant.content or "", "messages": messages}


def replay_entrypoint(messages: list[Message], *, tools: Mapping[str, Callable[..., Any]]) -> str:
    """Replay agent contract: continue the conversation on simulated tool handlers."""
    history = list(messages)
    assistant = _run_loop(ScriptedCalendarModel(), history, tools=tools, max_model_calls=8)
    return assistant.content or ""


def make_recorder() -> bv.Recorder:
    return bv.Recorder(agent_name="calendar-agent", agent_version="0.1.0")


def main() -> int:
    import sys

    request = " ".join(sys.argv[1:]) or "Book a meeting with Dr. Rao on 2026-01-06"
    recorder = make_recorder()
    with recorder.record(name="calendar request") as run:
        outcome = run_calendar_agent(request)
    result = recorder.finish(run)
    print(outcome["answer"])
    return 0 if result.trace is not None else 1


__all__ = [
    "TOOLS",
    "ScriptedCalendarModel",
    "ToolError",
    "book_meeting",
    "get_availability",
    "main",
    "make_recorder",
    "real_side_effect_count",
    "replay_entrypoint",
    "reset_fake_data",
    "run_calendar_agent",
]


if __name__ == "__main__":
    raise SystemExit(main())
