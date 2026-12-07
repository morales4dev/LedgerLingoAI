import asyncio
import json
from datetime import date
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from ledgerlingo.agent import InvalidModelResponseError, interpret_query
from ledgerlingo.calendar import load_calendar_config
from ledgerlingo.discovery_tools import create_discovery_tools
from ledgerlingo.dimension_lookup import DimensionLookupError, DimensionMemberResolution

def _client(content: str) -> AsyncMock:
    return AsyncMock(return_value=_completion(content=content))


def _completion(
    content: str | None = None,
    tool_calls: list[object] | None = None,
) -> object:
    message = SimpleNamespace(content=content, tool_calls=tool_calls)
    return SimpleNamespace(choices=[SimpleNamespace(message=message)])


def _tool_call(name: str, arguments: dict[str, object], call_id: str) -> object:
    return SimpleNamespace(
        id=call_id,
        type="function",
        function=SimpleNamespace(name=name, arguments=json.dumps(arguments)),
    )


def _tool_completion(name: str, arguments: dict[str, object], call_id: str) -> object:
    message = SimpleNamespace(
        content=None,
        tool_calls=[_tool_call(name, arguments, call_id)],
    )
    return SimpleNamespace(choices=[SimpleNamespace(message=message)])


def test_interpret_query_rejects_unverified_model_json() -> None:
    question = "What was revenue in 2024?"
    client = _client(
        '{"kind":"query","query":{"metrics":["gross_profit"],"period":'
        '{"kind":"fiscal_year","label":"FY2024","start_date":"2024-01-01",'
        '"end_date_exclusive":"2025-01-01"},"group_by":[],"filters":'
        '{"company_code":"ACME"},"time_grain":null}}'
    )

    interpretation = asyncio.run(
        interpret_query(question, SimpleNamespace(model_name="test-model"), client)
    )

    assert interpretation.kind == "clarification"
    request = client.call_args.kwargs
    assert request["messages"][1] == {"role": "user", "content": question}
    assert {tool["function"]["name"] for tool in request["tools"]} == {
        "search_analytics_catalog",
        "resolve_reporting_period",
        "resolve_dimension_member",
        "resolve_company_scope",
    }


def test_interpretation_guidance_distinguishes_metrics_and_dimension_members() -> None:
    client = _client(
        '{"kind":"clarification","clarification":"Which metric do you mean?"}'
    )

    asyncio.run(
        interpret_query("Show a metric.", SimpleNamespace(model_name="test-model"), client)
    )

    request = client.call_args.kwargs
    prompt = request["messages"][0]["content"].lower()
    descriptions = {
        tool["function"]["name"]: tool["function"]["description"].lower()
        for tool in request["tools"]
    }
    assert "search_analytics_catalog" in prompt
    assert "resolve_dimension_member" in prompt
    assert "returned metric" in prompt
    assert "base concepts" in descriptions["search_analytics_catalog"]
    assert "metric" in descriptions["search_analytics_catalog"]
    assert "approved dimension" in descriptions["resolve_dimension_member"]
    assert "not" in descriptions["resolve_dimension_member"]
    assert "metric" in descriptions["resolve_dimension_member"]
    assert "dimension definitions" in prompt
    assert "company_code" in prompt
    assert "1000" in prompt
    assert "dimension definitions" in descriptions["search_analytics_catalog"]
    assert "company_code" in descriptions["search_analytics_catalog"]
    assert "member values" in descriptions["search_analytics_catalog"]
    assert "company_code" in descriptions["resolve_dimension_member"]
    assert "1000" in descriptions["resolve_dimension_member"]


def test_interpret_query_uses_discovery_tools_for_supported_query() -> None:
    dimension_lookup = Mock()
    dimension_lookup.company_code_candidates.return_value = ("ACME",)
    tools = create_discovery_tools(
        calendar=load_calendar_config(),
        reference_date_provider=lambda: date(2024, 5, 3),
        dimension_lookup=dimension_lookup,
    )
    client = AsyncMock(
        side_effect=[
            _tool_completion(
                "search_analytics_catalog",
                {"search_term": "gross profit"},
                "call-1",
            ),
            _tool_completion(
                "resolve_reporting_period",
                {"period": "Q1 2024"},
                "call-2",
            ),
            _tool_completion(
                "resolve_company_scope",
                {},
                "call-3",
            ),
            _completion(
                '{"kind":"query","query":{"metrics":["gross_profit"],'
                '"period":{"kind":"calendar_quarter","label":"Q1 2024",'
                '"start_date":"2024-01-01","end_date_exclusive":"2024-04-01"},'
                '"group_by":[],"filters":{"company_code":"ACME"},'
                '"time_grain":null}}'
            ),
        ]
    )

    interpretation = asyncio.run(
        interpret_query(
            "What was gross profit in Q1 2024?",
            SimpleNamespace(model_name="test-model"),
            client,
            tools,
        )
    )

    assert interpretation.kind == "query"
    assert interpretation.query is not None
    assert interpretation.query.metrics == ["gross_profit"]
    assert interpretation.query.filters == {"company_code": "ACME"}
    assert interpretation.query.resolution_details["company_code"].match_type == (
        "sole_company"
    )
    assert client.await_count == 4
    dimension_lookup.company_code_candidates.assert_called_once_with()


