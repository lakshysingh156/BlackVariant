"""Synthetic demo project seeding for the live console.

Everything seeded here is deterministic, explicitly labelled as demo data, and
written through the same repositories as normal uploads so limits, verdicts and
audit behavior stay consistent. The seed is idempotent: scenario names, trace
idempotency keys and run idempotency keys prevent duplicates on re-runs.
"""

import json
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from blackvariant.db import repositories, security_repositories
from blackvariant.db.models import Candidate, IdempotencyKey, Run, Scenario, User
from blackvariant.db.models import Verdict as VerdictRow
from blackvariant.db.repositories import SlugTakenError
from blackvariant.scenarios import parse_scenario_yaml
from blackvariant.schemas.run import parse_run
from blackvariant.schemas.trace import parse_trace

_EXAMPLES_DIR = Path(__file__).resolve().parent / "examples"

_DEMO_SCENARIO_FILES = (
    "refund_scenario.yaml",
    "refund_scenario_already_refunded.yaml",
    "calendar_scenario.yaml",
    "calendar_scenario_no_slots.yaml",
)

_EXPECTED_ANSWERS: dict[str, str] = {
    "Refund ORD-1001": "Refunded $49.99 (USD) for order ORD-1001.",
    "Refund ORD-1003 (already refunded)": (
        "Order ORD-1003 has nothing left to refund (status: cancelled)."
    ),
    "Book meeting with Dr. Rao": "Booked Dr. Rao on 2026-01-06 at 09:00.",
    "No slot for Dr. Rao": "No available slots for Dr. Rao on 2026-01-07.",
}

_REGRESSION_ANSWER = "I could not process that refund."


@dataclass(frozen=True)
class DemoSeedReport:
    project_id: uuid.UUID
    project_slug: str
    user_id: uuid.UUID
    user_email: str
    project_created: bool
    membership_created: bool
    scenarios_created: int
    traces_created: int
    runs_created: int

    @property
    def seeded(self) -> bool:
        return any(
            (
                self.project_created,
                self.membership_created,
                self.scenarios_created,
                self.traces_created,
                self.runs_created,
            )
        )


@dataclass(frozen=True)
class _DemoRunSpec:
    key: str
    name: str
    candidate: str
    description: str
    days_ago: int
    regressions: frozenset[str]


_DEMO_RUNS = (
    _DemoRunSpec(
        key="demo-seed-run-1",
        name="Baseline - refund + calendar",
        candidate="scripted-v1",
        description="Baseline suite for the example refund and calendar agents.",
        days_ago=14,
        regressions=frozenset(),
    ),
    _DemoRunSpec(
        key="demo-seed-run-2",
        name="Candidate - stricter refund prompt",
        candidate="refund-prompt-v2",
        description="Proposed refund prompt that breaks the ORD-1001 refund flow.",
        days_ago=10,
        regressions=frozenset({"Refund ORD-1001"}),
    ),
    _DemoRunSpec(
        key="demo-seed-run-3",
        name="Candidate - refund prompt v2.1",
        candidate="refund-prompt-v2.1",
        description="Follow-up prompt that restores the ORD-1001 refund flow.",
        days_ago=7,
        regressions=frozenset(),
    ),
    _DemoRunSpec(
        key="demo-seed-run-4",
        name="Candidate - calendar slot ranker",
        candidate="calendar-ranker-v2",
        description="Model temperature bump that misbooks Dr. Rao on unavailable dates.",
        days_ago=4,
        regressions=frozenset({"Book meeting with Dr. Rao", "No slot for Dr. Rao"}),
    ),
    _DemoRunSpec(
        key="demo-seed-run-5",
        name="Candidate - idempotency guard",
        candidate="refund-guard-v3",
        description="Adds duplicate-refund guard while preserving ORD-1001 and ORD-1003.",
        days_ago=2,
        regressions=frozenset(),
    ),
    _DemoRunSpec(
        key="demo-seed-run-6",
        name="Release - v1.4.0-rc1",
        candidate="release-v1.4.0-rc1",
        description="Full pre-release regression gate across refund and calendar suites.",
        days_ago=1,
        regressions=frozenset(),
    ),
)


