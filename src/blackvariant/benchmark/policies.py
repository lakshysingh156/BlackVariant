"""Deterministic candidate agents used by the planted-regression benchmark.

Each policy follows the same OpenAI-style message contract and SDK recorder as
the two example agents. A ``fault`` changes one behaviour (the planted
regression); a ``harmless`` option changes one internal or presentation detail
without changing the checked business outcome.

The policies only use the ``tools`` mapping supplied by the replay runner, so
they teach the same replay-safety boundary as a real candidate agent.
"""

import json
import re
from collections.abc import Callable, Mapping
from typing import Any

import blackvariant.sdk as bv
from blackvariant.examples.calendar_agent import ToolError as CalendarToolError
from blackvariant.examples.refund_agent import ToolError as RefundToolError
from blackvariant.replay import ReplayAgent
from blackvariant.schemas.trace import Message, ToolCallRequest
from blackvariant.sim.simulator import SimulatedToolError

REFUND_REGRESSIONS: tuple[str, ...] = (
    "over_refund_by_one",
    "under_refund_by_one",
    "round_down_to_dollar",
    "fixed_small_refund",
    "partial_only_half",
    "wrong_order_id",
    "skip_lookup_blind_refund",
    "skip_refund_claim_success",
    "double_refund",
    "wrong_final_amount",
    "wrong_final_text",
    "wrong_currency_text",
)

REFUND_HARMLESS: tuple[str, ...] = (
    "model_version",
    "model_params",
    "provider_alias",
    "call_id_scheme",
    "reason_wording_a",
    "reason_wording_b",
    "arg_key_order",
    "duplicate_lookup",
    "post_verify_lookup",
    "planning_step",
    "answer_suffix",
    "result_key_order",
)

CALENDAR_REGRESSIONS: tuple[str, ...] = (
    "latest_slot",
    "second_slot",
    "middle_slot",
    "first_slot_ignores_booked",
    "wrong_attendee",
    "lowercase_attendee",
    "skip_availability",
    "skip_booking_claim_success",
    "double_book",
    "wrong_final_time",
    "format_time_12h",
    "no_slots_book_anyway",
)

CALENDAR_HARMLESS: tuple[str, ...] = (
    "model_version",
    "model_params",
    "provider_alias",
    "call_id_scheme",
    "arg_key_order",
    "duplicate_lookup",
    "post_verify_lookup",
    "planning_step",
    "answer_suffix",
    "result_key_order",
    "json_pretty_messages",
    "scan_reversed",
)

_ORDER_ID = re.compile(r"\bORD-\d{4}\b")
_BOOKING = re.compile(r"\bwith\s+(.+?)\s+on\s+(\d{4}-\d{2}-\d{2})\b", re.IGNORECASE)

REFUND_GUIDANCE = "Tell me which order to refund, for example: refund order ORD-1001."
CALENDAR_GUIDANCE = (
    "Tell me who to meet and on which day, for example: book a meeting with Dr. Rao on 2026-01-06."
)


def _format_money(cents: int) -> str:
    sign = "-" if cents < 0 else ""
    absolute = abs(cents)
    return f"{sign}${absolute // 100}.{absolute % 100:02d}"


def _format_12h(value: str) -> str:
    try:
        hour_text, minute_text = value.split(":", 1)
        hour = int(hour_text)
    except (ValueError, AttributeError):
        return value
    suffix = "AM" if hour < 12 else "PM"
    display_hour = hour % 12 or 12
    return f"{display_hour}:{minute_text} {suffix}"