@pytest.mark.parametrize("dimension_id", ["metrics", "unknown_dimension"])
def test_unapproved_dimension_is_clarified_without_lookup(dimension_id: str) -> None:
    lookup = Mock()
    lookup.resolve_dimension_member.side_effect = DimensionLookupError(
        "Unsupported dimension identifier."
    )
    client = AsyncMock(
        return_value=_completion(
            tool_calls=[
                _tool_call("resolve_reporting_period", {"period": "Q1 2024"}, "period"),
                _tool_call(
                    "resolve_dimension_member",
                    {"dimension_id": dimension_id, "search_term": "gross profit"},
                    "metric",
                ),
                _tool_call(
                    "resolve_dimension_member",
                    {"dimension_id": "company_code", "search_term": "1000"},
                    "company",
                ),
            ]
        )
    )

    outcome = asyncio.run(
        interpret_query(
            "What was gross profit for company 1000 in Q1 2024?",
            SimpleNamespace(model_name="test-model"),
            client,
            create_discovery_tools(dimension_lookup=lookup),
        )
    )

    assert outcome.kind == "clarification"
    assert outcome.clarification
    assert "metrics code" not in outcome.clarification.lower()
    lookup.resolve_dimension_member.assert_not_called()
    assert client.await_count == 1


def test_interpret_query_clarifies_ambiguous_dimension_lookup() -> None:
    dimension_lookup = Mock()
    dimension_lookup.resolve_dimension_member.return_value = DimensionMemberResolution(
        dimension_id="cost_center",
        query="North",
        status="ambiguous",
        candidates=["NORTH-1", "NORTH-2"],
    )
    tools = create_discovery_tools(dimension_lookup=dimension_lookup)
    client = AsyncMock(
        side_effect=[
            _tool_completion(
                "resolve_dimension_member",
                {"dimension_id": "cost_center", "search_term": "North"},
                "call-1",
            ),
            _completion(
                '{"kind":"clarification",'
                '"clarification":"Which North cost center do you mean?"}'
            ),
        ]
    )

    interpretation = asyncio.run(
        interpret_query(
            "Show gross profit for North.",
            SimpleNamespace(model_name="test-model"),
            client,
            tools,
        )
    )

    assert interpretation.kind == "clarification"
    assert interpretation.clarification is not None
    assert "cost center" in interpretation.clarification.lower()
    dimension_lookup.resolve_dimension_member.assert_called_once_with(
        "cost_center",
        "North",
    )


@pytest.mark.parametrize(
    "dimension_id", ["company_code", "cost_center", "profit_center", "tax_code"]
)
@pytest.mark.parametrize("status", ["missing", "ambiguous"])
def test_unresolved_code_lookup_stops_before_model_can_guess(
    dimension_id: str, status: str
) -> None:
    lookup = Mock()
    lookup.resolve_dimension_member.return_value = DimensionMemberResolution(
        dimension_id=dimension_id,
        query="ACME",
        status=status,
        candidates=["1000", "2000"] if status == "ambiguous" else [],
    )
    client = AsyncMock(
        side_effect=[
            _tool_completion(
                "resolve_dimension_member",
                {"dimension_id": dimension_id, "search_term": "ACME"},
                "call-1",
            ),
            _tool_completion(
                "resolve_dimension_member",
                {"dimension_id": dimension_id, "search_term": "1000"},
                "call-2",
            ),
        ]
    )
    events = []

    outcome = asyncio.run(
        interpret_query(
            "What is gross profit for ACME?",
            SimpleNamespace(model_name="test-model"),
            client,
            create_discovery_tools(dimension_lookup=lookup),
            trace_sink=events.append,
        )
    )

    assert outcome.kind == "clarification"
    assert client.await_count == 1
    assert events[-1].name == "agent.completed"
    assert lookup.resolve_dimension_member.call_count == 1


