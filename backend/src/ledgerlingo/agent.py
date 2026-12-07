import json
from collections.abc import Sequence
from copy import copy

from agents import FunctionTool, ToolOutputText
from agents.function_schema import function_schema
from agents.tool import set_function_tool_failure_error_function
from agents.tool_context import ToolContext
from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError
from openai.types.chat import (
    ChatCompletionAssistantMessageParam,
    ChatCompletionMessageFunctionToolCallParam,
    ChatCompletionMessageParam,
    ChatCompletionToolParam,
)
from pydantic import BaseModel, ValidationError

from ledgerlingo.analytics_catalog import APPROVED_DIMENSION_IDS
from ledgerlingo.client import CompletionCall, complete_model
from ledgerlingo.config import Settings
from ledgerlingo.discovery_tools import create_discovery_tools
from ledgerlingo.dimension_lookup import CODE_DIMENSIONS, DimensionMemberResolution
from ledgerlingo.models import CodeResolutionDetail, QueryInterpretation, StructuredQuery
from ledgerlingo.tracing import AgentTrace, TraceSink, TraceSinkError

DEFAULT_SYSTEM_PROMPT = (
    "Answer the user's question in English. "
    "Return one complete response for this invocation. "
    "If the question is ambiguous, state the clarification needed as the final "
    "response and do not wait for another input. "
    "If the question is unsupported or cannot be answered safely, describe that "
    "outcome in English without presenting an unvalidated answer."
)

PROCESSING_FAILURE_RESPONSE = (
    "Processing could not complete safely. No unvalidated answer is available."
)

QUERY_INTERPRETATION_SYSTEM_PROMPT = (
    "Interpret one financial question in English using the registered discovery "
    "tools. Use search_analytics_catalog for financial metric, base concept, "
    "and dimension definitions, not member values: for example, search "
    "'gross profit' to find gross_profit or 'company' to find company_code. "
    "Put only exact returned metric IDs in metrics; do not invent metric IDs. "
    "Use resolve_dimension_member only for an approved dimension ID and its "
    "explicitly requested member value: for example, for company 1000 use "
    "dimension_id company_code and search_term '1000'. Never use it for a "
    "metric or catalog category such as metrics. Normalize the period. If company "
    "scope is omitted, use the company-scope tool and proceed only when exactly "
    "one company is returned. Use exact logical IDs and returned member values. "
    "An explicit company name or code is not omitted company scope. Resolve each "
    "explicit company, cost center, profit center, and tax code using the term "
    "actually supplied for that dimension in the question. Never infer a name "
    "from a list of codes or try an unrelated code. If a member is missing or "
    "ambiguous, ask for its code. Do not repeat an identical successful lookup. "
    "Use only approved dimensions; use document_date only when explicitly asked. "
    "For grouped time series, set time_grain to month, quarter, or year as asked "
    "and use group_by only for approved dimensions. "
    "Never generate SQL, physical table/column names, or calculation results. "
    "Clarify missing or ambiguous period/company/member values. Return an "
    "unsupported outcome for ranking, driver analysis, receivables aging, "
    "customer/vendor breakdowns, or period-over-period comparisons. "
    "Return exactly one JSON object and no other text. Query shape: "
    '{"kind":"query","query":{"metrics":["..."],"period":{"kind":"calendar_quarter",'
    '"label":"Q1 2025","start_date":"2025-01-01","end_date_exclusive":"2025-04-01"},'
    '"group_by":[],"filters":{"company_code":"..."},"time_grain":null}}. '
    "Clarification shape: "
    '{"kind":"clarification","clarification":"..."}; unsupported shape: '
    '{"kind":"unsupported","unsupported":"..."} .'
)


class AgentError(RuntimeError):
    """Base error for explicit orchestration failures."""


class AgentConfigurationError(AgentError):
    """Raised when the workflow or its tool registry is invalid."""


class InvalidModelResponseError(AgentError):
    """Raised when the model response does not follow the expected protocol."""


class InvalidToolResultError(AgentError):
    """Raised when a tool result cannot be sent back to the model."""


class AgentLoopLimitError(AgentError):
    """Raised when the model exceeds the configured tool-call limit."""


