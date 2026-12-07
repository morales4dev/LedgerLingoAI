import asyncio
import json
import logging
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import pytest

from ledgerlingo.agent import (
    PROCESSING_FAILURE_RESPONSE,
    InvalidModelResponseError,
)
from ledgerlingo.client import ModelProviderError
from ledgerlingo.dimension_lookup import DimensionMemberResolution
from ledgerlingo.discovery_tools import create_discovery_tools
from ledgerlingo.models import (
    CodeResolutionDetail,
    FinancialResult,
    QueryInterpretation,
    QueryValidation,
    StructuredQuery,
)
from ledgerlingo.orchestrator import process_question
from ledgerlingo.tracing import TraceSession


def test_process_question_runs_pipeline_in_order(
    valid_structured_query: StructuredQuery,
) -> None:
    query = valid_structured_query
    events: list[str] = []
    client = Mock()

    async def interpret(*args):
        events.append("interpret")
        return QueryInterpretation(kind="query", query=query)

    def validate(received_query):
        events.append("validate")
        assert received_query == query
        return QueryValidation(is_valid=True)

    def calculate(received_query):
        events.append("calculate")
        assert received_query == query
        return FinancialResult(amount=Decimal("68"))

    def report(result, received_query):
        events.append("report")
        assert result == FinancialResult(amount=Decimal("68"))
        assert received_query == query
        return "The result is 68."

    with (
        patch(
            "ledgerlingo.orchestrator.interpret_query",
            new=AsyncMock(side_effect=interpret),
        ),
        patch("ledgerlingo.orchestrator.validate_query", side_effect=validate),
        patch("ledgerlingo.orchestrator.calculate", side_effect=calculate),
        patch("ledgerlingo.orchestrator.report_result", side_effect=report),
    ):
        answer = asyncio.run(
            process_question(
                "What was revenue in 2024?",
                SimpleNamespace(model_name="test-model"),
                client,
            )
        )

    assert answer == "The result is 68."
    assert events == ["interpret", "validate", "calculate", "report"]


def test_process_question_rejects_mutated_inconsistent_resolution(
    valid_structured_query: StructuredQuery,
) -> None:
    query = valid_structured_query.model_copy(deep=True)
    interpretation = QueryInterpretation(kind="query", query=query)
    query.filters["company_code"] = "2000"
    query.resolution_details["company_code"] = CodeResolutionDetail(
        member="1000", match_type="exact", search_term="1000"
    )
    with (
        patch(
            "ledgerlingo.orchestrator.interpret_query",
            new=AsyncMock(return_value=interpretation),
        ),
        patch("ledgerlingo.orchestrator.calculate") as calculate,
        patch("ledgerlingo.orchestrator.report_result") as report,
    ):
        answer = asyncio.run(
            process_question("Question?", SimpleNamespace(model_name="test-model"))
        )
    assert answer == PROCESSING_FAILURE_RESPONSE
    calculate.assert_not_called()
    report.assert_not_called()


def test_process_question_reports_actual_discovery_results() -> None:
    lookup = Mock()
    lookup.company_code_candidates.return_value = ("2000",)
    lookup.resolve_dimension_member.return_value = DimensionMemberResolution(
        dimension_id="cost_center", query="1000", status="resolved", member="CC1000"
    )

    def completion(name: str, arguments: dict[str, str], call_id: str) -> object:
        call = SimpleNamespace(
            id=call_id,
            function=SimpleNamespace(name=name, arguments=json.dumps(arguments)),
        )
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(tool_calls=[call], content=None))]
        )

    final = SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(
                    tool_calls=None,
                    content=json.dumps(
                        {
                            "kind": "query",
                            "query": {
                                "metrics": ["gross_profit"],
                                "period": {
                                    "kind": "calendar_quarter",
                                    "label": "Q1 2024",
                                    "start_date": "2024-01-01",
                                    "end_date_exclusive": "2024-04-01",
                                },
                                "group_by": [],
                                "filters": {
                                    "company_code": "2000",
                                    "cost_center": "CC1000",
                                },
                                "time_grain": None,
                            },
                        }
                    ),
                )
            )
        ]
    )
    client = AsyncMock(
        side_effect=[
            completion("resolve_company_scope", {}, "scope"),
            completion(
                "resolve_dimension_member",
                {"dimension_id": "cost_center", "search_term": "1000"},
                "cost",
            ),
            final,
        ]
    )
    with patch(
        "ledgerlingo.agent.create_discovery_tools",
        return_value=create_discovery_tools(dimension_lookup=lookup),
    ):
        answer = asyncio.run(
            process_question(
                "Gross profit for cost center 1000 in Q1 2024?",
                SimpleNamespace(model_name="test-model"),
                client,
            )
        )
    assert "The result is 68." in answer
    assert "cost center: CC1000" in answer
    assert "partial match for '1000'" in answer
    assert "sole company" in answer
    assert "2024-04-01, end exclusive" in answer


