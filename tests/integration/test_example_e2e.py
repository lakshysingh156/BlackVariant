"""Full loop: example refund agent -> SDK recorder -> upload API -> stored trace."""

from collections.abc import Mapping
from typing import Any

import pytest
from fastapi.testclient import TestClient

import blackvariant.sdk as bv
from blackvariant.examples import refund_agent
from tests.integration.helpers import SeededProject

pytestmark = pytest.mark.integration


class _TestClientPoster:
    """Adapts FastAPI's TestClient to the SDK uploader's post interface."""

    def __init__(self, client: TestClient) -> None:
        self._client = client

    def post(self, url: str, *, json: Mapping[str, Any], headers: Mapping[str, str]) -> Any:
        return self._client.post(url, json=json, headers=headers)


def test_refund_agent_trace_uploads_and_round_trips(
    api_client: TestClient, tenant_a: SeededProject
) -> None:
    refund_agent.reset_fake_data()
    recorder = refund_agent.make_recorder()
    with recorder.record(name="refund request", tags=["example"]) as run:
        outcome = refund_agent.run_refund_agent("Please refund order ORD-1001")
    result = recorder.finish(run)
    assert result.trace is not None
    poster = _TestClientPoster(api_client)

    stored = bv.upload_trace("http://testserver", tenant_a.api_key, result, client=poster)
    assert stored["project_id"] == tenant_a.project_id
    assert stored["step_count"] == 5
    assert stored["final_answer"] == "Refunded $49.99 (USD) for order ORD-1001."
    assert stored["name"] == "refund request"
    assert stored["agent_name"] == "refund-agent"
    assert stored["model_provider"] == "scripted"
    assert stored["trace"]["steps"] == result.trace["steps"]

    headers = {"Authorization": f"Bearer {tenant_a.api_key}"}
    fetched = api_client.get(f"/v1/traces/{stored['id']}", headers=headers)
    assert fetched.status_code == 200
    assert fetched.json()["trace"]["steps"] == result.trace["steps"]
    assert fetched.json()["final_answer"] == outcome["answer"]

    replay = bv.upload_trace("http://testserver", tenant_a.api_key, result, client=poster)
    assert replay["id"] == stored["id"]
    listing = api_client.get("/v1/traces", headers=headers).json()
    assert len(listing["items"]) == 1