class _InterpretationGuard:
    def __init__(self, question: str) -> None:
        self.question = question
        self.resolved: dict[str, DimensionMemberResolution] = {}
        self.sole_company: str | None = None

    @staticmethod
    def clarification(dimension_id: str) -> str:
        label = dimension_id.replace("_", " ")
        return QueryInterpretation(
            kind="clarification",
            clarification=(
                f"Please resubmit your question with the {label} code you want to use."
            ),
        ).model_dump_json()

    def before_tool(self, name: str, arguments: dict[str, object]) -> str | None:
        if name != "resolve_dimension_member":
            return None
        dimension = arguments.get("dimension_id")
        term = arguments.get("search_term")
        if not isinstance(dimension, str) or dimension not in APPROVED_DIMENSION_IDS:
            return QueryInterpretation(
                kind="clarification",
                clarification=(
                    "I could not identify the requested dimension safely. "
                    "Please clarify the metric and any dimension filters."
                ),
            ).model_dump_json()
        if dimension not in CODE_DIMENSIONS:
            return None
        if (
            not isinstance(term, str)
            or not term.strip()
            or term.strip().casefold() not in self.question.casefold()
        ):
            return self.clarification(dimension)
        return None

    def after_tool(
        self, name: str, arguments: dict[str, object], result: str
    ) -> str | None:
        if name == "resolve_company_scope":
            try:
                scope = json.loads(result)
            except json.JSONDecodeError as error:
                raise InvalidToolResultError("Invalid company scope result.") from error
            if not isinstance(scope, dict) or scope.get("status") not in (
                "resolved",
                "missing",
                "ambiguous",
            ):
                raise InvalidToolResultError("Invalid company scope result.")
            if scope["status"] == "resolved":
                member = scope.get("member")
                if not isinstance(member, str) or not member.strip():
                    raise InvalidToolResultError("Invalid company scope member.")
                self.sole_company = member
            return None
        if name != "resolve_dimension_member":
            return None
        dimension = arguments.get("dimension_id")
        term = arguments.get("search_term")
        if not isinstance(dimension, str) or dimension not in CODE_DIMENSIONS:
            return None
        try:
            resolution = DimensionMemberResolution.model_validate_json(result)
        except ValidationError as error:
            raise InvalidToolResultError("Invalid dimension lookup result.") from error
        if resolution.dimension_id != dimension or resolution.query != term:
            raise InvalidToolResultError("Dimension lookup result does not match request.")
        if resolution.status != "resolved":
            return self.clarification(dimension)
        if (
            not resolution.member
            or not isinstance(term, str)
            or term.strip().casefold() not in resolution.member.casefold()
        ):
            raise InvalidToolResultError("Dimension lookup returned an invalid member.")
        self.resolved[dimension] = resolution
        return None

    def finish(self, content: str) -> str:
        try:
            interpretation = QueryInterpretation.model_validate_json(content)
        except ValidationError:
            return content
        if interpretation.kind != "query" or interpretation.query is None:
            return content
        details: dict[str, CodeResolutionDetail] = {}
        for dimension, value in interpretation.query.filters.items():
            if dimension not in CODE_DIMENSIONS:
                continue
            resolution = self.resolved.get(dimension)
            if resolution is not None:
                if resolution.member == value:
                    details[dimension] = CodeResolutionDetail(
                        member=value,
                        match_type=(
                            "exact"
                            if resolution.query.strip().casefold() == value.casefold()
                            else "partial"
                        ),
                        search_term=resolution.query,
                    )
                    continue
                return self.clarification(dimension)
            if dimension == "company_code" and self.sole_company == value:
                details[dimension] = CodeResolutionDetail(
                    member=value, match_type="sole_company"
                )
                continue
            return self.clarification(dimension)
        query_payload = interpretation.query.model_dump()
        query_payload["resolution_details"] = details
        interpretation.query = StructuredQuery.model_validate(query_payload)
        return interpretation.model_dump_json()


async def interpret_query(
    question: str,
    settings: Settings,
    client: CompletionCall = complete_model,
    tools: Sequence[FunctionTool] | None = None,
    *,
    trace_sink: TraceSink | None = None,
) -> QueryInterpretation:
    """Return a structured query or a clarification for one question."""
    discovery_tools = tuple(tools) if tools is not None else create_discovery_tools()
    content = await run_agent(
        question,
        settings,
        client,
        discovery_tools,
        system_prompt=QUERY_INTERPRETATION_SYSTEM_PROMPT,
        trace_sink=trace_sink,
        _interpretation_guard=_InterpretationGuard(question),
    )
    try:
        return QueryInterpretation.model_validate(json.loads(content))
    except (json.JSONDecodeError, ValidationError):
        raise InvalidModelResponseError(
            "The model returned an invalid query interpretation."
        ) from None


async def answer_question(
    question: str,
    settings: Settings,
    client: CompletionCall = complete_model,
    tools: Sequence[FunctionTool] = (),
    *,
    trace_sink: TraceSink | None = None,
) -> str:
    """Return one English result for an independent MVP invocation."""
    try:
        return await run_agent(
            question,
            settings,
            client,
            tools,
            system_prompt=DEFAULT_SYSTEM_PROMPT,
            trace_sink=trace_sink,
        )
    except TraceSinkError:
        raise
    except AgentConfigurationError:
        raise
    except (AgentError, RuntimeError):
        return PROCESSING_FAILURE_RESPONSE