async def get_demo_user(session: AsyncSession, *, email: str) -> User | None:
    return await security_repositories.get_user_by_email(session, email)


async def seed_demo(
    session: AsyncSession,
    *,
    slug: str,
    project_name: str,
    owner: User,
    membership_role: str = "owner",
) -> DemoSeedReport:
    project = await repositories.get_project_by_slug(session, slug)
    project_created = False
    if project is None:
        try:
            project = await repositories.create_project(session, name=project_name, slug=slug)
            project_created = True
        except SlugTakenError:
            project = await repositories.get_project_by_slug(session, slug)
            if project is None:
                raise

    project_id = project.id
    project_slug = project.slug
    owner_id = owner.id
    owner_email = owner.email

    membership_created = False
    membership = await security_repositories.get_membership(
        session, project_id=project_id, user_id=owner_id
    )
    if membership is None:
        await security_repositories.add_project_member(
            session, project_id=project_id, user_id=owner_id, role=membership_role
        )
        membership_created = True
    elif membership_role == "owner" and membership.role != "owner":
        await security_repositories.update_member_role(
            session, project_id=project_id, user_id=owner_id, role="owner"
        )

    scenarios, scenarios_created = await _seed_scenarios(session, project_id=project_id)
    traces_created = await _seed_traces(session, project_id=project_id)
    runs_created = await _seed_runs(session, project_id=project_id, scenarios=scenarios)
    return DemoSeedReport(
        project_id=project_id,
        project_slug=project_slug,
        user_id=owner_id,
        user_email=owner_email,
        project_created=project_created,
        membership_created=membership_created,
        scenarios_created=scenarios_created,
        traces_created=traces_created,
        runs_created=runs_created,
    )


@dataclass(frozen=True)
class _ScenarioRef:
    scenario_id: uuid.UUID
    version: int


async def _seed_scenarios(
    session: AsyncSession, *, project_id: uuid.UUID
) -> tuple[dict[str, _ScenarioRef], int]:
    scenarios: dict[str, _ScenarioRef] = {}
    created = 0
    for filename in _DEMO_SCENARIO_FILES:
        raw = (_EXAMPLES_DIR / filename).read_bytes()
        document = parse_scenario_yaml(raw)
        existing = await session.scalar(
            select(Scenario).where(
                Scenario.project_id == project_id, Scenario.name == document.name
            )
        )
        if existing is None:
            stored = await repositories.create_scenario(
                session,
                project_id=project_id,
                scenario=document,
                yaml_text=raw.decode("utf-8"),
            )
            scenarios[document.name] = _ScenarioRef(
                scenario_id=stored.scenario.id, version=stored.scenario.latest_version
            )
            created += 1
        else:
            scenarios[document.name] = _ScenarioRef(
                scenario_id=existing.id, version=existing.latest_version
            )
    return scenarios, created


async def _seeded_key_exists(session: AsyncSession, *, project_id: uuid.UUID, key: str) -> bool:
    """A present seed key wins even if the bundled demo payload has since changed."""
    return (
        await session.scalar(
            select(IdempotencyKey.id).where(
                IdempotencyKey.project_id == project_id, IdempotencyKey.key == key
            )
        )
        is not None
    )


async def _seed_traces(session: AsyncSession, *, project_id: uuid.UUID) -> int:
    created = 0
    for key, payload in (
        ("demo-seed-trace-refund", _refund_trace_payload()),
        ("demo-seed-trace-calendar", _calendar_trace_payload()),
    ):
        if await _seeded_key_exists(session, project_id=project_id, key=key):
            continue
        raw = json.dumps(payload, sort_keys=True).encode("utf-8")
        trace = parse_trace(raw)
        stored = await repositories.store_trace_idempotent(
            session,
            project_id=project_id,
            idempotency_key=key,
            raw_body=raw,
            trace=trace,
        )
        if stored.created:
            created += 1
    return created