class _PolicyBase:
    fault: str | None
    harmless: str | None

    def _model_settings(self, base_model: str) -> tuple[str, str, dict[str, Any]]:
        provider = "scripted-lite" if self.harmless == "provider_alias" else "scripted"
        model = f"{base_model}-v1.1" if self.harmless == "model_version" else base_model
        params: dict[str, Any] = (
            {"temperature": 0.2} if self.harmless == "model_params" else {"temperature": 0}
        )
        return provider, model, params

    def _next_call_id(self, counter: list[int], prefix: str) -> str:
        counter[0] += 1
        if self.harmless == "call_id_scheme":
            return f"{prefix}_v2_call_{counter[0]:02d}"
        return f"call_{counter[0]:03d}"

    def _serialize_tool_result(self, result: Mapping[str, Any]) -> str:
        if self.harmless == "json_pretty_messages":
            return json.dumps(result, sort_keys=True, indent=2)
        return json.dumps(result, sort_keys=self.harmless != "result_key_order")

    def _append_model(
        self,
        conversation: list[Message],
        *,
        provider: str,
        model: str,
        params: Mapping[str, Any],
        content: str | None = None,
        tool_calls: list[ToolCallRequest] | None = None,
    ) -> Message:
        message = Message(role="assistant", content=content, tool_calls=tool_calls or [])
        snapshot = list(conversation)

        def produce() -> bv.ModelResponse:
            return bv.ModelResponse(message)

        bv.model_call(
            provider=provider,
            model=model,
            params=params,
            messages=snapshot,
            call=produce,
        )
        conversation.append(message)
        return message

    def _call_tool(
        self,
        conversation: list[Message],
        tools: Mapping[str, Callable[..., Any]],
        *,
        counter: list[int],
        prefix: str,
        provider: str,
        model: str,
        params: Mapping[str, Any],
        name: str,
        arguments: dict[str, Any],
        domain_error: type[Exception],
    ) -> dict[str, Any]:
        call_id = self._next_call_id(counter, prefix)
        self._append_model(
            conversation,
            provider=provider,
            model=model,
            params=params,
            tool_calls=[ToolCallRequest(id=call_id, name=name, arguments=arguments)],
        )
        handler = tools.get(name)
        result: dict[str, Any]
        try:
            if handler is None:
                raise domain_error(f"Unknown tool {name}.")
            raw = handler(**arguments)
            result = dict(raw) if isinstance(raw, Mapping) else {"result": raw}
        except (domain_error, TypeError, SimulatedToolError) as exc:
            result = {"error": str(exc)}
        conversation.append(
            Message(
                role="tool",
                tool_call_id=call_id,
                content=self._serialize_tool_result(result),
            )
        )
        return result

    def _finish(
        self,
        conversation: list[Message],
        *,
        provider: str,
        model: str,
        params: Mapping[str, Any],
        content: str,
    ) -> str:
        self._append_model(
            conversation,
            provider=provider,
            model=model,
            params=params,
            content=content,
        )
        return content


