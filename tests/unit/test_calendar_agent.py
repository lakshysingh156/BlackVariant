from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from blackvariant.examples import calendar_agent
from blackvariant.examples.calendar_agent import (
    ToolError,
    book_meeting,
    get_availability,
    reset_fake_data,
    run_calendar_agent,
)
from blackvariant.replay import load_callable, run_scenario
from blackvariant.scenarios import parse_scenario_yaml

EXAMPLES = Path(__file__).resolve().parents[2] / "src" / "blackvariant" / "examples"


@pytest.fixture(autouse=True)
def _fresh_fake_data() -> Iterator[None]:
    reset_fake_data()
    yield
    reset_fake_data()


def _recorded_steps(request: str) -> tuple[str, dict[str, Any]]:
    recorder = calendar_agent.make_recorder()
    with recorder.record(name="calendar request") as run:
        outcome = run_calendar_agent(request)
    result = recorder.finish(run)
    assert result.trace is not None
    return str(outcome["answer"]), result.trace


def test_happy_path_books_earliest_slot_and_records_steps() -> None:
    answer, trace = _recorded_steps("Book a meeting with Dr. Rao on 2026-01-06")
    assert answer == "Booked Dr. Rao on 2026-01-06 at 09:00."
    assert trace["final_answer"] == answer
    steps = trace["steps"]
    assert [step["type"] for step in steps] == [
        "model_call",
        "tool_call",
        "model_call",
        "tool_call",
        "model_call",
    ]
    assert [step["index"] for step in steps] == [0, 1, 2, 3, 4]
    assert steps[1]["name"] == "get_availability"
    assert steps[1]["arguments"] == {"day": "2026-01-06"}
    assert steps[1]["result"]["available"] == ["09:00", "10:00", "11:00"]
    assert steps[3]["name"] == "book_meeting"
    assert steps[3]["arguments"] == {
        "day": "2026-01-06",
        "time": "09:00",
        "attendee": "Dr. Rao",
    }
    assert steps[3]["result"]["status"] == "booked"
    assert steps[4]["response"]["content"] == answer
    assert steps[0]["provider"] == "scripted"
    assert steps[0]["model"] == "scripted-calendar-v1"
    # Running again skips the booked slot and chooses the next one.
    second_answer = run_calendar_agent("Book a meeting with Dr. Rao on 2026-01-06")["answer"]
    assert second_answer == "Booked Dr. Rao on 2026-01-06 at 10:00."


def test_fully_booked_day_does_not_call_book_tool() -> None:
    answer, trace = _recorded_steps("Book a meeting with Dr. Rao on 2026-01-07")
    assert answer == "No available slots for Dr. Rao on 2026-01-07."
    tool_steps = [step for step in trace["steps"] if step["type"] == "tool_call"]
    assert [step["name"] for step in tool_steps] == ["get_availability"]


def test_unknown_day_records_tool_error_and_recovers() -> None:
    answer, trace = _recorded_steps("Book a meeting with Dr. Rao on 2030-12-31")
    assert answer == "I could not complete that: Calendar day 2030-12-31 was not found."
    tool_steps = [step for step in trace["steps"] if step["type"] == "tool_call"]
    assert len(tool_steps) == 1
    assert tool_steps[0]["status"] == "error"
    assert "not found" in tool_steps[0]["error"]
    assert trace["status"] == "ok"


def test_request_without_booking_details_gets_guidance() -> None:
    answer, trace = _recorded_steps("hello there")
    assert "Tell me who to meet and on which day" in answer
    assert [step["type"] for step in trace["steps"]] == ["model_call"]


def test_tool_business_rules() -> None:
    availability = get_availability("2026-01-05")
    assert availability["available"] == ["09:00", "10:00", "11:00"]

    with pytest.raises(ToolError, match="not found"):
        get_availability("2030-12-31")
    with pytest.raises(ToolError, match="not available"):
        book_meeting("2026-01-07", "09:00", "Dr. Rao")
    with pytest.raises(ToolError, match="Attendee"):
        book_meeting("2026-01-05", "09:00", " ")

    booked = book_meeting("2026-01-05", "10:00", "Dr. Rao")
    assert booked["status"] == "booked"
    assert get_availability("2026-01-05")["available"] == ["09:00", "11:00"]


def test_reset_restores_fake_data() -> None:
    book_meeting("2026-01-05", "09:00", "Dr. Rao")
    reset_fake_data()
    assert get_availability("2026-01-05")["available"] == ["09:00", "10:00", "11:00"]


def test_real_side_effect_counter_counts_real_tool_mutations() -> None:
    before = calendar_agent.real_side_effect_count()
    book_meeting("2026-01-05", "09:00", "Dr. Rao")
    assert calendar_agent.real_side_effect_count() == before + 1


def test_example_calendar_scenarios_pass_with_fake_world() -> None:
    agent = load_callable("blackvariant.examples.calendar_agent:replay_entrypoint")
    fakes = load_callable("blackvariant.examples.calendar_fakes:make_fake_world")
    expected_answers = {
        "calendar_scenario.yaml": "Booked Dr. Rao on 2026-01-06 at 09:00.",
        "calendar_scenario_no_slots.yaml": "No available slots for Dr. Rao on 2026-01-07.",
    }
    for name, expected in expected_answers.items():
        scenario = parse_scenario_yaml((EXAMPLES / name).read_bytes())
        result = run_scenario(scenario, agent=agent, fakes_factory=fakes)
        assert result.passed is True
        assert result.status == "ok"
        assert result.error is None
        assert result.final_answer == expected
        assert [check.passed for check in result.checks] == [True] * len(result.checks)
        assert result.flags == []