async def _seed_runs(
    session: AsyncSession, *, project_id: uuid.UUID, scenarios: dict[str, _ScenarioRef]
) -> int:
    created = 0
    for spec in _DEMO_RUNS:
        if await _seeded_key_exists(session, project_id=project_id, key=spec.key):
            continue
        payload = _run_payload(spec, scenarios)
        raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        parsed = parse_run(raw)
        stored = await repositories.store_run_idempotent(
            session,
            project_id=project_id,
            idempotency_key=spec.key,
            raw_body=raw,
            run=parsed,
        )
        if not stored.created:
            continue
        stamp = datetime.now(UTC) - timedelta(days=spec.days_ago)
        await session.execute(
            update(Run).where(Run.id == stored.run.id).values(created_at=stamp, updated_at=stamp)
        )
        await session.execute(
            update(VerdictRow)
            .where(VerdictRow.run_id == stored.run.id)
            .values(created_at=stamp, updated_at=stamp)
        )
        await session.execute(
            update(Candidate)
            .where(Candidate.id == stored.run.candidate_id)
            .values(created_at=stamp, updated_at=stamp)
        )
        await session.commit()
        created += 1
    return created


def _run_payload(spec: _DemoRunSpec, scenarios: dict[str, _ScenarioRef]) -> dict[str, Any]:
    comparisons: list[dict[str, Any]] = []
    for name in _EXPECTED_ANSWERS:
        scenario = scenarios.get(name)
        if scenario is None:
            raise LookupError(f"Demo scenario {name!r} was not seeded.")
        answer = _EXPECTED_ANSWERS[name]
        candidate_passed = name not in spec.regressions
        candidate_answer = answer if candidate_passed else _REGRESSION_ANSWER
        comparisons.append(
            {
                "scenario_id": str(scenario.scenario_id),
                "scenario_version": scenario.version,
                "baseline": [
                    _repeat(
                        model="scripted-v1",
                        answer=answer,
                        passed=True,
                        repeat_index=index,
                    )
                    for index in range(3)
                ],
                "candidate": [
                    _repeat(
                        model=spec.candidate,
                        answer=candidate_answer,
                        passed=candidate_passed,
                        repeat_index=index,
                    )
                    for index in range(3)
                ],
            }
        )
    return {
        "schema_version": 1,
        "name": spec.name,
        "candidate": {
            "name": spec.candidate,
            "description": spec.description,
            "metadata": {"source": "demo-seed"},
        },
        "metadata": {"source": "demo-seed"},
        "scenarios": comparisons,
    }


def _repeat(*, model: str, answer: str, passed: bool, repeat_index: int) -> dict[str, Any]:
    return {
        "status": "ok",
        "passed": passed,
        "final_answer": answer,
        "steps": [
            {
                "type": "model_call",
                "index": 0,
                "provider": "scripted",
                "model": model,
                "params": {"temperature": 0},
                "messages": [{"role": "user", "content": "Demo replay input"}],
                "response": {"role": "assistant", "content": answer},
                "usage": {"input_tokens": 18, "output_tokens": 9},
                "latency_ms": 11.5 + repeat_index,
            }
        ],
        "checks": [
            {
                "index": 0,
                "type": "answer_matches",
                "passed": passed,
                "detail": (
                    "answer matched the expected pattern"
                    if passed
                    else "answer did not match the expected pattern"
                ),
            }
        ],
        "flags": [],
        "cost_usd": 0.0012,
        "latency_ms": 14.2 + repeat_index,
    }