def test_process_question_emits_ordered_trace_for_agent_and_pipeline_stages(
    valid_structured_query: StructuredQuery,
) -> None:
    query = valid_structured_query
    trace_events = []

    async def interpret(*args, trace_sink):
        trace_sink.emit("model.request", turn=1, model_name="test-model")
        return QueryInterpretation(kind="query", query=query)

    with (
        patch(
            "ledgerlingo.orchestrator.interpret_query",
            new=AsyncMock(side_effect=interpret),
        ),
        patch(
            "ledgerlingo.orchestrator.validate_query",
            return_value=QueryValidation(is_valid=True),
        ),
        patch(
            "ledgerlingo.orchestrator.calculate",
            return_value=FinancialResult(amount=Decimal("68")),
        ),
        patch(
            "ledgerlingo.orchestrator.report_result",
            return_value="The result is 68.",
        ),
    ):
        answer = asyncio.run(
            process_question(
                "What was revenue in 2024?",
                SimpleNamespace(model_name="test-model"),
                Mock(),
                trace_sink=TraceSession(trace_events.append),
            )
        )

    assert answer == "The result is 68."
    assert [event.name for event in trace_events] == [
        "pipeline.started",
        "model.request",
        "pipeline.stage",
        "pipeline.stage",
        "pipeline.stage",
        "pipeline.stage",
        "pipeline.completed",
    ]
    assert [event.sequence for event in trace_events] == list(range(1, 8))
    assert len({event.run_id for event in trace_events}) == 1
    assert [event.data.get("stage") for event in trace_events if event.name == "pipeline.stage"] == [
        "interpretation",
        "validation",
        "calculation",
        "reporting",
    ]


def test_process_question_returns_clarification_without_downstream_calls() -> None:
    client = Mock()
    clarification = "Which reporting period?"

    with (
        patch(
            "ledgerlingo.orchestrator.interpret_query",
            new=AsyncMock(
                return_value=QueryInterpretation(
                    kind="clarification", clarification=clarification
                )
            ),
        ),
        patch("ledgerlingo.orchestrator.validate_query") as validate,
        patch("ledgerlingo.orchestrator.calculate") as calculate,
        patch("ledgerlingo.orchestrator.report_result") as report,
    ):
        answer = asyncio.run(
            process_question(
                "What is the revenue?",
                SimpleNamespace(model_name="test-model"),
                client,
            )
        )

    assert answer == clarification
    validate.assert_not_called()
    calculate.assert_not_called()
    report.assert_not_called()


def test_process_question_returns_unsupported_without_downstream_calls() -> None:
    client = Mock()
    unsupported = "Customer ranking is outside the MVP scope."

    with (
        patch(
            "ledgerlingo.orchestrator.interpret_query",
            new=AsyncMock(
                return_value=QueryInterpretation(
                    kind="unsupported",
                    unsupported=unsupported,
                )
            ),
        ),
        patch("ledgerlingo.orchestrator.validate_query") as validate,
        patch("ledgerlingo.orchestrator.calculate") as calculate,
        patch("ledgerlingo.orchestrator.report_result") as report,
    ):
        answer = asyncio.run(
            process_question(
                "Rank customers by revenue.",
                SimpleNamespace(model_name="test-model"),
                client,
            )
        )

    assert answer == unsupported
    validate.assert_not_called()
    calculate.assert_not_called()
    report.assert_not_called()


def test_process_question_does_not_calculate_invalid_query(
    valid_structured_query: StructuredQuery,
) -> None:
    query = valid_structured_query

    with (
        patch(
            "ledgerlingo.orchestrator.interpret_query",
            new=AsyncMock(return_value=QueryInterpretation(kind="query", query=query)),
        ),
        patch(
            "ledgerlingo.orchestrator.validate_query",
            return_value=QueryValidation(is_valid=False, feedback=["unsupported"]),
        ),
        patch("ledgerlingo.orchestrator.calculate") as calculate,
        patch("ledgerlingo.orchestrator.report_result") as report,
    ):
        answer = asyncio.run(
            process_question(
                "What is revenue?",
                SimpleNamespace(model_name="test-model"),
                Mock(),
            )
        )

    assert answer == PROCESSING_FAILURE_RESPONSE
    calculate.assert_not_called()
    report.assert_not_called()


def test_process_question_maps_interpretation_failure_to_safe_response() -> None:
    with patch(
        "ledgerlingo.orchestrator.interpret_query",
        new=AsyncMock(side_effect=InvalidModelResponseError("invalid output")),
    ):
        answer = asyncio.run(
            process_question(
                "What is revenue?",
                SimpleNamespace(model_name="test-model"),
                Mock(),
            )
        )

    assert answer == PROCESSING_FAILURE_RESPONSE


class AuthenticationError(RuntimeError):
    status_code = 401


def _provider_authentication_failure(*_args: object) -> ModelProviderError:
    try:
        raise AuthenticationError("credential=must-not-appear-in-normal-log")
    except AuthenticationError as cause:
        raise ModelProviderError("Provider request failed.") from cause


def test_process_question_logs_actionable_hint_without_provider_error_details(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with (
        caplog.at_level(logging.ERROR),
        patch(
            "ledgerlingo.orchestrator.interpret_query",
            new=AsyncMock(side_effect=_provider_authentication_failure),
        ),
    ):
        answer = asyncio.run(
            process_question(
                "What is gross profit?",
                SimpleNamespace(model_name="test-model"),
                Mock(),
            )
        )

    assert answer == PROCESSING_FAILURE_RESPONSE
    assert "AuthenticationError, HTTP 401" in caplog.text
    assert "Check MODEL_NAME and the API key" in caplog.text
    assert "credential=must-not-appear" not in caplog.text


def test_process_question_debug_mode_logs_exception_traceback(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with (
        caplog.at_level(logging.ERROR),
        patch(
            "ledgerlingo.orchestrator.interpret_query",
            new=AsyncMock(side_effect=_provider_authentication_failure),
        ),
    ):
        asyncio.run(
            process_question(
                "What is gross profit?",
                SimpleNamespace(model_name="test-model"),
                Mock(),
                debug=True,
            )
        )

    assert "LedgerLingo request failure details" in caplog.text
    assert "credential=must-not-appear-in-normal-log" in caplog.text