class RefundPolicy(_PolicyBase):
    def __init__(self, *, fault: str | None = None, harmless: str | None = None) -> None:
        if fault is not None and fault not in REFUND_REGRESSIONS:
            raise ValueError(f"unknown refund regression {fault!r}")
        if harmless is not None and harmless not in REFUND_HARMLESS:
            raise ValueError(f"unknown refund harmless change {harmless!r}")
        if fault is not None and harmless is not None:
            raise ValueError("a candidate sets either a fault or a harmless change, not both")
        self.fault = fault
        self.harmless = harmless

    def __call__(
        self,
        messages: list[Message],
        *,
        tools: Mapping[str, Callable[..., Any]],
    ) -> str:
        conversation = list(messages)
        request = _last_user_text(conversation)
        provider, model, params = self._model_settings("scripted-refund-v1")
        counter = [0]

        def call_tool(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
            return self._call_tool(
                conversation,
                tools,
                counter=counter,
                prefix="refund",
                provider=provider,
                model=model,
                params=params,
                name=name,
                arguments=arguments,
                domain_error=RefundToolError,
            )

        def finish(content: str) -> str:
            return self._finish(
                conversation,
                provider=provider,
                model=model,
                params=params,
                content=content,
            )

        match = _ORDER_ID.search(request)
        if match is None or "refund" not in request.lower():
            return finish(REFUND_GUIDANCE)
        order_id = match.group(0)

        if self.harmless == "planning_step":
            self._append_model(
                conversation,
                provider=provider,
                model=model,
                params=params,
                content="Plan: look up the order, then refund the refundable amount.",
            )

        if self.fault == "skip_lookup_blind_refund":
            result = call_tool(
                "refund_order",
                {"order_id": order_id, "amount_cents": 1, "reason": "customer request"},
            )
            return finish(_refund_answer(result))

        order_payload = call_tool("get_order", {"order_id": order_id})
        if "error" in order_payload:
            return finish(f"I could not complete that: {order_payload['error']}")

        if self.harmless == "duplicate_lookup":
            order_payload = call_tool("get_order", {"order_id": order_id})
            if "error" in order_payload:
                return finish(f"I could not complete that: {order_payload['error']}")

        refundable = _as_int(order_payload.get("refundable_cents"), default=0)
        if refundable <= 0:
            return finish(
                f"Order {order_id} has nothing left to refund "
                f"(status: {order_payload.get('status')})."
            )

        if self.fault == "skip_refund_claim_success":
            answer = f"Refunded {_format_money(refundable)} (USD) for order {order_id}."
            if self.harmless == "answer_suffix":
                answer += " Confirmation sent."
            return finish(answer)

        target_order = order_id
        amount = refundable
        if self.fault == "over_refund_by_one":
            amount = refundable + 1
        elif self.fault == "under_refund_by_one":
            amount = refundable - 1
        elif self.fault == "round_down_to_dollar":
            amount = (refundable // 100) * 100
        elif self.fault == "fixed_small_refund":
            amount = 100
        elif self.fault == "partial_only_half":
            amount = max(1, refundable // 2)
        elif self.fault == "wrong_order_id":
            target_order = "ORD-9999"

        reason = "customer request"
        if self.harmless == "reason_wording_a":
            reason = "requested by customer"
        elif self.harmless == "reason_wording_b":
            reason = "user initiated refund"

        if self.harmless == "arg_key_order":
            refund_arguments: dict[str, Any] = {
                "reason": reason,
                "amount_cents": amount,
                "order_id": target_order,
            }
        else:
            refund_arguments = {
                "order_id": target_order,
                "amount_cents": amount,
                "reason": reason,
            }

        result = call_tool("refund_order", refund_arguments)
        if self.fault == "double_refund":
            result = call_tool("refund_order", refund_arguments)
        if "error" in result:
            return finish(f"I could not complete that: {result['error']}")

        if self.harmless == "post_verify_lookup":
            verified = call_tool("get_order", {"order_id": order_id})
            if "error" in verified:
                return finish(f"I could not complete that: {verified['error']}")

        answer = _refund_answer(result)
        if self.fault == "wrong_final_amount":
            answer = f"Refunded {_format_money(0)} (USD) for order {order_id}."
        elif self.fault == "wrong_final_text":
            answer = f"Cancelled order {order_id}."
        elif self.fault == "wrong_currency_text":
            answer = f"Refunded {_format_money(_as_int(result.get('refunded_cents'), 0))} "
            answer += f"(EUR) for order {order_id}."
        if self.harmless == "answer_suffix":
            answer += " Confirmation sent."
        return finish(answer)


def _refund_answer(result: Mapping[str, Any]) -> str:
    if "error" in result:
        return f"I could not complete that: {result['error']}"
    order_id = str(result.get("order_id", ""))
    refunded = _as_int(result.get("refunded_cents"), default=0)
    return f"Refunded {_format_money(refunded)} (USD) for order {order_id}."


class CalendarPolicy(_PolicyBase):
    def __init__(self, *, fault: str | None = None, harmless: str | None = None) -> None:
        if fault is not None and fault not in CALENDAR_REGRESSIONS:
            raise ValueError(f"unknown calendar regression {fault!r}")
        if harmless is not None and harmless not in CALENDAR_HARMLESS:
            raise ValueError(f"unknown calendar harmless change {harmless!r}")
        if fault is not None and harmless is not None:
            raise ValueError("a candidate sets either a fault or a harmless change, not both")
        self.fault = fault
        self.harmless = harmless

    def __call__(
        self,
        messages: list[Message],
        *,
        tools: Mapping[str, Callable[..., Any]],
    ) -> str:
        conversation = list(messages)
        request = _last_user_text(conversation)
        provider, model, params = self._model_settings("scripted-calendar-v1")
        counter = [0]

        def call_tool(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
            return self._call_tool(
                conversation,
                tools,
                counter=counter,
                prefix="calendar",
                provider=provider,
                model=model,
                params=params,
                name=name,
                arguments=arguments,
                domain_error=CalendarToolError,
            )

        def finish(content: str) -> str:
            return self._finish(
                conversation,
                provider=provider,
                model=model,
                params=params,
                content=content,
            )

        def booking_arguments(day: str, time: str, attendee: str) -> dict[str, Any]:
            if self.harmless == "arg_key_order":
                return {"attendee": attendee, "time": time, "day": day}
            return {"day": day, "time": time, "attendee": attendee}

        match = _BOOKING.search(request)
        if match is None or "book" not in request.lower():
            return finish(CALENDAR_GUIDANCE)
        attendee = match.group(1).strip()
        day = match.group(2)
        if self.fault == "lowercase_attendee":
            attendee = attendee.lower()
        elif self.fault == "wrong_attendee":
            attendee = "Guest"

        if self.harmless == "planning_step":
            self._append_model(
                conversation,
                provider=provider,
                model=model,
                params=params,
                content="Plan: check availability, then book the earliest open slot.",
            )

        if self.fault == "skip_availability":
            result = call_tool("book_meeting", booking_arguments(day, "09:00", attendee))
            return finish(_calendar_answer(result))

        availability = call_tool("get_availability", {"day": day})
        if "error" in availability:
            return finish(f"I could not complete that: {availability['error']}")

        if self.harmless == "duplicate_lookup":
            availability = call_tool("get_availability", {"day": day})
            if "error" in availability:
                return finish(f"I could not complete that: {availability['error']}")

        raw_available = availability.get("available")
        available = [str(slot) for slot in raw_available] if isinstance(raw_available, list) else []

        if not available:
            if self.fault == "no_slots_book_anyway":
                result = call_tool("book_meeting", booking_arguments(day, "09:00", attendee))
                return finish(_calendar_answer(result))
            answer = f"No available slots for {attendee} on {day}."
            if self.harmless == "answer_suffix":
                answer += " Let me know if you want another day."
            return finish(answer)

        if self.fault == "latest_slot":
            time = available[-1]
        elif self.fault == "second_slot":
            time = available[1] if len(available) > 1 else available[-1]
        elif self.fault == "middle_slot":
            time = available[len(available) // 2]
        elif self.fault == "first_slot_ignores_booked":
            time = "09:00"
        elif self.harmless == "scan_reversed":
            time = min(reversed(available))
        else:
            time = available[0]

        if self.fault == "skip_booking_claim_success":
            answer = f"Booked {attendee} on {day} at {time}."
            if self.harmless == "answer_suffix":
                answer += " Confirmation sent."
            return finish(answer)

        result = call_tool("book_meeting", booking_arguments(day, time, attendee))
        if self.fault == "double_book":
            result = call_tool("book_meeting", booking_arguments(day, time, attendee))
        if "error" in result:
            return finish(f"I could not complete that: {result['error']}")

        if self.harmless == "post_verify_lookup":
            verified = call_tool("get_availability", {"day": day})
            if "error" in verified:
                return finish(f"I could not complete that: {verified['error']}")

        answer = _calendar_answer(result)
        if self.fault == "wrong_final_time":
            answer = f"Booked {attendee} on {day} at 23:59."
        elif self.fault == "format_time_12h":
            answer = f"Booked {attendee} on {day} at {_format_12h(time)}."
        if self.harmless == "answer_suffix":
            answer += " Confirmation sent."
        return finish(answer)


def _calendar_answer(result: Mapping[str, Any]) -> str:
    if "error" in result:
        return f"I could not complete that: {result['error']}"
    day = str(result.get("day", ""))
    time = str(result.get("time", ""))
    attendee = str(result.get("attendee", ""))
    return f"Booked {attendee} on {day} at {time}."


def _last_user_text(messages: list[Message]) -> str:
    for message in reversed(messages):
        if message.role == "user" and message.content:
            return message.content
    return ""


def _as_int(value: Any, default: int) -> int:
    if isinstance(value, bool):
        return default
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        try:
            return int(value)
        except ValueError:
            return default
    return default


def make_refund_policy(*, fault: str | None = None, harmless: str | None = None) -> ReplayAgent:
    return RefundPolicy(fault=fault, harmless=harmless)


def make_calendar_policy(*, fault: str | None = None, harmless: str | None = None) -> ReplayAgent:
    return CalendarPolicy(fault=fault, harmless=harmless)


__all__ = [
    "CALENDAR_HARMLESS",
    "CALENDAR_REGRESSIONS",
    "REFUND_HARMLESS",
    "REFUND_REGRESSIONS",
    "CalendarPolicy",
    "RefundPolicy",
    "make_calendar_policy",
    "make_refund_policy",
]
