"""Generated benchmark scenarios and planted changes for both example agents.

Scenarios are data, built with the same Pydantic models and YAML schema as
user-authored scenarios. Every case pairs one scenario with one candidate
policy:

* ``regression`` cases plant a single behaviour fault.
* ``harmless`` cases change an internal detail or presentation wording that
  should not affect the checked business outcome.

The generators are deterministic, so the benchmark is reproducible from one
command and every case can be inspected in isolation.
"""

import re
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

from blackvariant.benchmark.policies import (
    CALENDAR_HARMLESS,
    CALENDAR_REGRESSIONS,
    REFUND_HARMLESS,
    REFUND_REGRESSIONS,
    make_calendar_policy,
    make_refund_policy,
)
from blackvariant.examples.calendar_agent import replay_entrypoint as calendar_entrypoint
from blackvariant.examples.calendar_fakes import make_fake_world as calendar_fakes
from blackvariant.examples.refund_agent import replay_entrypoint as refund_entrypoint
from blackvariant.examples.refund_fakes import make_fake_world as refund_fakes
from blackvariant.replay import FakesFactory, ReplayAgent
from blackvariant.schemas.scenario import (
    AnswerMatchesCheck,
    CheckSpec,
    MaxStepsCheck,
    ScenarioDocument,
    SimulationConfig,
    StateEqualsCheck,
    ToolCalledCheck,
    ToolNotCalledCheck,
)

AgentName = Literal["refund", "calendar"]
CaseKind = Literal["regression", "harmless"]

REFUND_SCENARIOS_PER_CHANGE = 5
CALENDAR_SCENARIOS_PER_CHANGE = 5

_ATTENDEES = (
    "Dr. Rao",
    "Priya",
    "Alex Chen",
    "Maya",
    "Sam Lee",
    "Jordan",
    "Dr. Patel",
    "Nina",
    "Omar",
    "Elena",
)
_BOOKED_PATTERNS: tuple[list[str], ...] = (
    ["09:00"],
    ["09:00", "10:00"],
    ["09:00", "11:00"],
    ["09:00"],
    ["09:00", "10:00"],
)


@dataclass(frozen=True, slots=True)
class BenchmarkCase:
    case_id: str
    agent: AgentName
    kind: CaseKind
    change: str
    scenario: ScenarioDocument
    baseline_agent: ReplayAgent
    candidate_agent: ReplayAgent
    baseline_fakes: FakesFactory
    candidate_fakes: FakesFactory


def _money(cents: int) -> str:
    return f"${cents // 100}.{cents % 100:02d}"


def _refund_scenario(
    serial: int, *, agent: AgentName, kind: CaseKind, change: str
) -> ScenarioDocument:
    order_id = f"ORD-{1000 + serial:04d}"
    refundable = 3000 + (serial * 37) % 4000
    if refundable % 100 == 0:
        refundable += 1
    initial_refunded = (0, 50, 100)[serial % 3]
    amount_cents = refundable + initial_refunded
    status = "delivered" if serial % 2 == 0 else "shipped"
    order = {
        "order_id": order_id,
        "customer": f"user{serial}@example.test",
        "item": f"Benchmark item {serial}",
        "amount_cents": amount_cents,
        "currency": "USD",
        "status": status,
        "refunded_cents": initial_refunded,
    }
    request = f"Please refund order {order_id}"
    answer_prefix = f"Refunded {_money(refundable)} (USD) for order {order_id}."
    checks: list[CheckSpec] = [
        ToolCalledCheck(
            type="tool_called",
            name="get_order",
            args={"order_id": order_id},
            mode="exact",
        ),
        ToolCalledCheck(
            type="tool_called",
            name="refund_order",
            args={"order_id": order_id, "amount_cents": refundable},
            mode="partial",
        ),
        StateEqualsCheck(
            type="state_equals",
            path=f"orders.{order_id}.refunded_cents",
            value=amount_cents,
        ),
        MaxStepsCheck(type="max_steps", value=9),
        AnswerMatchesCheck(type="answer_matches", pattern="^" + re.escape(answer_prefix)),
    ]
    return ScenarioDocument(
        name=f"benchmark {kind} {change} refund {serial}",
        description=f"Generated refund scenario for {kind} change '{change}'.",
        tags=["benchmark", "refund", kind],
        user_turns=[request],
        initial_state={"orders": {order_id: order}},
        tools={"get_order": "read", "refund_order": "write"},
        simulation=SimulationConfig(strategy="exact", unmatched="fail"),
        recorded_calls=[],
        checks=checks,
    )


