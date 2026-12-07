import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from agents import ToolOutputText, function_tool
from agents.tool_context import ToolContext
from pydantic import BaseModel, field_validator

from ledgerlingo.agent import (
    AgentConfigurationError,
    AgentLoopLimitError,
    InvalidModelResponseError,
    run_agent,
)
from ledgerlingo.tracing import TraceEvent


def _tool_call(
    call_id: str = "call-1",
    name: str = "lookup",
    arguments: str = '{"key": "value"}',
) -> SimpleNamespace:
    return SimpleNamespace(
        id=call_id,
        function=SimpleNamespace(name=name, arguments=arguments),
    )


def _response(content: str | None = None, tool_calls: tuple = ()) -> SimpleNamespace:
    message = SimpleNamespace(content=content, tool_calls=list(tool_calls) or None)
    return SimpleNamespace(choices=[SimpleNamespace(message=message)])


def _model_client(*responses: SimpleNamespace) -> AsyncMock:
    return AsyncMock(side_effect=responses)


@function_tool
async def lookup(key: str) -> str:
    """Look up a value by key."""
    return f"found {key}"


def test_run_agent_returns_final_model_output() -> None:
    client = _model_client(_response("The answer is 42."))
    settings = SimpleNamespace(model_name="test-model")

    answer = asyncio.run(run_agent("What is the answer?", settings, client))

    assert answer == "The answer is 42."
    client.assert_awaited_once()


def test_run_agent_dispatches_decorated_tool_and_sends_result() -> None:
    client = _model_client(_response(tool_calls=(_tool_call(),)), _response("Found it."))
    settings = SimpleNamespace(model_name="test-model")

    answer = asyncio.run(run_agent("Find this value.", settings, client, tools=(lookup,)))

    assert answer == "Found it."
    calls = client.call_args_list
    advertised = calls[0].kwargs["tools"][0]["function"]
    assert advertised["name"] == "lookup"
    assert advertised["description"] == lookup.description
    assert advertised["parameters"] == lookup.params_json_schema
    assert calls[1].kwargs["messages"][-1] == {
        "role": "tool", "tool_call_id": "call-1", "content": "found value",
    }


def test_run_agent_converts_structured_text_tool_output() -> None:
    @function_tool
    async def text_tool(key: str) -> ToolOutputText:
        """Return text output."""
        return ToolOutputText(text=key)

    client = _model_client(
        _response(tool_calls=(_tool_call(name="text_tool"),)), _response("done")
    )
    asyncio.run(
        run_agent("Question?", SimpleNamespace(model_name="test-model"), client, tools=(text_tool,))
    )

    assert client.call_args_list[1].kwargs["messages"][-1]["content"] == "value"


def test_run_agent_passes_sdk_tool_context_and_serializes_dict() -> None:
    @function_tool
    async def contextual(ctx: ToolContext[None], key: str) -> dict[str, str]:
        """Return the input and call identifier."""
        return {"key": key, "call_id": ctx.tool_call_id}

    client = _model_client(
        _response(tool_calls=(_tool_call(name="contextual"),)), _response("done")
    )
    asyncio.run(
        run_agent("Question?", SimpleNamespace(model_name="test-model"), client, tools=(contextual,))
    )
    result = client.call_args_list[1].kwargs["messages"][-1]["content"]
    assert json.loads(result) == {"key": "value", "call_id": "call-1"}


def test_run_agent_rejects_invalid_model_responses() -> None:
    client = _model_client(SimpleNamespace(choices=[]))

    with pytest.raises(InvalidModelResponseError, match="no choices"):
        asyncio.run(run_agent("Question?", SimpleNamespace(model_name="test-model"), client))


@pytest.mark.parametrize("arguments", ['not-json', '{"key": 42}', "{}"])
def test_run_agent_validates_all_tool_calls_before_dispatching(arguments: str) -> None:
    handler = Mock()

    @function_tool
    async def tracked(key: str) -> str:
        """Track calls."""
        handler(key)
        return "ok"

    client = _model_client(
        _response(tool_calls=(
            _tool_call(name="tracked"),
            _tool_call(call_id="call-2", name="tracked", arguments=arguments),
        ))
    )

    with pytest.raises(InvalidModelResponseError):
        asyncio.run(
            run_agent("Question?", SimpleNamespace(model_name="test-model"), client, tools=(tracked,))
        )

    handler.assert_not_called()


def test_run_agent_checks_custom_pydantic_validation_before_any_dispatch() -> None:
    class Input(BaseModel):
        key: str

        @field_validator("key")
        @classmethod
        def must_be_valid(cls, value: str) -> str:
            if value != "valid":
                raise ValueError("invalid key")
            return value

    handler = Mock()

    @function_tool
    async def tracked(input: Input) -> str:
        """Track calls with validated inputs."""
        handler(input)
        return "ok"

    client = _model_client(
        _response(tool_calls=(
            _tool_call(name="tracked", arguments='{"input":{"key":"valid"}}'),
            _tool_call(
                call_id="call-2", name="tracked",
                arguments='{"input":{"key":"invalid"}}',
            ),
        ))
    )
    with pytest.raises(InvalidModelResponseError, match="invalid"):
        asyncio.run(
            run_agent("Question?", SimpleNamespace(model_name="test-model"), client, tools=(tracked,))
        )
    handler.assert_not_called()


def test_run_agent_rejects_unknown_tool() -> None:
    client = _model_client(_response(tool_calls=(_tool_call(name="unknown"),)))

    with pytest.raises(InvalidModelResponseError, match="unknown tool"):
        asyncio.run(
            run_agent("Question?", SimpleNamespace(model_name="test-model"), client, tools=(lookup,))
        )


