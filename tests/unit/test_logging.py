import json
from typing import Any

import pytest
import structlog

from blackvariant.logging import configure_logging, get_logger
from blackvariant.redaction import REDACTED


def _last_record(capsys: pytest.CaptureFixture[str]) -> dict[str, Any]:
    lines = [line for line in capsys.readouterr().out.splitlines() if line.strip()]
    assert lines, "expected at least one log line"
    record: dict[str, Any] = json.loads(lines[-1])
    return record


def test_records_are_json_with_level_timestamp_and_context(
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure_logging(level="info")
    structlog.contextvars.bind_contextvars(request_id="req-42")
    try:
        get_logger("test").info("order.refunded", order_id=1024)
    finally:
        structlog.contextvars.unbind_contextvars("request_id")

    record = _last_record(capsys)

    assert record["event"] == "order.refunded"
    assert record["level"] == "info"
    assert record["request_id"] == "req-42"
    assert record["order_id"] == 1024
    assert record["timestamp"].endswith("Z")


def test_secrets_are_redacted_before_the_line_is_written(
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure_logging(level="info")
    logger = get_logger("test")

    logger.info(
        "upstream.call",
        api_key="bv_abcdefghijklmnopqrstuvwx",
        headers={"Authorization": "Bearer abcdefghijklmnop"},
        note="using sk-1234567890abcdefghij",
    )

    record = _last_record(capsys)
    raw_line = json.dumps(record)

    assert record["api_key"] == REDACTED
    assert record["headers"]["Authorization"] == REDACTED
    assert record["note"] == f"using {REDACTED}"
    assert "abcdefghijklmnopqrstuvwx" not in raw_line
    assert "sk-1234567890" not in raw_line


def test_debug_lines_are_filtered_out_at_info(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging(level="info")
    logger = get_logger("test")

    logger.debug("noise.hidden")
    logger.info("signal.visible")

    output = capsys.readouterr().out
    assert "noise.hidden" not in output
    assert "signal.visible" in output


def test_tracebacks_are_scrubbed(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging(level="info")
    logger = get_logger("test")

    try:
        raise RuntimeError("upstream rejected key sk-1234567890abcdefghij")
    except RuntimeError:
        logger.error("upstream.failed", exc_info=True)

    output = capsys.readouterr().out
    assert "RuntimeError" in output
    assert "sk-1234567890abcdefghij" not in output
    assert REDACTED in output


@pytest.mark.parametrize("level", ["debug", "warning", "error"])
def test_every_level_configures_cleanly(level: str) -> None:
    configure_logging(level=level)
