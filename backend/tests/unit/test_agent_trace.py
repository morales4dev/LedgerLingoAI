import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from agents import function_tool

from ledgerlingo.agent import run_agent


def _tool_call(
    name: str,
    call_id: str,
    arguments: dict[str, str],
) -> SimpleNamespace:
    return SimpleNamespace(
        id=call_id,
        function=SimpleNamespace(name=name, arguments=json.dumps(arguments)),
    )


def _response(
    content: str | None = None,
    tool_calls: tuple[SimpleNamespace, ...] = (),
    *,
    usage: SimpleNamespace | None = None,
    reasoning_summary: str | None = None,
) -> SimpleNamespace:
    message = SimpleNamespace(content=content, tool_calls=list(tool_calls) or None)
    if reasoning_summary is not None:
        message.reasoning_summary = reasoning_summary
    return SimpleNamespace(
        choices=[SimpleNamespace(message=message)],
        usage=usage,
        model="test-model",
    )


@function_tool
async def lookup_metric(term: str) -> dict[str, str]:
    """Look up a metric."""
    return {"metric": term}


@function_tool
async def resolve_period(period: str) -> dict[str, str]:
    """Resolve a reporting period."""
    return {"period": period}


def _event_data(events: list[object], name: str) -> dict[str, object]:
    event = next(event for event in events if getattr(event, "name") == name)
    return event.data


def test_run_agent_traces_order_fingerprints_counters_and_usage() -> None:
    responses = (
        _response(
            "I will resolve the metric and period.",
            (
                _tool_call("lookup_metric", "call-1", {"term": "EBITDA"}),
                _tool_call("resolve_period", "call-2", {"period": "Q1 2024"}),
            ),
            usage=SimpleNamespace(prompt_tokens=10, completion_tokens=4),
            reasoning_summary="Resolve the requested metric and reporting period.",
        ),
        _response(
            '{"kind":"query"}',
            usage=SimpleNamespace(prompt_tokens=20, completion_tokens=6),
        ),
    )
    client = AsyncMock(side_effect=responses)
    settings = SimpleNamespace(model_name="test-model")
    events: list[object] = []

    answer = asyncio.run(
        run_agent(
            "What was EBITDA in Q1 2024?",
            settings,
            client,
            tools=(lookup_metric, resolve_period),
            trace_sink=events.append,
        )
    )

    assert answer == '{"kind":"query"}'
    assert [event.name for event in events] == [
        "agent.started",
        "model.request",
        "model.response",
        "tool.started",
        "tool.completed",
        "tool.started",
        "tool.completed",
        "model.request",
        "model.response",
        "agent.completed",
    ]
    assert _event_data(events, "model.response")["reasoning_summary"] == (
        "Resolve the requested metric and reporting period."
    )
    completed = events[-1].data
    assert completed["model_turns"] == 2
    assert completed["tool_calls"] == 2
    assert completed["tool_calls_by_name"] == {
        "lookup_metric": 1,
        "resolve_period": 1,
    }
    assert completed["input_tokens"] == 30
    assert completed["output_tokens"] == 10

    started = events[0].data
    assert started["prompt_fingerprint"]
    assert started["model_fingerprint"]
    assert started["tool_schema_fingerprint"]


def test_run_agent_keeps_fingerprints_stable_and_marks_missing_usage() -> None:
    settings = SimpleNamespace(model_name="test-model")
    first_events: list[object] = []
    second_events: list[object] = []

    for events in (first_events, second_events):
        asyncio.run(
            run_agent(
                "Question?",
                settings,
                AsyncMock(return_value=_response("Answer")),
                trace_sink=events.append,
            )
        )

    first = first_events[0].data
    second = second_events[0].data
    assert first["prompt_fingerprint"] == second["prompt_fingerprint"]
    assert first["model_fingerprint"] == second["model_fingerprint"]
    assert first["tool_schema_fingerprint"] == second["tool_schema_fingerprint"]
    assert _event_data(first_events, "model.response")["reasoning_summary_status"] == (
        "unavailable"
    )
    completed = first_events[-1].data
    assert completed["input_tokens"] is None
    assert completed["output_tokens"] is None


def test_run_agent_traces_tool_failure_before_propagating() -> None:
    @function_tool
    async def broken_lookup(term: str) -> str:
        """Fail a lookup."""
        raise RuntimeError("lookup failed")

    events: list[object] = []
    client = AsyncMock(
        return_value=_response(
            tool_calls=(_tool_call("broken_lookup", "call-1", {"term": "EBITDA"}),)
        )
    )

    with pytest.raises(RuntimeError, match="lookup failed"):
        asyncio.run(
            run_agent(
                "What was EBITDA?",
                SimpleNamespace(model_name="test-model"),
                client,
                tools=(broken_lookup,),
                trace_sink=events.append,
            )
        )

    assert [event.name for event in events][-2:] == ["tool.failed", "agent.failed"]