def test_tool_failure_is_raised_not_returned_as_model_result() -> None:
    @function_tool
    async def broken(key: str) -> str:
        """Always fail."""
        raise RuntimeError("tool failed")

    client = _model_client(_response(tool_calls=(_tool_call(name="broken"),)))

    with pytest.raises(RuntimeError, match="tool failed"):
        asyncio.run(
            run_agent("Question?", SimpleNamespace(model_name="test-model"), client, tools=(broken,))
        )
    client.assert_awaited_once()


def test_run_agent_rejects_unsupported_runner_features() -> None:
    @function_tool(needs_approval=True)
    async def approval_tool(key: str) -> str:
        """Requires approval."""
        return key

    with pytest.raises(AgentConfigurationError, match="approval"):
        asyncio.run(
            run_agent(
                "Question?", SimpleNamespace(model_name="test-model"), _model_client(),
                tools=(approval_tool,),
            )
        )


def test_run_agent_enforces_tool_call_limit() -> None:
    client = _model_client(
        _response(tool_calls=(_tool_call(),)),
        _response(tool_calls=(_tool_call(call_id="call-2"),)),
    )

    with pytest.raises(AgentLoopLimitError, match="tool call limit"):
        asyncio.run(
            run_agent(
                "Question?", SimpleNamespace(model_name="test-model"),
                client, tools=(lookup,), max_tool_calls=1,
            )
        )


def test_run_agent_answers_after_using_full_tool_budget() -> None:
    client = _model_client(
        _response(tool_calls=tuple(_tool_call(call_id=f"call-{i}") for i in range(2))),
        _response(tool_calls=tuple(_tool_call(call_id=f"call-{i}") for i in range(2, 5))),
        _response("Final answer"),
    )

    answer = asyncio.run(
        run_agent(
            "Question?", SimpleNamespace(model_name="test-model"), client,
            tools=(lookup,), max_tool_calls=5, max_model_turns=3,
        )
    )

    assert answer == "Final answer"
    assert client.await_count == 3
    tool_messages = [
        message for message in client.call_args_list[-1].kwargs["messages"]
        if message["role"] == "tool"
    ]
    assert [message["tool_call_id"] for message in tool_messages] == [
        f"call-{i}" for i in range(5)
    ]


def test_run_agent_executes_final_turn_tools_without_an_extra_model_request() -> None:
    handler = Mock()

    @function_tool
    async def tracked(key: str) -> str:
        """Track calls."""
        handler(key)
        return "ok"

    client = _model_client(
        *(
            _response(tool_calls=(_tool_call(call_id=f"call-{i}", name="tracked"),))
            for i in range(3)
        ),
        _response("Unexpected fourth turn"),
    )
    events: list[TraceEvent] = []

    with pytest.raises(AgentLoopLimitError, match="model turn limit"):
        asyncio.run(
            run_agent(
                "Question?", SimpleNamespace(model_name="test-model"), client,
                tools=(tracked,), max_tool_calls=5, max_model_turns=3,
                trace_sink=events.append,
            )
        )

    assert client.await_count == 3
    assert handler.call_count == 3
    assert [event.name for event in events][-2:] == ["tool.completed", "agent.failed"]
    assert events[-1].data["model_turns"] == 3
    assert events[-1].data["tool_calls"] == 3


def test_run_agent_rejects_entire_batch_above_remaining_tool_budget() -> None:
    handler = Mock()

    @function_tool
    async def tracked(key: str) -> str:
        """Track calls."""
        handler(key)
        return "ok"

    client = _model_client(
        _response(tool_calls=(_tool_call(name="tracked"),)),
        _response(tool_calls=(
            _tool_call(call_id="call-2", name="tracked"),
            _tool_call(call_id="call-3", name="tracked"),
        )),
    )

    with pytest.raises(AgentLoopLimitError, match="tool call limit"):
        asyncio.run(
            run_agent(
                "Question?", SimpleNamespace(model_name="test-model"), client,
                tools=(tracked,), max_tool_calls=2, max_model_turns=3,
            )
        )

    assert client.await_count == 2
    assert handler.call_count == 1


@pytest.mark.parametrize("request_tool", [False, True])
def test_run_agent_allows_model_turn_with_zero_tool_budget(request_tool: bool) -> None:
    client = _model_client(
        _response(tool_calls=(_tool_call(),)) if request_tool else _response("Answer")
    )
    coroutine = run_agent(
        "Question?", SimpleNamespace(model_name="test-model"), client,
        tools=(lookup,), max_tool_calls=0, max_model_turns=1,
    )

    if request_tool:
        with pytest.raises(AgentLoopLimitError, match="tool call limit"):
            asyncio.run(coroutine)
    else:
        assert asyncio.run(coroutine) == "Answer"
    client.assert_awaited_once()


@pytest.mark.parametrize(
    ("max_model_turns", "max_tool_calls", "message"),
    [(0, 5, "model turn"), (-1, 5, "model turn"), (1, -1, "tool-call")],
)
def test_run_agent_rejects_invalid_limits_before_request(
    max_model_turns: int, max_tool_calls: int, message: str,
) -> None:
    client = _model_client()

    with pytest.raises(AgentConfigurationError, match=message):
        asyncio.run(
            run_agent(
                "Question?", SimpleNamespace(model_name="test-model"), client,
                max_tool_calls=max_tool_calls, max_model_turns=max_model_turns,
            )
        )

    client.assert_not_awaited()
