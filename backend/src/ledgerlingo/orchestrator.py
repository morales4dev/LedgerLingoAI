import logging

from ledgerlingo.agent import (
    AgentConfigurationError,
    AgentError,
    InvalidModelResponseError,
    PROCESSING_FAILURE_RESPONSE,
    interpret_query,
)
from ledgerlingo.calculator import calculate
from ledgerlingo.client import CompletionCall, complete_model
from ledgerlingo.config import Settings
from ledgerlingo.reporting import report_result
from ledgerlingo.tracing import TraceSession, TraceSink, TraceSinkError
from ledgerlingo.validation import validate_query

LOGGER = logging.getLogger(__name__)


def _log_processing_failure(error: RuntimeError, debug: bool) -> None:
    root_cause: BaseException = error
    while root_cause.__cause__ is not None:
        root_cause = root_cause.__cause__

    error_name = type(root_cause).__name__
    status_code = getattr(root_cause, "status_code", None)
    status = f", HTTP {status_code}" if isinstance(status_code, int) else ""
    if status_code in (401, 403) or error_name == "AuthenticationError":
        hint = "Check MODEL_NAME and the API key for its provider."
    elif status_code == 404 or error_name == "NotFoundError":
        hint = "Check that MODEL_NAME names an available provider/model."
    elif status_code == 429 or error_name == "RateLimitError":
        hint = "Check the provider's quota and rate limits."
    elif "Connection" in error_name:
        hint = "Check provider connectivity."
    else:
        hint = "Run with --debug to see the exception traceback."

    LOGGER.error("Request failed (%s%s). %s", error_name, status, hint)
    if debug:
        LOGGER.exception("LedgerLingo request failure details")


async def process_question(
    question: str,
    settings: Settings,
    client: CompletionCall = complete_model,
    *,
    debug: bool = False,
    trace_sink: TraceSink | None = None,
) -> str:
    """Orchestrate one independent question and return one English response."""
    trace = (
        trace_sink
        if isinstance(trace_sink, TraceSession)
        else TraceSession(trace_sink)
        if trace_sink is not None
        else None
    )
    if trace is not None:
        trace.emit("pipeline.started")
    try:
        if trace is None:
            interpretation = await interpret_query(question, settings, client)
        else:
            interpretation = await interpret_query(
                question,
                settings,
                client,
                trace_sink=trace,
            )
        if trace is not None:
            trace.emit(
                "pipeline.stage",
                stage="interpretation",
                outcome=interpretation.kind,
            )
        if interpretation.kind in ("clarification", "unsupported"):
            message = (
                interpretation.clarification
                if interpretation.kind == "clarification"
                else interpretation.unsupported
            )
            if message is None:
                raise InvalidModelResponseError(
                    f"The model returned an incomplete {interpretation.kind} outcome."
                )
            if trace is not None:
                trace.emit("pipeline.completed", outcome=interpretation.kind)
            return message

        query = interpretation.query
        if query is None:
            raise InvalidModelResponseError(
                "The model returned an incomplete structured query."
            )
        validation = validate_query(query)
        if trace is not None:
            trace.emit(
                "pipeline.stage",
                stage="validation",
                outcome="valid" if validation.is_valid else "invalid",
            )
        if not validation.is_valid:
            if trace is not None:
                trace.emit("pipeline.completed", outcome="validation_failed")
            return PROCESSING_FAILURE_RESPONSE

        result = calculate(query)
        if trace is not None:
            trace.emit("pipeline.stage", stage="calculation", outcome="completed")
        response = report_result(result, query)
        if trace is not None:
            trace.emit("pipeline.stage", stage="reporting", outcome="completed")
            trace.emit("pipeline.completed", outcome="reported")
        return response
    except TraceSinkError:
        raise
    except AgentConfigurationError:
        if trace is not None:
            trace.emit("pipeline.failed", error_type="AgentConfigurationError")
        raise
    except (AgentError, RuntimeError) as error:
        if trace is not None:
            try:
                trace.emit("pipeline.failed", error_type=type(error).__name__)
            except TraceSinkError as trace_error:
                raise trace_error from error
        _log_processing_failure(error, debug)
        return PROCESSING_FAILURE_RESPONSE
    except Exception as error:
        if trace is not None:
            try:
                trace.emit("pipeline.failed", error_type=type(error).__name__)
            except TraceSinkError as trace_error:
                raise trace_error from error
        raise