def test_acme_missing_is_not_replaced_by_company_scope_candidate() -> None:
    lookup = Mock()
    lookup.company_code_candidates.return_value = ("1000", "2000")
    lookup.resolve_dimension_member.return_value = DimensionMemberResolution(
        dimension_id="company_code", query="ACME", status="missing"
    )
    client = AsyncMock(
        side_effect=[
            _tool_completion("resolve_company_scope", {}, "scope"),
            _tool_completion(
                "resolve_dimension_member",
                {"dimension_id": "company_code", "search_term": "ACME"},
                "member",
            ),
            _tool_completion(
                "resolve_dimension_member",
                {"dimension_id": "company_code", "search_term": "1000"},
                "guess",
            ),
        ]
    )
    outcome = asyncio.run(
        interpret_query(
            "What was gross profit for ACME in Q1 2024?",
            SimpleNamespace(model_name="test-model"),
            client,
            create_discovery_tools(dimension_lookup=lookup),
        )
    )
    assert outcome.kind == "clarification"
    assert client.await_count == 2
    lookup.resolve_dimension_member.assert_called_once_with("company_code", "ACME")


def test_model_cannot_lookup_code_not_in_question() -> None:
    lookup = Mock()
    lookup.resolve_dimension_member.return_value = DimensionMemberResolution(
        dimension_id="company_code", query="1000", status="resolved", member="1000"
    )
    client = AsyncMock(
        side_effect=[
            _tool_completion(
                "resolve_dimension_member",
                {"dimension_id": "company_code", "search_term": "1000"},
                "guess",
            ),
            _completion('{"kind":"clarification","clarification":"Which company?"}'),
        ]
    )
    outcome = asyncio.run(
        interpret_query(
            "What was gross profit for ACME in Q1 2024?",
            SimpleNamespace(model_name="test-model"),
            client,
            create_discovery_tools(dimension_lookup=lookup),
        )
    )
    assert outcome.kind == "clarification"
    lookup.resolve_dimension_member.assert_not_called()


def test_model_cannot_return_filter_without_lookup_evidence() -> None:
    client = _client(
        '{"kind":"query","query":{"metrics":["gross_profit"],'
        '"period":{"kind":"fiscal_year","label":"FY2024",'
        '"start_date":"2024-01-01","end_date_exclusive":"2025-01-01"},'
        '"group_by":[],"filters":{"company_code":"1000"},"time_grain":null}}'
    )
    outcome = asyncio.run(
        interpret_query(
            "What was gross profit for ACME in FY2024?",
            SimpleNamespace(model_name="test-model"),
            client,
        )
    )
    assert outcome.kind == "clarification"


def test_model_cannot_return_unknown_metric_id() -> None:
    lookup = Mock()
    lookup.resolve_dimension_member.return_value = DimensionMemberResolution(
        dimension_id="company_code", query="1000", status="resolved", member="1000"
    )
    client = AsyncMock(
        side_effect=[
            _tool_completion(
                "resolve_dimension_member",
                {"dimension_id": "company_code", "search_term": "1000"},
                "company",
            ),
            _completion(
                '{"kind":"query","query":{"metrics":["metrics"],'
                '"period":{"kind":"calendar_quarter","label":"Q1 2024",'
                '"start_date":"2024-01-01","end_date_exclusive":"2024-04-01"},'
                '"group_by":[],"filters":{"company_code":"1000"},'
                '"time_grain":null}}'
            ),
        ]
    )

    with pytest.raises(InvalidModelResponseError):
        asyncio.run(
            interpret_query(
                "What was gross profit for company 1000 in Q1 2024?",
                SimpleNamespace(model_name="test-model"),
                client,
                create_discovery_tools(dimension_lookup=lookup),
            )
        )

    lookup.resolve_dimension_member.assert_called_once_with("company_code", "1000")


def test_grounded_explicit_company_code_can_resolve() -> None:
    lookup = Mock()
    lookup.resolve_dimension_member.return_value = DimensionMemberResolution(
        dimension_id="company_code",
        query="1000",
        status="resolved",
        member="1000",
        candidates=["1000"],
    )
    client = AsyncMock(
        side_effect=[
            _tool_completion(
                "resolve_dimension_member",
                {"dimension_id": "company_code", "search_term": "1000"},
                "company",
            ),
            _completion(
                '{"kind":"query","query":{"metrics":["gross_profit"],'
                '"period":{"kind":"fiscal_year","label":"FY2024",'
                '"start_date":"2024-01-01","end_date_exclusive":"2025-01-01"},'
                '"group_by":[],"filters":{"company_code":"1000"},"time_grain":null}}'
            ),
        ]
    )
    outcome = asyncio.run(
        interpret_query(
            "What was gross profit for company 1000 in FY2024?",
            SimpleNamespace(model_name="test-model"),
            client,
            create_discovery_tools(dimension_lookup=lookup),
        )
    )
    assert outcome.kind == "query"
    assert outcome.query is not None
    assert outcome.query.filters["company_code"] == "1000"
    assert outcome.query.resolution_details["company_code"].match_type == "exact"
    assert outcome.query.resolution_details["company_code"].search_term == "1000"