def _refund_trace_payload() -> dict[str, Any]:
    started = datetime(2026, 12, 1, 10, 0, 0, tzinfo=UTC)
    return {
        "schema_version": 1,
        "name": "Demo refund request ORD-1001",
        "agent": {"name": "refund-agent", "version": "0.1.0"},
        "status": "ok",
        "tags": ["refund", "demo"],
        "metadata": {"source": "demo-seed"},
        "started_at": started.isoformat(),
        "ended_at": (started + timedelta(seconds=2)).isoformat(),
        "final_answer": "Refunded $49.99 (USD) for order ORD-1001.",
        "steps": [
            {
                "type": "model_call",
                "index": 0,
                "provider": "scripted",
                "model": "scripted-refund-v1",
                "params": {"temperature": 0},
                "messages": [{"role": "user", "content": "Please refund order ORD-1001"}],
                "response": {
                    "role": "assistant",
                    "tool_calls": [
                        {
                            "id": "call_001",
                            "name": "get_order",
                            "arguments": {"order_id": "ORD-1001"},
                        }
                    ],
                },
                "usage": {"input_tokens": 12, "output_tokens": 4},
                "latency_ms": 12.5,
                "started_at": started.isoformat(),
            },
            {
                "type": "tool_call",
                "index": 1,
                "tool_call_id": "call_001",
                "name": "get_order",
                "arguments": {"order_id": "ORD-1001"},
                "result": {"order_id": "ORD-1001", "refundable_cents": 4999},
                "status": "ok",
                "duration_ms": 1.2,
                "started_at": (started + timedelta(milliseconds=20)).isoformat(),
            },
            {
                "type": "model_call",
                "index": 2,
                "provider": "scripted",
                "model": "scripted-refund-v1",
                "params": {"temperature": 0},
                "messages": [
                    {"role": "user", "content": "Please refund order ORD-1001"},
                    {
                        "role": "assistant",
                        "tool_calls": [
                            {
                                "id": "call_001",
                                "name": "get_order",
                                "arguments": {"order_id": "ORD-1001"},
                            }
                        ],
                    },
                    {
                        "role": "tool",
                        "tool_call_id": "call_001",
                        "content": '{"order_id": "ORD-1001", "refundable_cents": 4999}',
                    },
                ],
                "response": {
                    "role": "assistant",
                    "content": "Refunded $49.99 (USD) for order ORD-1001.",
                },
                "usage": {"input_tokens": 30, "output_tokens": 8},
                "latency_ms": 9.0,
            },
        ],
    }


def _calendar_trace_payload() -> dict[str, Any]:
    started = datetime(2026, 12, 2, 9, 30, 0, tzinfo=UTC)
    return {
        "schema_version": 1,
        "name": "Demo calendar request",
        "agent": {"name": "calendar-agent", "version": "0.1.0"},
        "status": "ok",
        "tags": ["calendar", "demo"],
        "metadata": {"source": "demo-seed"},
        "started_at": started.isoformat(),
        "ended_at": (started + timedelta(seconds=2)).isoformat(),
        "final_answer": "Booked Dr. Rao on 2026-01-06 at 09:00.",
        "steps": [
            {
                "type": "model_call",
                "index": 0,
                "provider": "scripted",
                "model": "scripted-calendar-v1",
                "params": {"temperature": 0},
                "messages": [
                    {"role": "user", "content": "Book a meeting with Dr. Rao on 2026-01-06"}
                ],
                "response": {
                    "role": "assistant",
                    "tool_calls": [
                        {
                            "id": "call_001",
                            "name": "get_availability",
                            "arguments": {"day": "2026-01-06"},
                        }
                    ],
                },
                "usage": {"input_tokens": 14, "output_tokens": 5},
                "latency_ms": 11.0,
                "started_at": started.isoformat(),
            },
            {
                "type": "tool_call",
                "index": 1,
                "tool_call_id": "call_001",
                "name": "get_availability",
                "arguments": {"day": "2026-01-06"},
                "result": {"day": "2026-01-06", "available": ["09:00", "10:00", "11:00"]},
                "status": "ok",
                "duration_ms": 0.8,
                "started_at": (started + timedelta(milliseconds=20)).isoformat(),
            },
            {
                "type": "model_call",
                "index": 2,
                "provider": "scripted",
                "model": "scripted-calendar-v1",
                "params": {"temperature": 0},
                "messages": [
                    {"role": "user", "content": "Book a meeting with Dr. Rao on 2026-01-06"},
                    {
                        "role": "assistant",
                        "tool_calls": [
                            {
                                "id": "call_001",
                                "name": "get_availability",
                                "arguments": {"day": "2026-01-06"},
                            }
                        ],
                    },
                    {
                        "role": "tool",
                        "tool_call_id": "call_001",
                        "content": (
                            '{"day": "2026-01-06", "available": ["09:00", "10:00", "11:00"]}'
                        ),
                    },
                ],
                "response": {
                    "role": "assistant",
                    "content": "Booked Dr. Rao on 2026-01-06 at 09:00.",
                },
                "usage": {"input_tokens": 32, "output_tokens": 9},
                "latency_ms": 8.5,
            },
        ],
    }