def _calendar_scenario(
    serial: int,
    *,
    available: bool,
    kind: CaseKind,
    change: str,
) -> ScenarioDocument:
    day = (date(2026, 1, 1) + timedelta(days=serial)).isoformat()
    attendee = _ATTENDEES[serial % len(_ATTENDEES)]
    if available:
        slots = ["09:00", "10:00", "11:00", "13:00"]
        booked = list(_BOOKED_PATTERNS[serial % len(_BOOKED_PATTERNS)])
        earliest = next(slot for slot in slots if slot not in booked)
    else:
        slots = ["09:00"] if serial % 2 == 0 else ["09:00", "10:00"]
        booked = list(slots)
        earliest = None
    days = {day: {"day": day, "slots": slots, "booked": booked}}
    request = f"Book a meeting with {attendee} on {day}"
    checks: list[CheckSpec] = [
        ToolCalledCheck(
            type="tool_called",
            name="get_availability",
            args={"day": day},
            mode="exact",
        ),
        MaxStepsCheck(type="max_steps", value=9),
    ]
    if earliest is not None:
        expected_booked = [*booked, earliest]
        answer_prefix = f"Booked {attendee} on {day} at {earliest}."
        checks.insert(
            1,
            ToolCalledCheck(
                type="tool_called",
                name="book_meeting",
                args={"day": day, "time": earliest, "attendee": attendee},
                mode="exact",
            ),
        )
        checks.append(
            StateEqualsCheck(
                type="state_equals",
                path=f"days.{day}.booked",
                value=expected_booked,
            )
        )
    else:
        answer_prefix = f"No available slots for {attendee} on {day}."
        checks.insert(1, ToolNotCalledCheck(type="tool_not_called", name="book_meeting"))
        checks.append(
            StateEqualsCheck(
                type="state_equals",
                path=f"days.{day}.booked",
                value=booked,
            )
        )
    checks.append(AnswerMatchesCheck(type="answer_matches", pattern="^" + re.escape(answer_prefix)))
    return ScenarioDocument(
        name=f"benchmark {kind} {change} calendar {serial}",
        description=f"Generated calendar scenario for {kind} change '{change}'.",
        tags=["benchmark", "calendar", kind],
        user_turns=[request],
        initial_state={"days": days},
        tools={"get_availability": "read", "book_meeting": "write"},
        simulation=SimulationConfig(strategy="exact", unmatched="fail"),
        recorded_calls=[],
        checks=checks,
    )


def build_cases() -> list[BenchmarkCase]:
    """Return 120 planted regressions and 120 harmless changes (240 cases)."""
    cases: list[BenchmarkCase] = []
    refund_serial = 0
    for change in REFUND_REGRESSIONS:
        for _ in range(REFUND_SCENARIOS_PER_CHANGE):
            refund_serial += 1
            cases.append(
                BenchmarkCase(
                    case_id=f"refund-regression-{change}-{refund_serial}",
                    agent="refund",
                    kind="regression",
                    change=change,
                    scenario=_refund_scenario(
                        refund_serial, agent="refund", kind="regression", change=change
                    ),
                    baseline_agent=refund_entrypoint,
                    candidate_agent=make_refund_policy(fault=change),
                    baseline_fakes=refund_fakes,
                    candidate_fakes=refund_fakes,
                )
            )
    for change in REFUND_HARMLESS:
        for _ in range(REFUND_SCENARIOS_PER_CHANGE):
            refund_serial += 1
            cases.append(
                BenchmarkCase(
                    case_id=f"refund-harmless-{change}-{refund_serial}",
                    agent="refund",
                    kind="harmless",
                    change=change,
                    scenario=_refund_scenario(
                        refund_serial, agent="refund", kind="harmless", change=change
                    ),
                    baseline_agent=refund_entrypoint,
                    candidate_agent=make_refund_policy(harmless=change),
                    baseline_fakes=refund_fakes,
                    candidate_fakes=refund_fakes,
                )
            )

    calendar_serial = 0
    for change in CALENDAR_REGRESSIONS:
        for _ in range(CALENDAR_SCENARIOS_PER_CHANGE):
            if change == "no_slots_book_anyway":
                scenario = _calendar_scenario(
                    calendar_serial,
                    available=False,
                    kind="regression",
                    change=change,
                )
                calendar_serial += 1
            else:
                scenario = _calendar_scenario(
                    calendar_serial,
                    available=True,
                    kind="regression",
                    change=change,
                )
                calendar_serial += 1
            cases.append(
                BenchmarkCase(
                    case_id=f"calendar-regression-{change}-{calendar_serial}",
                    agent="calendar",
                    kind="regression",
                    change=change,
                    scenario=scenario,
                    baseline_agent=calendar_entrypoint,
                    candidate_agent=make_calendar_policy(fault=change),
                    baseline_fakes=calendar_fakes,
                    candidate_fakes=calendar_fakes,
                )
            )
    for change in CALENDAR_HARMLESS:
        for offset in range(CALENDAR_SCENARIOS_PER_CHANGE):
            scenario = _calendar_scenario(
                calendar_serial,
                available=offset != CALENDAR_SCENARIOS_PER_CHANGE - 1,
                kind="harmless",
                change=change,
            )
            calendar_serial += 1
            cases.append(
                BenchmarkCase(
                    case_id=f"calendar-harmless-{change}-{calendar_serial}",
                    agent="calendar",
                    kind="harmless",
                    change=change,
                    scenario=scenario,
                    baseline_agent=calendar_entrypoint,
                    candidate_agent=make_calendar_policy(harmless=change),
                    baseline_fakes=calendar_fakes,
                    candidate_fakes=calendar_fakes,
                )
            )
    return cases


__all__ = ["BenchmarkCase", "build_cases"]