def test_partial_match_is_preserved_in_query() -> None:
    lookup = Mock()
    lookup.company_code_candidates.return_value = ("2000",)
    lookup.resolve_dimension_member.return_value = DimensionMemberResolution(
        dimension_id="cost_center", query="1000", status="resolved", member="CC1000"
    )
    client = AsyncMock(
        side_effect=[
            _tool_completion("resolve_company_scope", {}, "scope"),
            _tool_completion(
                "resolve_dimension_member",
                {"dimension_id": "cost_center", "search_term": "1000"},
                "cost",
            ),
            _completion(
                '{"kind":"query","query":{"metrics":["gross_profit"],'
                '"period":{"kind":"fiscal_year","label":"FY2024",'
                '"start_date":"2024-01-01","end_date_exclusive":"2025-01-01"},'
                '"group_by":[],"filters":{"company_code":"2000",'
                '"cost_center":"CC1000"},"time_grain":null}}'
            ),
        ]
    )
    outcome = asyncio.run(
        interpret_query(
            "Gross profit for cost center 1000 in FY2024?",
            SimpleNamespace(model_name="test-model"),
            client,
            create_discovery_tools(dimension_lookup=lookup),
        )
    )
    assert outcome.query is not None
    details = outcome.query.resolution_details["cost_center"]
    assert (details.member, details.search_term, details.match_type) == (
        "CC1000",
        "1000",
        "partial",
    )


def test_resolved_explicit_company_cannot_be_replaced_by_default() -> None:
    lookup = Mock()
    lookup.company_code_candidates.return_value = ("2000",)
    lookup.resolve_dimension_member.return_value = DimensionMemberResolution(
        dimension_id="company_code", query="1000", status="resolved", member="1000"
    )
    client = AsyncMock(
        side_effect=[
            _tool_completion("resolve_company_scope", {}, "scope"),
            _tool_completion(
                "resolve_dimension_member",
                {"dimension_id": "company_code", "search_term": "1000"},
                "company",
            ),
            _completion(
                '{"kind":"query","query":{"metrics":["gross_profit"],'
                '"period":{"kind":"fiscal_year","label":"FY2024",'
                '"start_date":"2024-01-01","end_date_exclusive":"2025-01-01"},'
                '"group_by":[],"filters":{"company_code":"2000"},"time_grain":null}}'
            ),
        ]
    )
    outcome = asyncio.run(
        interpret_query(
            "Gross profit for company 1000 in FY2024?",
            SimpleNamespace(model_name="test-model"),
            client,
            create_discovery_tools(dimension_lookup=lookup),
        )
    )
    assert outcome.kind == "clarification"


def test_interpret_query_returns_unsupported_outcome() -> None:
    client = _client(
        '{"kind":"unsupported","unsupported":"Ranking is outside the MVP scope."}'
    )

    interpretation = asyncio.run(
        interpret_query(
            "Rank customers by revenue.",
            SimpleNamespace(model_name="test-model"),
            client,
        )
    )

    assert interpretation.kind == "unsupported"
    assert interpretation.unsupported == "Ranking is outside the MVP scope."


def test_interpret_query_returns_clarification_outcome() -> None:
    client = _client(
        '{"kind":"clarification","clarification":"Which reporting period?"}'
    )

    interpretation = asyncio.run(
        interpret_query(
            "What is the revenue?", SimpleNamespace(model_name="test-model"), client
        )
    )

    assert interpretation.kind == "clarification"
    assert interpretation.clarification == "Which reporting period?"
    assert interpretation.query is None


@pytest.mark.parametrize(
    "content",
    (
        "not-json",
        '{"kind":"query","query":{"metrics":[],"period":null,"filters":{}}}',
        '{"kind":"unknown"}',
        '{"kind":"clarification","clarification":""}',
        '{"kind":"query","query":{"metrics":["gross_profit"],"period":null,'
        '"filters":{}},"clarification":"Which period?"}',
        '{"kind":"unsupported","unsupported":""}',
    ),
)
def test_interpret_query_rejects_malformed_or_invalid_model_output(
    content: str,
) -> None:
    with pytest.raises(InvalidModelResponseError, match="invalid query interpretation"):
        asyncio.run(
            interpret_query(
                "Question?", SimpleNamespace(model_name="test-model"), _client(content)
            )
        )
