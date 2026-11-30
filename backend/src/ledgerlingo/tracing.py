from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Mapping
from datetime import datetime, timezone
from hashlib import sha256
import json
from time import perf_counter
from uuid import uuid4

from pydantic import BaseModel

from ledgerlingo.client import model_response_trace_metadata


class TraceEvent(BaseModel):
    name: str
    run_id: str
    sequence: int
    turn: int | None
    timestamp: datetime
    data: dict[str, object]


TraceSink = Callable[[TraceEvent], None]


class TraceSinkError(RuntimeError):
    """Raised when an opted-in trace sink cannot accept an event."""


class TraceSession:
    def __init__(self, sink: TraceSink) -> None:
        self._sink = sink
        self.run_id = str(uuid4())
        self._sequence = 0

    def __call__(self, event: TraceEvent) -> None:
        self._sequence += 1
        ordered_event = event.model_copy(
            update={"run_id": self.run_id, "sequence": self._sequence}
        )
        try:
            self._sink(ordered_event)
        except TraceSinkError:
            raise
        except Exception as error:
            raise TraceSinkError("Could not write an agent trace event.") from error

    def emit(self, name: str, *, turn: int | None = None, **data: object) -> None:
        self(
            TraceEvent(
                name=name,
                run_id=self.run_id,
                sequence=0,
                turn=turn,
                timestamp=datetime.now(timezone.utc),
                data=data,
            )
        )


def fingerprint_json(value: object) -> str:
    canonical = json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return f"sha256:{sha256(canonical.encode('utf-8')).hexdigest()}"


class AgentTrace:
    def __init__(
        self,
        sink: TraceSink,
        *,
        model_name: str,
        system_prompt: str,
        tool_schemas: list[dict[str, object]],
        tool_choice: str | None,
    ) -> None:
        self._sink = sink
        self.run_id = str(uuid4())
        self._sequence = 0
        self._started_at = perf_counter()
        self._model_turns = 0
        self._tool_calls_by_name: Counter[str] = Counter()
        self._input_tokens = 0
        self._output_tokens = 0
        self._input_tokens_complete = True
        self._output_tokens_complete = True
        self._reported_usage = False
        self._emit(
            "agent.started",
            turn=None,
            model_name=model_name,
            prompt_fingerprint=fingerprint_json(system_prompt),
            model_fingerprint=fingerprint_json(
                {
                    "model_name": model_name,
                    "tool_choice": tool_choice,
                    "api": "chat_completions",
                }
            ),
            tool_schema_fingerprint=fingerprint_json(tool_schemas),
        )

    def _emit(self, name: str, *, turn: int | None, **data: object) -> None:
        self._sequence += 1
        event = TraceEvent(
            name=name,
            run_id=self.run_id,
            sequence=self._sequence,
            turn=turn,
            timestamp=datetime.now(timezone.utc),
            data=data,
        )
        try:
            self._sink(event)
        except Exception as error:
            raise TraceSinkError("Could not write an agent trace event.") from error

    def model_request(
        self,
        messages: list[Mapping[str, object]],
        tool_schemas: list[dict[str, object]] | None,
        tool_choice: str | None,
    ) -> int:
        self._model_turns += 1
        self._model_started_at = perf_counter()
        self._emit(
            "model.request",
            turn=self._model_turns,
            messages=messages,
            tools=tool_schemas,
            tool_choice=tool_choice,
        )
        return self._model_turns

    def model_response(self, turn: int, completion: object, message: object) -> None:
        metadata = model_response_trace_metadata(completion, message)
        input_tokens = metadata["input_tokens"]
        output_tokens = metadata["output_tokens"]
        if isinstance(input_tokens, int):
            self._reported_usage = True
            self._input_tokens += input_tokens
        else:
            self._input_tokens_complete = False
        if isinstance(output_tokens, int):
            self._reported_usage = True
            self._output_tokens += output_tokens
        else:
            self._output_tokens_complete = False

        calls = []
        for call in getattr(message, "tool_calls", None) or []:
            function = getattr(call, "function", None)
            name = getattr(function, "name", None)
            arguments = getattr(function, "arguments", None)
            call_id = getattr(call, "id", None)
            calls.append({"id": call_id, "name": name, "arguments": arguments})
            if isinstance(name, str) and name:
                self._tool_calls_by_name[name] += 1
            else:
                self._tool_calls_by_name["<unknown>"] += 1

        summary = metadata["reasoning_summary"]
        self._emit(
            "model.response",
            turn=turn,
            assistant_content=getattr(message, "content", None),
            tool_calls=calls,
            reasoning_summary=summary,
            reasoning_summary_status="available" if summary else "unavailable",
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            response_model=getattr(completion, "model", None),
            finish_reason=getattr(
                getattr(completion, "choices", [None])[0],
                "finish_reason",
                None,
            ),
            elapsed_ms=round((perf_counter() - self._model_started_at) * 1000),
        )

    def tool_started(
        self,
        turn: int,
        *,
        name: str,
        call_id: str,
        arguments: object,
    ) -> float:
        started_at = perf_counter()
        self._emit(
            "tool.started",
            turn=turn,
            tool_name=name,
            tool_call_id=call_id,
            arguments=arguments,
        )
        return started_at

    def tool_completed(
        self,
        turn: int,
        *,
        name: str,
        call_id: str,
        result: str,
        started_at: float,
    ) -> None:
        self._emit(
            "tool.completed",
            turn=turn,
            tool_name=name,
            tool_call_id=call_id,
            result=result,
            elapsed_ms=round((perf_counter() - started_at) * 1000),
        )

    def tool_failed(
        self,
        turn: int,
        *,
        name: str,
        call_id: str,
        error: Exception,
        started_at: float,
    ) -> None:
        self._emit(
            "tool.failed",
            turn=turn,
            tool_name=name,
            tool_call_id=call_id,
            error_type=type(error).__name__,
            error=str(error),
            elapsed_ms=round((perf_counter() - started_at) * 1000),
        )

    def completed(self, turn: int, result: str) -> None:
        self._emit(
            "agent.completed",
            turn=turn,
            result=result,
            model_turns=self._model_turns,
            tool_calls=sum(self._tool_calls_by_name.values()),
            tool_calls_by_name=dict(sorted(self._tool_calls_by_name.items())),
            input_tokens=self._input_tokens if self._input_tokens_complete else None,
            output_tokens=self._output_tokens if self._output_tokens_complete else None,
            token_usage_status="complete"
            if self._input_tokens_complete and self._output_tokens_complete
            else "partial"
            if self._reported_usage
            else "unavailable",
            elapsed_ms=round((perf_counter() - self._started_at) * 1000),
        )

    def failed(self, error: Exception) -> None:
        self._emit(
            "agent.failed",
            turn=self._model_turns or None,
            error_type=type(error).__name__,
            error=str(error),
            model_turns=self._model_turns,
            tool_calls=sum(self._tool_calls_by_name.values()),
            tool_calls_by_name=dict(sorted(self._tool_calls_by_name.items())),
            input_tokens=self._input_tokens if self._input_tokens_complete else None,
            output_tokens=self._output_tokens if self._output_tokens_complete else None,
            elapsed_ms=round((perf_counter() - self._started_at) * 1000),
        )