async def run_agent(
    question: str,
    settings: Settings,
    client: CompletionCall = complete_model,
    tools: Sequence[FunctionTool] = (),
    *,
    system_prompt: str = DEFAULT_SYSTEM_PROMPT,
    max_tool_calls: int = 5,
    max_model_turns: int = 6,
    trace_sink: TraceSink | None = None,
    _interpretation_guard: _InterpretationGuard | None = None,
) -> str:
    """Run a bounded model/tool loop and optionally emit its execution trace."""
    if not question.strip():
        raise AgentConfigurationError("The question must not be empty.")
    if max_tool_calls < 0:
        raise AgentConfigurationError("The tool-call limit must not be negative.")
    if max_model_turns < 1:
        raise AgentConfigurationError("The model turn limit must be at least one.")

    tools_by_name = {tool.name: tool for tool in tools}
    if len(tools_by_name) != len(tools):
        raise AgentConfigurationError("Tool names must be unique.")

    validators = {}
    tool_models = {}
    for tool in tools:
        if tool.needs_approval is not False:
            raise AgentConfigurationError("Tool approval is not supported.")
        if (
            tool.is_enabled is not True
            or tool.tool_input_guardrails
            or tool.tool_output_guardrails
            or tool.timeout_seconds is not None
            or tool.defer_loading
        ):
            raise AgentConfigurationError(
                f"Tool '{tool.name}' requires unsupported Runner features."
            )
        try:
            wrapped = tool.__wrapped__
        except AttributeError:
            raise AgentConfigurationError(
                f"Tool '{tool.name}' must be created with @function_tool."
            ) from None
        try:
            Draft202012Validator.check_schema(tool.params_json_schema)
        except SchemaError:
            raise AgentConfigurationError(
                f"Tool '{tool.name}' has an invalid argument schema."
            ) from None
        validators[tool.name] = Draft202012Validator(tool.params_json_schema)
        tool_models[tool.name] = function_schema(
            wrapped, strict_json_schema=tool.strict_json_schema
        ).params_pydantic_model

    tools_by_name = {
        tool.name: set_function_tool_failure_error_function(copy(tool), None)
        for tool in tools
    }

    advertised_tools: list[ChatCompletionToolParam] = [
        {
            "type": "function",
            "function": {
                "name": tool.name,
                "description": tool.description,
                "parameters": tool.params_json_schema,
                "strict": tool.strict_json_schema,
            },
        }
        for tool in tools
    ]
    messages: list[ChatCompletionMessageParam] = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": question},
    ]
    trace = (
        AgentTrace(
            trace_sink,
            model_name=settings.model_name,
            system_prompt=system_prompt,
            tool_schemas=[dict(tool) for tool in advertised_tools],
            tool_choice="auto" if tools else None,
        )
        if trace_sink is not None
        else None
    )
    try:
        return await _run_agent_loop(
            settings=settings,
            client=client,
            tools=tools,
            tools_by_name=tools_by_name,
            advertised_tools=advertised_tools,
            validators=validators,
            tool_models=tool_models,
            messages=messages,
            max_tool_calls=max_tool_calls,
            max_model_turns=max_model_turns,
            trace=trace,
            interpretation_guard=_interpretation_guard,
        )
    except TraceSinkError:
        raise
    except Exception as error:
        if trace is not None:
            try:
                trace.failed(error)
            except TraceSinkError as trace_error:
                raise trace_error from error
        raise


async def _run_agent_loop(
    *,
    settings: Settings,
    client: CompletionCall,
    tools: Sequence[FunctionTool],
    tools_by_name: dict[str, FunctionTool],
    advertised_tools: list[ChatCompletionToolParam],
    validators: dict[str, Draft202012Validator],
    tool_models: dict[str, type[BaseModel]],
    messages: list[ChatCompletionMessageParam],
    max_tool_calls: int,
    max_model_turns: int,
    trace: AgentTrace | None,
    interpretation_guard: _InterpretationGuard | None,
) -> str:
    calls_used = 0

    for turn_index in range(max_model_turns):
        tool_choice = "auto" if tools else None
        trace_turn = (
            trace.model_request(messages, advertised_tools or None, tool_choice)
            if trace is not None
            else turn_index + 1
        )
        if tools:
            completion = await client(
                settings,
                messages=messages,
                tools=advertised_tools,
                tool_choice="auto",
            )
        else:
            completion = await client(settings, messages=messages)
        choices = getattr(completion, "choices", None)
        if not choices:
            raise InvalidModelResponseError("The model response contained no choices.")

        message = getattr(choices[0], "message", None)
        if message is None:
            raise InvalidModelResponseError("The model response contained no message.")

        if trace is not None:
            trace.model_response(trace_turn, completion, message)

        tool_calls = getattr(message, "tool_calls", None) or []
        if tool_calls:
            if not isinstance(tool_calls, list):
                raise InvalidModelResponseError(
                    "The model returned invalid tool calls."
                )
            if calls_used + len(tool_calls) > max_tool_calls:
                raise AgentLoopLimitError("The model exceeded the tool call limit.")

            assistant_message: ChatCompletionAssistantMessageParam = {
                "role": "assistant"
            }
            content = getattr(message, "content", None)
            if content is not None:
                if not isinstance(content, str):
                    raise InvalidModelResponseError(
                        "The model returned non-text message content."
                    )
                assistant_message["content"] = content

            validated_calls: list[tuple[str, str, str, dict[str, object]]] = []
            serialized_calls: list[ChatCompletionMessageFunctionToolCallParam] = []
            for call in tool_calls:
                call_id = getattr(call, "id", None)
                function = getattr(call, "function", None)
                name = getattr(function, "name", None)
                arguments_json = getattr(function, "arguments", None)
                if (
                    not isinstance(call_id, str)
                    or not call_id
                    or not isinstance(name, str)
                    or not name
                ):
                    raise InvalidModelResponseError(
                        "The model returned an invalid tool call."
                    )
                if not isinstance(arguments_json, str):
                    raise InvalidModelResponseError(
                        "The model returned invalid tool arguments."
                    )

                if name not in tools_by_name:
                    raise InvalidModelResponseError(
                        f"The model requested unknown tool '{name}'."
                    )
                try:
                    arguments = json.loads(arguments_json)
                except json.JSONDecodeError:
                    raise InvalidModelResponseError(
                        f"The model returned invalid JSON arguments for tool '{name}'."
                    ) from None
                if not isinstance(arguments, dict):
                    raise InvalidModelResponseError(
                        f"The model arguments for tool '{name}' must be an object."
                    )

                if not validators[name].is_valid(arguments):
                    raise InvalidModelResponseError(
                        f"The model arguments for tool '{name}' do not match its schema."
                    )
                try:
                    tool_models[name].model_validate(arguments)
                except ValidationError:
                    raise InvalidModelResponseError(
                        f"The model arguments for tool '{name}' are invalid."
                    ) from None

                validated_calls.append((call_id, name, arguments_json, arguments))
                serialized_calls.append(
                    {
                        "id": call_id,
                        "type": "function",
                        "function": {"name": name, "arguments": arguments_json},
                    }
                )

            assistant_message["tool_calls"] = serialized_calls
            messages.append(assistant_message)
            calls_used += len(validated_calls)

            for call_id, name, arguments_json, arguments in validated_calls:
                if interpretation_guard is not None:
                    clarification = interpretation_guard.before_tool(name, arguments)
                    if clarification is not None:
                        if trace is not None:
                            trace.completed(trace_turn, clarification)
                        return clarification
                tool = tools_by_name[name]
                started_at = (
                    trace.tool_started(
                        trace_turn,
                        name=name,
                        call_id=call_id,
                        arguments=arguments,
                    )
                    if trace is not None
                    else None
                )
                try:
                    context = ToolContext(
                        context=None,
                        tool_name=name,
                        tool_call_id=call_id,
                        tool_arguments=arguments_json,
                    )
                    output = await tool.on_invoke_tool(context, arguments_json)
                    if isinstance(output, ToolOutputText):
                        output = output.text
                    result = (
                        output
                        if isinstance(output, str)
                        else json.dumps(output, ensure_ascii=False)
                    )
                except Exception as error:
                    if trace is not None and started_at is not None:
                        trace.tool_failed(
                            trace_turn,
                            name=name,
                            call_id=call_id,
                            error=error,
                            started_at=started_at,
                        )
                    raise
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call_id,
                        "content": result,
                    }
                )
                if trace is not None and started_at is not None:
                    trace.tool_completed(
                        trace_turn,
                        name=name,
                        call_id=call_id,
                        result=result,
                        started_at=started_at,
                    )
                if interpretation_guard is not None:
                    clarification = interpretation_guard.after_tool(
                        name, arguments, result
                    )
                    if clarification is not None:
                        if trace is not None:
                            trace.completed(trace_turn, clarification)
                        return clarification
            continue

        content = getattr(message, "content", None)
        if isinstance(content, str) and content.strip():
            if interpretation_guard is not None:
                content = interpretation_guard.finish(content)
            if trace is not None:
                trace.completed(trace_turn, content)
            return content
        raise InvalidModelResponseError(
            "The model response contained neither text nor tool calls."
        )

    raise AgentLoopLimitError(
        "The model did not return a final response before the model turn limit."
    )
